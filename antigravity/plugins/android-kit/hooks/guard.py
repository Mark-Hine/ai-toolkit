#!/usr/bin/env python3
"""PreToolUse guard shared by the Claude Code, Codex and Antigravity layers of ai-toolkit.

Canonical source: shared/hooks/guard.py. scripts/build/build.py writes the copies inside the plugins and
under codex/hooks. Advisory command parsing is not a shell sandbox.

Usage: guard.py [--agent claude|codex|antigravity] [role]
  stdin   the hook event as JSON
  role    a toolkit agent name; when absent it is read from the event's agent_type or role
  stdout  the host's decision object, or nothing when there is no objection
The guard never exits non-zero on a valid run. Any crash is reported as a deny, so a guard that
cannot run still blocks the call.
"""
import argparse
import json
from pathlib import PurePosixPath
import re
import shlex
import sys

TOOLKIT_ROLES = {'android-researcher', 'android-reviewer', 'android-verifier',
                 'ios-researcher', 'ios-reviewer', 'ios-verifier',
                 'web-researcher', 'web-reviewer', 'web-verifier', 'ui-reviewer'}
SHELL_LIMITED_ROLES = {'android-researcher', 'android-verifier', 'ios-researcher', 'ios-verifier',
                       'web-researcher', 'web-verifier'}
# Commands that set up a checkout. The calling session runs them, so a verifier gets a path instead.
SETUP_COMMANDS = {'git', 'pod', 'swift', 'carthage', 'bundle', 'npm', 'pnpm', 'yarn', 'bun'}
SETUP_REASON = ('Verifier agents do not run git or dependency installers. '
                'Ask the calling session to prepare the checkout and pass its path.')
# The calling session owns the build on the device, so the android verifier names the playbook that does it.
INSTALL_REASON = ('Verifier agents do not install, uninstall or launch builds. The calling session builds, installs and '
                  'launches the app with the android-kit run-app playbook, then passes the device serial and application id.')
SEARCH_REASON = ('Specialist searches use one grep or rg command with ordinary search options. Quote the pattern, and '
                 'leave out pipes, chaining, redirection and substitution.')
# Claude Code runs ugrep as grep. Its --filter, --pager and --view options run a command and --save-config writes a
# file, so grep takes only the options listed here and an abbreviated or unknown option is refused.
GREP_FLAGS = 'acEFGhHiIlLnoPqrRsvwx'
GREP_LONG_OPTIONS = {'--after-context', '--before-context', '--color', '--context', '--count', '--exclude',
                     '--exclude-dir', '--extended-regexp', '--files-with-matches', '--files-without-match',
                     '--fixed-strings', '--ignore-case', '--include', '--invert-match', '--line-number',
                     '--max-count', '--no-filename', '--only-matching', '--perl-regexp', '--quiet', '--recursive',
                     '--regexp', '--with-filename', '--word-regexp'}
ANDROID_BINARIES = {'android', 'adb'}
SHELL_TOOLS = {'Bash', 'Monitor', 'shell', 'shell_command', 'exec_command', 'run_command'}
EDIT_TOOLS = {'apply_patch', 'Edit', 'Write', 'NotebookEdit',
              'write_to_file', 'replace_file_content', 'multi_replace_file_content'}
SHELLS = {'sh', 'bash', 'zsh', 'dash', 'ksh'}
# Wrappers that run another command. The value is the set of options that take an argument.
WRAPPERS = {'sudo': {'-u', '-g', '-h', '-p', '-C', '-T', '--user', '--group', '--host', '--prompt', '--chdir', '--unset'},
            'env': {'-u', '-C', '-S', '--unset', '--chdir', '--split-string'},
            'command': set(), 'exec': {'-a'}, 'nohup': set(), 'time': set(),
            'xargs': {'-n', '-I', '-P', '-L', '-s', '-E', '-d', '-a'},
            'nice': {'-n'}, 'caffeinate': {'-t', '-w'}}


class Unreadable(ValueError):
    """The command has an open quote, bracket or substitution, so its parts cannot be told apart."""


# Text the scanner copies as it is, up to the next character that can change how the rest is read.
PLAIN_TEXT = re.compile(r"""[^\\'"`$<#()\n]+""")
HEREDOC = re.compile(r"""<<(-?)[ \t]*((?:\\.|'[^'\n]*'|"[^"\n]*"|[^\s;&|()<>'"\\])+)""")
CONTINUATION = re.compile(r'\\\r?\n')
BACKTICKS = re.compile(r'`((?:\\.|[^`\\])*)`', re.S)
ANSI_QUOTE = re.compile(r"\$'((?:\\.|[^'\\])*)'", re.S)
CASE_HEADER = re.compile(r'(?<![\w-])case\s[^;&|\n]*?\sin\s')
# A command the guard cannot read is refused only when it could be one of the commands the guard blocks. The shell runs
# the lines before a syntax error, so such a command is not harmless. Quotes and continuations are removed first.
RISKY = re.compile(r'\bgit\b[^\n;&|]*\b(?:push|reset|clean|checkout|restore)\b|(?:^|[;&|(])\s*timeout\s', re.M)
UNREADABLE_REASON = ('The guard could not read this command, and it names a git or timeout command that can be blocked. '
                     'Check the quotes and brackets, or split it into separate commands.')


def shell_commands(source):
    """Every command text in the source, in one pass: each nested $(...) and `...`, then the outer text.

    The texts have no comments, heredoc bodies or line continuations. A substitution leaves $_ in its place, so its
    own quotes and brackets cannot change how the outer command is read. An empty one leaves "", because the shell
    joins the text around it.
    """
    found = []
    outer, _ = scan_shell(source, 0, found)
    return found + [outer]


def scan_shell(source, i, found, nested=False, body=False):
    """Read shell text from i and return (text, next index).

    A nested scan ends at the bracket that closes it. A heredoc body is read like double-quoted text, except that a
    quote in it is an ordinary character.
    """
    out, heredocs = [], []
    double, depth = body, 0
    while i < len(source):
        char = source[i]
        plain = PLAIN_TEXT.match(source, i)
        if plain:
            out.append(plain[0])
            i = plain.end()
        elif char == '\\':
            continuation = CONTINUATION.match(source, i)
            if not continuation:
                out.append(source[i:i + 2])
            i = continuation.end() if continuation else i + 2
        elif char == '`':
            inner = BACKTICKS.match(source, i)
            if not inner:
                raise Unreadable
            found.extend(shell_commands(re.sub(r'\\([`$\\"])' if double else r'\\([`$\\])', r'\1', inner[1])))
            out.append('$_' if inner[1].strip() else '""')
            i = inner.end()
        elif source.startswith('$(', i):
            text, i = scan_shell(source, i + 2, found, nested=True)
            found.append(text)
            out.append('$_' if text.strip() else '""')
        elif char == '"' and not body:
            double = not double
            out.append(char)
            i += 1
        elif double:
            out.append(char)
            i += 1
        elif ANSI_QUOTE.match(source, i):
            quote = ANSI_QUOTE.match(source, i)
            out.append("'" + quote[1].replace("\\'", '_') + "'")
            i = quote.end()
        elif char == "'":
            end = source.find("'", i + 1)
            if end < 0:
                raise Unreadable
            out.append(source[i:end + 1])
            i = end + 1
        elif char == '#' and (not out or (out[-1][-1] in ' \t\r\n;&|()<>' and out[-1][0] != '\\')):
            end = source.find('\n', i)
            i = len(source) if end < 0 else end
        elif source.startswith('<<<', i):
            out.append('<<<')
            i += 3
        elif HEREDOC.match(source, i):
            marker = HEREDOC.match(source, i)
            heredocs.append((marker[1], marker[2]))
            out.append(marker[0])
            i = marker.end()
        elif char == '\n':
            out.append(char)
            i += 1
            for strip_tabs, word in heredocs:
                i = skip_heredoc(source, i, strip_tabs, word, found)
            heredocs = []
        else:
            if char == '(':
                depth += 1
            elif char == ')' and depth:
                depth -= 1
            elif char == ')' and nested and not in_case(out):
                return ''.join(out), i + 1
            out.append(char)
            i += 1
    if nested or (double and not body):
        raise Unreadable
    return ''.join(out), i


def in_case(out):
    """Whether a closing bracket ends a `case` pattern, as in `case $x in a) ...`, and not the substitution."""
    text = ''.join(out)
    return len(CASE_HEADER.findall(text)) > len(re.findall(r'(?<![\w-])esac(?![\w-])', text))


def skip_heredoc(source, i, strip_tabs, word, found):
    """The index after a heredoc body. What an expanding body runs is added to found."""
    try:
        delimiter = ''.join(shlex.split(word))
    except ValueError:
        raise Unreadable from None
    start = i
    while i < len(source):
        end = source.find('\n', i)
        end = len(source) if end < 0 else end
        line = source[i:end].rstrip('\r')
        if (line.lstrip('\t') if strip_tabs else line) == delimiter:
            if not re.search(r"""['"\\]""", word):
                scan_shell(source[start:i], 0, found, body=True)
            return min(end + 1, len(source))
        i = end + 1
    return start  # Without its last line the body is read as commands, so nothing is hidden.


def timeout_command(tokens):
    """Recognize the wrapper in command positions, excluding ordinary arguments."""
    command_start = True
    redirect_target = False
    wrapper_option = False
    wrapper_options = set()
    wrapper = ''
    for token in tokens:
        if re.fullmatch(r'[;&|()\n]+', token):
            command_start = True
            redirect_target = False
            wrapper_option = False
            wrapper_options = set()
            continue
        if re.fullmatch(r'[<>]+', token):
            redirect_target = True
            continue
        if redirect_target:
            redirect_target = False
            continue
        if not command_start:
            continue
        if wrapper_option:
            wrapper_option = False
            continue
        if re.match(r'[A-Za-z_][A-Za-z_0-9]*=', token):
            continue
        if token in {'!', 'if', 'then', 'elif', 'else', 'while', 'until', 'do', '{'}:
            continue
        executable = token.rsplit('/', 1)[-1]
        if executable == 'timeout':
            return True
        if executable in WRAPPERS:
            wrapper_options = WRAPPERS[executable]
            wrapper = executable
            continue
        if wrapper == 'command' and token in {'-v', '-V'}:
            command_start = False  # This only looks the command up.
            continue
        if token.startswith('-'):
            wrapper_option = token in wrapper_options
            continue
        command_start = False
    return False


ENV_TEMPLATES = {'.env.example', '.env.sample', '.env.template', '.env.dist'}


def protected(path):
    """Secrets, signing material, generated binaries and lock files. Never edited by an agent."""
    p = PurePosixPath(path)
    return (p.name in {'google-services.json', 'GoogleService-Info.plist', 'secrets.properties',
                       'keystore.properties', 'local.properties', 'network_security_config.xml',
                       '.env', '.envrc', 'ExportOptions.plist', 'Podfile.lock', 'Package.resolved'}
            or (p.name.startswith('.env.') and p.name not in ENV_TEMPLATES)
            or p.suffix in {'.jks', '.keystore', '.p12', '.p8', '.pem', '.key', '.mobileprovision', '.cer', '.entitlements'}
            or '.git' in p.parts
            or re.search(r'[Ss]ecrets(?:\.swift|\.plist|[^/]*\.xcconfig)$', p.name) is not None
            or (p.suffix in {'.aar', '.jar'} and '/app/libs/' in '/' + str(p))
            or str(p).endswith('gradle/wrapper/gradle-wrapper.jar'))


def needs_approval(path):
    """CI definitions. Editing one is legitimate but changes what runs with credentials, so a person confirms it."""
    p = PurePosixPath(path)
    return ('.github' in p.parts and 'workflows' in p.parts) or re.fullmatch(r'azure-pipelines.*\.ya?ml', p.name) is not None


def shell_reason(source):
    try:
        for command in shell_commands(source):
            reason = command_reason(command)
            if reason:
                return reason
    except ValueError:
        return UNREADABLE_REASON if RISKY.search(re.sub(r"""\\\r?\n|[\\'"]""", '', source)) else None
    return None


def command_reason(command):
    """Why one command text from shell_commands is blocked, or None."""
    # Tokenize literal commands, including quoted refs and git -C/-c options.
    lexer = shlex.shlex(command, posix=True, punctuation_chars=';&|()<>\n')
    lexer.whitespace = ' \t\r'
    lexer.whitespace_split = True
    lexer.commenters = ''
    tokens = list(lexer)
    if timeout_command(tokens):
        return 'Use tool execution and polling controls instead of timeout.'
    for i, token in enumerate(tokens):
        if token.rsplit('/', 1)[-1] != 'git':
            continue
        args = arguments(tokens, i)
        while args and args[0].startswith('-'):
            opt = args.pop(0)
            if opt in {'-C', '-c', '--git-dir', '--work-tree', '--namespace'} and args:
                args.pop(0)
        if not args:
            continue
        op, rest = args[0], args[1:]
        if op == 'push':
            if any(x.startswith(('--force', '--mirror', '+')) or re.fullmatch(r'-[A-Za-z]*f[A-Za-z]*', x) for x in rest):
                return 'Force pushes and mirror pushes are blocked.'
            if any(re.search(r'(^|:)(refs/heads/)?(main|master|develop|release/[^\s]*)$', x) for x in rest):
                return 'Push a feature branch and open a PR. Protected branch pushes are blocked.'
            if any(x in {'--all', '--branches', '--tags', '--delete', '-d', '--prune'} for x in rest):
                return 'Branch deletion and bulk pushes are blocked. Delete or prune branches from the host UI.'
            # Require an explicit remote and feature ref. Implicit pushes depend on local git config.
            positional = [x for x in rest if not x.startswith('-')]
            if len(positional) != 2:
                return 'Push with an explicit remote and feature refspec so the destination can be checked.'
            refspec = positional[-1]
            if any(c in refspec for c in '$`*;|&'):
                return 'Use a literal feature refspec so the destination can be checked.'
            if refspec.startswith(':'):
                return 'Branch deletion pushes are blocked. Delete branches from the host UI.'
            destination = refspec.rsplit(':', 1)[-1]
            if destination in {'HEAD', '@'}:
                return 'Name the destination branch explicitly instead of HEAD so the guard can check it.'
        if op == 'reset' and '--hard' in rest:
            return 'Destructive git reset is blocked.'
        if op == 'clean' and any(x == '--force' or (x.startswith('-') and 'f' in x[1:]) for x in rest):
            return 'Destructive git clean is blocked.'
        if op == 'checkout' and ('.' in rest or ':/' in rest):
            return 'Discarding the working tree is blocked.'
        if op == 'restore' and ('.' in rest or ':/' in rest):
            staged_only = ('--staged' in rest or '-S' in rest) and not ('--worktree' in rest or '-W' in rest)
            if not staged_only:
                return 'Discarding the working tree is blocked.'
    # Only shell command arguments contain nested shell source.
    for i, token in enumerate(tokens):
        executable = token.rsplit('/', 1)[-1]
        if executable == 'eval':
            reason = shell_reason(' '.join(arguments(tokens, i)))
            if reason:
                return reason
            continue
        if executable not in SHELLS:
            continue
        nested = shell_argument(arguments(tokens, i))
        reason = shell_reason(nested) if nested else None
        if reason:
            return reason
    return None


def arguments(tokens, i):
    """The arguments of the command at tokens[i], without its redirects, which may stand anywhere among them."""
    args, target = [], False
    for arg in tokens[i + 1:]:
        if target:
            target = False
        elif re.fullmatch(r'&?[<>]+[&|]?', arg):
            # The lexer splits 2>&1 into 2, >& and 1, so a digit just before a redirect is a file descriptor.
            if args and args[-1].isdigit():
                args.pop()
            target = True
        elif re.fullmatch(r'[;&|()<>\n]+', arg):
            break
        else:
            args.append(arg)
    return args


def shell_argument(args):
    """The command string of `sh -c`, or None when the shell runs a script or reads its input."""
    runs_string, takes_value = False, False
    for arg in args:
        if takes_value:
            takes_value = False
        elif arg.startswith('--') and arg != '--':
            takes_value = arg in {'--rcfile', '--init-file'}
        elif re.match(r'[-+]\w', arg):
            runs_string = runs_string or (arg[0] == '-' and 'c' in arg)
            takes_value = arg[-1] in 'oO'
        elif arg not in {'-', '--'}:
            return arg if runs_string else None
    return None


def unquoted(command):
    """The command with literal text masked as %, keeping what the shell still expands inside double quotes."""
    def mask(match):
        text = match[0]
        if text[0] == '\\':
            return '%' if text[1] in ' \t()' else text
        if text[0] == '$':  # $'...' and $"..." follow other quoting rules, so they count as substitution.
            return '`'
        if text[0] == "'":
            return re.sub(r'[^\n]', '%', text[1:-1])
        # A $ that no name or special parameter follows is literal, as at the end of a search pattern.
        return re.sub(r'(\$\(|[`\n])|[;&|<>(){}\s]|\$(?![\w{@*#?$!+=~^-])', lambda char: char[1] or '%', text[1:-1])
    return re.sub(r"""\\.|\$['"]|'[^']*'|"(?:\\.|[^"\\])*\"""", mask, command, flags=re.S)


def hidden_syntax(masked):
    """Whether unquoted text can run another command or build an argument that the token checks never see."""
    # In zsh, =(...) and a glob qualifier such as *(e:...:) run their text, so every unquoted bracket is refused.
    if re.search(r'[;&|<>()`\n]', masked):
        return True
    # Braces and variables are fine in a word that starts with a plain character or $NAME/, because the shell cannot
    # turn that word into an option. In any other word they could spell one, as in {--pre=x,y} or --p$X""re=x.
    return bool(re.search(r'(?<!\S)(?![\w./~*]|\$\w+/)\S*[{$]', masked))


def grep_allowed(args):
    """Accept ordinary search options only. The pattern and paths are free text."""
    i = 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg == '--':
            return True
        if not arg.startswith('-'):
            continue
        if arg.startswith('--'):
            if arg.split('=', 1)[0] not in GREP_LONG_OPTIONS:
                return False
            continue
        cluster = re.fullmatch(r'-([%s]*)(?:([ABCm])(\d*)|(e)(.*))?' % GREP_FLAGS, arg, re.S)
        if arg == '-' or not cluster:
            return False
        if cluster[2] and not cluster[3]:
            if i == len(args) or not re.fullmatch(r'\d+', args[i]):
                return False
            i += 1
        elif cluster[4] and not cluster[5]:
            i += 1
    return True


def search_allowed(command, tokens):
    """One local grep or rg. Quoted text may hold shell syntax, because no second shell reads it."""
    # Braces are safe in a file filter, because every word they expand to is still a file filter.
    masked = re.sub(r'(?<!\S)--(?:include|exclude|exclude-dir)=[^\s;&|<>()`]*', '', unquoted(command))
    if hidden_syntax(masked):
        return False
    return grep_allowed(tokens[1:]) if tokens[0] == 'grep' else read_command(tokens)


def read_command(tokens):
    """The shell equivalents of Claude's Read/Grep/Glob tools."""
    if not tokens:
        return False
    if tokens[0] in {'cat', 'ls', 'pwd'}:
        return True
    if tokens[0] == 'rg':
        # These ripgrep flags execute an external command, unlike normal searches.
        return not any(arg == flag or arg.startswith(flag + '=')
                       for arg in tokens[1:] for flag in {'--pre', '--hostname-bin'})
    if tokens[0] == 'sed':
        args = tokens[1:]
        while args and args[0] in {'-n', '-E', '-e'}:
            args = args[1:]
        # Permit only printing an optional line range; never sed's write/execute commands.
        return bool(len(args) >= 2
                    and re.fullmatch(r'(?:\d+(?:,(?:\d+|\$))?|\$)?p', args[0])
                    and not any(arg.startswith('-') for arg in args[1:]))
    return False


def gradle_reason(args):
    reason = 'Verifier Gradle commands may contain compile, assemble and test tasks with reporting flags only.'
    task_count = 0
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in {'--tests', '--console'}:
            i += 1
            if i == len(args) or args[i].startswith('-'):
                return reason
            if arg == '--console' and args[i] not in {'plain', 'auto', 'rich', 'verbose'}:
                return reason
        elif arg in {'-q', '--offline', '--no-daemon', '--stacktrace', '--info', '--rerun-tasks'}:
            pass
        elif arg.startswith('--console=') and arg.partition('=')[2] in {'plain', 'auto', 'rich', 'verbose'}:
            pass
        elif re.fullmatch(r':?(?:[\w-]+:)*(test|connected|compile|assemble)[\w]*', arg):
            task_count += 1
        else:
            return reason
        i += 1
    return None if task_count else reason


def xcodebuild_allowed(args, research=False):
    """Allow documented query/test options, excluding unrelated build actions."""
    value_flags = {'-workspace', '-project', '-scheme', '-configuration', '-sdk', '-destination'}
    toggles = {'-quiet', '-json'}
    operations = {'-version', '-showsdks', '-list', '-showBuildSettings', '-showdestinations'} if research else {
        'test', 'test-without-building'}
    if not research:
        value_flags |= {'-derivedDataPath', '-resultBundlePath', '-testPlan', '-parallel-testing-enabled',
                        '-maximum-concurrent-test-simulator-destinations'}
    found = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in operations:
            found.append(arg)
        elif arg in value_flags:
            i += 1
            if i == len(args) or args[i].startswith('-'):
                return False
            if arg == '-resultBundlePath' and not args[i].endswith('.xcresult'):
                return False
        elif arg in toggles:
            pass
        elif not research and (re.fullmatch(r'-(?:only|skip)-testing:.+', arg)
                               or arg == 'CODE_SIGNING_ALLOWED=NO'):
            pass
        else:
            return False
        i += 1
    return len(found) == 1


# AXe subcommands a journey uses to read the simulator screen and send input. Screenshots write only the PNG they name.
AXE_INPUT = {'describe-ui', 'tap', 'type', 'swipe', 'gesture', 'button'}


def axe_allowed(args):
    if args in (['--version'], ['--help']):
        return True
    if not args or any(arg in {'--file', '--stdin'} for arg in args):
        return False
    if args[0] in AXE_INPUT:
        return True
    if args[0] == 'screenshot':
        outputs = [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == '--output']
        return len(outputs) == 1 and outputs[0].endswith('.png')
    return False


def ios_command_allowed(tokens, research=False):
    if not tokens:
        return False
    executable, args = tokens[0].rsplit('/', 1)[-1], tokens[1:]
    if executable == 'xcodebuild':
        return xcodebuild_allowed(args, research)
    if research:
        if executable == 'swift':
            return args == ['--version'] or args in [
                ['package', query] for query in ('describe', 'show-dependencies', 'dump-package')]
        if executable == 'pod':
            return args in [['--version'], ['outdated']]
    if executable == 'sleep' and not research:
        return len(args) == 1 and re.fullmatch(r'\d+(?:\.\d+)?', args[0]) is not None
    if executable == 'axe' and not research:
        return axe_allowed(args)
    if executable != 'xcrun' or not args:
        return False
    if research and args in [[flag] for flag in ('--show-sdk-version', '--show-sdk-path', '--show-sdk-platform-version')]:
        return True
    if args[0] == 'xcodebuild':
        return xcodebuild_allowed(args[1:], research)
    if not research and args[:3] == ['xcresulttool', 'get', 'test-results']:
        return (len(args) == 6 and args[3] in {'summary', 'tests', 'activities', 'metrics'}
                and args[4] == '--path' and args[5].endswith('.xcresult'))
    if args[0] != 'simctl' or len(args) < 2:
        return False
    operation, rest = args[1], args[2:]
    if operation == 'list':
        return all(arg in {'devices', 'runtimes', 'devicetypes', 'pairs', 'available', '-j', '--json'} for arg in rest)
    if research:
        return False
    if operation in {'launch', 'openurl'}:
        return len(rest) == 2
    if operation == 'listapps':
        return len(rest) == 1
    if operation == 'bootstatus':
        return len(rest) == 1 or (len(rest) == 2 and rest[1] == '-b')
    if operation == 'get_app_container':
        return len(rest) in {2, 3}
    if operation == 'io':
        return len(rest) == 3 and rest[1] == 'screenshot' and rest[2].endswith('.png')
    if operation == 'ui':
        return len(rest) in {2, 3} and rest[1] in {'appearance', 'content_size'}
    if operation == 'spawn' and rest[1:3] == ['log', 'show']:
        flags = rest[3:]
        return (len(rest) >= 3 and len(flags) % 2 == 0
                and all(flag in {'--last', '--predicate', '--style'} for flag in flags[::2]))
    return False


PACKAGE_MANAGERS = {'npm', 'pnpm', 'yarn', 'bun'}
# Script names a verifier may run. The repo's CLAUDE.md or AGENTS.md names which of them exist.
WEB_SCRIPT = re.compile(r'(test|lint|typecheck|type-check|check-types)(:[\w-]+)*')
# Flags that rewrite files: lint autofix and snapshot updates.
WEB_WRITE_FLAGS = {'--fix', '-u', '--update', '--updateSnapshot', '--update-snapshots', '--write'}


def web_tool_allowed(tool, args):
    """A test, lint, type-check or capture tool run directly, without flags that write to the workspace."""
    if any(arg in WEB_WRITE_FLAGS or arg.startswith(('--fix=', '--update-snapshots=')) for arg in args):
        return False
    if tool in {'vitest', 'jest', 'eslint'}:
        return True
    if tool == 'tsc':
        return '--noEmit' in args
    if tool == 'playwright':
        # A screenshot writes only the PNG it names.
        return bool(args) and (args[0] in {'test', '--version'}
                               or (args[0] == 'screenshot' and args[-1].endswith('.png'))
                               or (args[0] == 'cli' and playwright_cli_allowed(args[1:])))
    return False


# Playwright CLI commands a journey uses to read a page and act on it. Storage, eval, upload and PDF stay out.
PLAYWRIGHT_CLI = {'open', 'goto', 'snapshot', 'find', 'click', 'fill', 'type', 'press', 'select', 'check', 'uncheck',
                  'hover', 'resize', 'go-back', 'reload', 'screenshot', 'close'}


def playwright_cli_allowed(args):
    if not args or args[0] not in PLAYWRIGHT_CLI:
        return False
    files = [arg.split('=', 1)[1] for arg in args if arg.startswith('--filename=')]
    if args[0] == 'screenshot':
        return all(name.endswith('.png') for name in files)
    return not files


def web_command_allowed(tokens, research=False):
    if not tokens:
        return False
    # The Playwright CLI writes its snapshots and logs to this directory, so a journey points it at the scratchpad.
    if tokens[0].startswith('PLAYWRIGHT_MCP_OUTPUT_DIR='):
        rest = [arg for arg in tokens[1:] if arg != '--no-install']
        return (not research and rest[:3] == ['npx', 'playwright', 'cli']
                and playwright_cli_allowed(rest[3:]))
    executable, args = tokens[0].rsplit('/', 1)[-1], tokens[1:]
    if executable == 'node':
        return args == ['--version']
    if executable == 'sleep':
        return not research and len(args) == 1 and re.fullmatch(r'\d+(?:\.\d+)?', args[0]) is not None
    if executable not in PACKAGE_MANAGERS | {'npx'} or not args:
        return False
    if executable == 'npx' or (args[0] == 'exec' and executable != 'bun'):
        rest = args if executable == 'npx' else args[1:]
        rest = [arg for arg in rest if arg not in {'--', '--no-install', '--offline'}]
        return not research and bool(rest) and web_tool_allowed(rest[0], rest[1:])
    if research:
        return args[0] in {'view', 'info', 'outdated', 'ls', 'list', 'why', '--version'}
    if any(arg in WEB_WRITE_FLAGS for arg in args):
        return False
    if args[0] == 'test' or (args[0] == 'run' and len(args) > 1 and WEB_SCRIPT.fullmatch(args[1])):
        return True
    # pnpm, yarn and bun run a package script by name without `run`. `bun test` is bun's own runner.
    return executable != 'npm' and WEB_SCRIPT.fullmatch(args[0]) is not None


def role_reason(role, command):
    if role not in SHELL_LIMITED_ROLES:
        return None
    try:
        tokens = shlex.split(command)
    except ValueError:
        return 'Specialist command could not be parsed.'
    if tokens[:1] in (['grep'], ['rg']):
        return None if search_allowed(command, tokens) else SEARCH_REASON
    # Quoted syntax is refused too, because some of these commands, such as adb shell, pass text to a second shell.
    if re.search(r'[;&|<>`\n]|\$\(', command) or hidden_syntax(unquoted(command)):
        return 'Specialist agents use single commands without shell chaining, redirection or substitution.'
    if read_command(tokens):
        return None
    # The web verifier runs package-manager scripts, so its allowlist is checked before the setup message.
    setup = role.endswith('-verifier') and bool(tokens) and tokens[0].rsplit('/', 1)[-1] in SETUP_COMMANDS
    if role.startswith('web-'):
        if web_command_allowed(tokens, role == 'web-researcher'):
            return None
        return SETUP_REASON if setup else (
            'This web specialist only runs its documented package queries or test, lint, type-check and capture commands.')
    if setup:
        return SETUP_REASON
    if role.startswith('ios-'):
        return None if ios_command_allowed(tokens, role == 'ios-researcher') else (
            'This iOS specialist only runs its documented read-only queries or test/simulator evidence commands.')
    command = command.strip()
    if (tokens and command.split(None, 1)[0] == tokens[0] and re.match(r'(/|~/)', tokens[0])
            and tokens[0].rsplit('/', 1)[-1] in ANDROID_BINARIES):
        # An absolute or home path to the CLI is the same binary. A relative path could be a workspace script.
        name = tokens[0].rsplit('/', 1)[-1]
        tokens = [name] + tokens[1:]
        command = name + command[len(command.split(None, 1)[0]):]
    if role == 'android-verifier' and tokens[:1] == ['./gradlew']:
        return gradle_reason(tokens[1:])
    # Worktrees have no local.properties, so the SDK location arrives as this one prefix.
    if (role == 'android-verifier' and len(tokens) > 1 and tokens[1] == './gradlew'
            and re.fullmatch(r'ANDROID_HOME=\S+', tokens[0])):
        return gradle_reason(tokens[2:])
    if role == 'android-verifier' and re.match(
            r'(adb(?:\s+-s\s+\S+)?\s+(install|install-multiple|install-multi-package|uninstall)|android\s+run)(\s|$)',
            command):
        return INSTALL_REASON
    if role == 'android-researcher':
        allowed = r'android\s+(docs\s+(search|fetch)|sdk\s+list)(\s|$)'
    else:
        allowed = (r'(android\s+(layout|screen|input|emulator\s+list|info|docs)(\s|$)'
                   r'|adb(?:\s+-s\s+\S+)?\s+(devices|logcat|shell\s+(input|dumpsys|am\s+start|monkey|pm\s+list))(\s|$)'
                   # The SDK fallback reads the hierarchy to the response, after stopping the CLI helper that holds it.
                   r'|adb(?:\s+-s\s+\S+)?\s+shell\s+uiautomator\s+dump\s+/dev/tty$'
                   r'|adb(?:\s+-s\s+\S+)?\s+shell\s+am\s+force-stop\s+com\.android\.cli\.interact\.instrumentation$'
                   # Configuration captures read, set and restore only these two display settings.
                   r'|adb(?:\s+-s\s+\S+)?\s+shell\s+settings\s+(get\s+system\s+font_scale|put\s+system\s+font_scale\s+\d+(\.\d+)?)$'
                   r'|adb(?:\s+-s\s+\S+)?\s+shell\s+cmd\s+uimode\s+night(\s+(yes|no))?$'
                   # Logcat filters by process, so the verifier reads the app's pid.
                   r'|adb(?:\s+-s\s+\S+)?\s+shell\s+pidof\s+[A-Za-z][\w.]*$'
                   r'|sleep\s+[\d.]+$)')
    if not re.match(allowed, command):
        return 'This specialist only runs its documented research or verification commands.'
    if role == 'android-verifier' and tokens[:1] == ['adb']:
        adb_args = tokens[3:] if tokens[1:2] == ['-s'] else tokens[1:]
        if adb_args[:1] == ['logcat'] and any(
                arg.startswith(('-f', '--file', '--output')) for arg in adb_args[1:]):
            return 'Verifier logcat output must go to the tool response, not a workspace file.'
    return None


def tool_call(event):
    """Normalise the three hosts' event shapes to (tool name, argument dict)."""
    call = event.get('toolCall') if isinstance(event, dict) else None
    if isinstance(call, dict):  # Antigravity
        name, args = call.get('name', ''), call.get('args', {})
    else:  # Claude Code and Codex
        name, args = event.get('tool_name', ''), event.get('tool_input', {})
    if not isinstance(args, dict):
        args = {'command': args} if isinstance(args, str) else {}
    return name, args


def resolve_role(event, explicit=''):
    """A toolkit agent name from argv, else from the event. Anything else means no role."""
    candidates = [explicit]
    if isinstance(event, dict):
        candidates += [event.get('agent_type', ''), event.get('role', '')]
    for candidate in candidates:
        if not isinstance(candidate, str) or not candidate:
            continue
        name = candidate.rsplit(':', 1)[-1]  # plugin-scoped names such as android-kit:android-researcher
        if name in TOOLKIT_ROLES:
            return name
    return ''


def evaluate(event, role=''):
    """Return ('deny' | 'ask', reason) or None when there is no objection."""
    name, args = tool_call(event)
    command = args.get('CommandLine', args.get('command', args.get('cmd', '')))
    if isinstance(command, list):
        command = shlex.join(command)
    if name in SHELL_TOOLS:
        reason = shell_reason(command) or role_reason(role, command)
        return ('deny', reason) if reason else None
    if name in EDIT_TOOLS:
        if role:
            return ('deny', 'Specialist agents do not edit source, tests or journeys.')
        paths = [args.get('TargetFile', ''), args.get('file_path', ''), args.get('notebook_path', '')]
        patch = args.get('patch', args.get('CodeContent', args.get('ReplacementContent', command)))
        if isinstance(patch, str):
            paths += re.findall(r'^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$', patch, re.M)
        paths = [p for p in paths if isinstance(p, str) and p]
        if any(protected(p) for p in paths):
            return ('deny', 'Editing secrets, signing/network configuration or generated binaries is blocked.')
        if any(needs_approval(p) for p in paths):
            return ('ask', 'This edits a CI definition. Confirm it before it runs with pipeline credentials.')
    return None


def check(event, role=''):
    """The reason an event is not plainly allowed, or None. Kept for tests and callers that only need a yes or no."""
    verdict = evaluate(event, role)
    return verdict[1] if verdict else None


def render(agent, verdict):
    """The host-specific stdout for a verdict. An empty string means no objection."""
    if agent == 'antigravity':
        # `decision` is required. `ask` keeps the normal permission prompt and its Always Allow cache.
        # An empty object is treated as a denial, and `allow` would skip the prompt entirely.
        if verdict is None:
            return json.dumps({'decision': 'ask'})
        return json.dumps({'decision': verdict[0] if verdict[0] in ('deny', 'ask') else 'deny', 'reason': verdict[1]})
    if verdict is None:
        return ''
    decision, reason = verdict
    if decision == 'ask' and agent == 'codex':
        decision = 'deny'  # Codex hooks cannot prompt
    return json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse',
                       'permissionDecision': decision, 'permissionDecisionReason': reason}})


def main(argv=None, stdin=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--agent', choices=['claude', 'codex', 'antigravity'], default='codex')
    parser.add_argument('role', nargs='?', default='')
    try:
        opts = parser.parse_args(argv)
    except SystemExit:
        opts = argparse.Namespace(agent='codex', role='')
    try:
        raw = (stdin or sys.stdin).read()
        event = json.loads(raw) if raw.strip() else {}
        verdict = evaluate(event, resolve_role(event, opts.role))
    except BaseException as exc:  # noqa: BLE001 - a guard that cannot run must block, not fail open
        verdict = ('deny', 'Guard could not validate the tool input: ' + type(exc).__name__)
    output = render(opts.agent, verdict)
    if output:
        print(output)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
