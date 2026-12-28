#!/usr/bin/env python3
"""Measure Claude Code session health from local transcripts and the global setup.

    doctor.py [--days N] [--until DATE] [--alias] [--out FILE]   counts for a window, as JSON
    doctor.py --digest TRANSCRIPT --out DIR                      prompts.md and timeline.md for a reviewer
    doctor.py --show TRANSCRIPT --line N [--count K]             a short view of raw events

Reads `~/.claude/projects/**/*.jsonl`. The counts never include transcript text. They still name
real project folders, so keep every output under `~/.claude/health/` and out of the repository.
`--alias` replaces the folder names with short hashes for a number that has to be quoted elsewhere.
A hash of a guessable name is not a secret. The digest and the view do carry transcript text, with
token-shaped strings redacted. Standard library only, Python 3.11 or later.

To test a rule or a hook, run one window before the change and one after it, then compare. Recount
the earlier window when its data file has another `schema_version`. A change smaller than these
bands is noise:

    tool_error_rate                          0.005
    shell_for_read_share                     0.02
    polling_loop per 1,000 tool calls        2
    guard blocks per 1,000 tool calls        1
    gradle_unfiltered_share                  0.05
    tests_per_100_production_lines           1
    median_words                             30
    dashes plus semicolons per 1,000 words   0.3
    share_ending_in_offer                    0.02
    context.mean_tokens_per_call             25,000
    compactions per session                  0.05
    always_loaded_chars                      500
    largest_memory_index_bytes               500

Compare reply style within one model, because a change in the model mix moves the combined figures.
`concentration` names the metrics that one session dominates.
"""
import argparse
import calendar
import hashlib
import json
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

# Bump when a metric changes meaning, so a run can tell that an older data file is not comparable.
SCHEMA = 4
EVAL_SLUG = re.compile(r'trigger-eval|eval-project|evalproj|-tmp-smoke', re.I)
# The desktop app's task-list, wrap-up and session tools. They are not work, so no rate counts them.
PLUMBING = re.compile(r'^mcp__ccd_')
SHELL_SEARCH = {'grep', 'rg', 'cat', 'sed', 'head', 'tail', 'awk'}
TEST_PATH = re.compile(r'/(test|androidTest|tests|__tests__)/|Tests?\.(kt|swift|java)$|\.(test|spec)\.[jt]sx?$|/test_[^/]+\.py$')
CODE_PATH = re.compile(r'\.(kt|kts|swift|java|ts|tsx|js|jsx|py)$')
TEST_FUNC = re.compile(r'@Test\b|^\s*func test\w*\(|^\s*(?:it|test)\(\s*[\'"`]|^\s*def test_\w+\(|withData\(', re.M)
GRADLE_TEST = re.compile(r'gradlew\b[^|;&]*?(?<![\w-])(?::[\w:-]+:)?(test\w*|connected\w*Test|check)(?![\w-])')
FENCE = re.compile(r'```.*?```', re.S)
INLINE_CODE = re.compile(r'`[^`\n]*`')
OFFER = re.compile(r'(want me to|would you like|let me know if|shall i|should i)[^.?!\n]*\?\s*$', re.I)
DASH = '\N{EN DASH}\N{EM DASH}'
DASHES = re.compile(f'[{DASH}]')
FIELD_SEP = '|\N{MIDDLE DOT}'
QUOTE_OPEN, QUOTE_CLOSE = '\N{LEFT DOUBLE QUOTATION MARK}', '\N{RIGHT DOUBLE QUOTATION MARK}'
# Wording a reply repeats from somewhere else, or a dash that stands for an empty value. The style
# rules let copied wording keep its punctuation, so a mark in one of these is not the model's own.
# Only a clear sign of copying counts, because a mark wrongly left out hides a breach of the rules.
COPIED = re.compile(
    r'(?<!\w)"[^"\n]*"'                                                # a quotation
    + f'|{QUOTE_OPEN}[^{QUOTE_CLOSE}\n]*{QUOTE_CLOSE}'
    + r'|\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\('                          # the text of a link
    + rf'|[{FIELD_SEP}:]\**[ \t]*[{DASH}][ \t]*(?=$|[{FIELD_SEP}])',   # a dash that is a whole field
    re.M)
SECRET = re.compile(r'eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_.-]{10,}|(?i:bearer)\s+[A-Za-z0-9._~+/=-]{20,}'
                    r'|ATATT[A-Za-z0-9_=-]{20,}|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b')
# A connector's attachment tool can hand back an upload command that carries a short-lived token.
CONNECTOR_UPLOAD = re.compile(r'media\.atlassian\.com|atlassian\.[a-z]+/[^\s\'"]*(?:media|attachment|upload)', re.I)
SLASH = re.compile(r'<command-name>/?([^<\s]+)</command-name>')
SLASH_ARGS = re.compile(r'<command-args>(.*?)</command-args>', re.S)
CONCENTRATED = ('polling_loop', 'tool_errors', 'compactions', 'gradle_test_unfiltered',
                'shell_for_read_or_search', 'token_commands')
SPLIT_KEYS = ('tool_calls', 'tool_errors', 'guard_blocks', 'shell_for_read_or_search', 'polling_loop')

# Order matters. The first matching category wins.
ERROR_CATEGORIES = [
    ('worktree_guard', re.compile(r'worktree', re.I)),
    ('hook_block', re.compile(r'hook.{0,40}(block|denied|deny)|blocked by.{0,20}hook|PreToolUse', re.I)),
    ('user_rejected', re.compile(r"user doesn't want to proceed|user rejected|tool use was rejected", re.I)),
    ('permission_denied', re.compile(r'permission.{0,30}(denied|not granted)|auto.?mode.{0,40}(denied|blocked)', re.I)),
    ('edit_before_read', re.compile(r'has not been read yet|read it first', re.I)),
    ('edit_no_match', re.compile(r'string to replace not found|found \d+ matches', re.I)),
    ('agent_type_missing', re.compile(r'agent type .{0,60}not found', re.I)),
    ('mcp_auth', re.compile(r'not logged in|unauthori[sz]ed|\b401\b|\b403\b|forbidden', re.I)),
    ('input_validation', re.compile(r'InputValidationError', re.I)),
    ('missing_binary', re.compile(r'command not found', re.I)),
    ('git_fatal', re.compile(r'^fatal: ', re.M)),
    ('nonzero_exit', re.compile(r'exit code \d+', re.I)),
]


def classify_error(text):
    for name, pattern in ERROR_CATEGORIES:
        if pattern.search(text):
            return name
    return 'other'


def first_words(command):
    """The executable of each simple command in a shell line, ignoring env assignments."""
    words = []
    for part in re.split(r'&&|\|\||[;|\n]', command):
        tokens = [t for t in part.strip().split() if not re.fullmatch(r'\w+=\S*', t)]
        while tokens and tokens[0] in ('do', 'then', 'else', 'while', 'until', 'if', '!', '(', '{'):
            tokens = tokens[1:]
        if tokens:
            words.append(tokens[0].rsplit('/', 1)[-1])
    return words


def bash_facts(command):
    words = first_words(command)
    facts = Counter()
    if words and words[0] in SHELL_SEARCH:
        facts['shell_for_read_or_search'] += 1
    if re.search(r'(cat|tee)\s*>+\s*\S|<<\s*[\'"]?\w+', command) and re.search(r'>\s*[\w./~$"]', command):
        facts['shell_file_write'] += 1
    if 'sleep' in words:
        facts['sleep'] += 1
        if re.search(r'\b(while|until|for)\b', command):
            facts['polling_loop'] += 1
    if 'timeout' in words:
        facts['timeout_binary'] += 1
    if GRADLE_TEST.search(command):
        facts['gradle_test_runs'] += 1
        if '--tests' not in command:
            facts['gradle_test_unfiltered'] += 1
            if not re.search(r'gradlew\b[^|;&]*\s:[\w:-]+:(test|connected)', command):
                facts['gradle_test_whole_project'] += 1
    if re.search(r'xcodebuild\b[^|;&]*\btest\b', command):
        facts['xcodebuild_test_runs'] += 1
        if '-only-testing' not in command:
            facts['xcodebuild_test_unfiltered'] += 1
    if SECRET.search(command):
        facts['token_commands'] += 1
        facts['token_commands_connector' if CONNECTOR_UPLOAD.search(command) else 'token_commands_other'] += 1
    return facts


def prose(text):
    return INLINE_CODE.sub(' ', FENCE.sub(' ', text))


def reply_facts(text):
    """Count one reply's words and punctuation. `dashes` and `semicolons` are the model's own."""
    body = prose(text)
    own = COPIED.sub(' ', body)
    dashes, semicolons = len(DASHES.findall(own)), own.count(';')
    return {
        'words': len(body.split()),
        'dashes': dashes,
        'semicolons': semicolons,
        'copied_marks': len(DASHES.findall(body)) + body.count(';') - dashes - semicolons,
        'bold': 1 if re.search(r'\*\*[^*\n]+\*\*', body) else 0,
        'offer': 1 if OFFER.search(text.strip()) else 0,
    }


def result_text(block):
    content = block.get('content')
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(item.get('text', '') for item in content if isinstance(item, dict))
    return ''


def typed_text(event):
    """The text of a user event, whether it was typed, pasted or written by the harness."""
    content = event.get('message', {}).get('content')
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(b.get('text', '') for b in content if isinstance(b, dict) and b.get('type') == 'text')
    return ''


def is_prompt(event):
    """A message the person typed, as opposed to a tool result or a harness note."""
    if event.get('type') != 'user' or event.get('isMeta') or event.get('isSidechain'):
        return False
    content = event.get('message', {}).get('content')
    if isinstance(content, str):
        return not content.lstrip().startswith('<')
    return isinstance(content, list) and any(
        block.get('type') == 'text' and not block.get('text', '').lstrip().startswith('<')
        for block in content if isinstance(block, dict)) and not any(
        block.get('type') == 'tool_result' for block in content if isinstance(block, dict))


def slash_command(event):
    """The slash command a user event carries, as `/name args`, or None."""
    if event.get('type') != 'user' or event.get('isMeta') or event.get('isSidechain'):
        return None
    text = typed_text(event)
    name = SLASH.search(text)
    if not name:
        return None
    args = SLASH_ARGS.search(text)
    return ('/' + name.group(1) + ' ' + (args.group(1).strip() if args else '')).strip()


def context_of(usage):
    """The tokens one model call read: fresh input plus both kinds of cached input."""
    return sum(int(usage.get(key) or 0) for key in
               ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))


def created(path):
    """When a transcript was created, or last changed on a system that does not record creation."""
    stat = path.stat()
    return getattr(stat, 'st_birthtime', stat.st_mtime)


def scan(path, replies, since='', until='', seen=None):
    """Count one transcript's events between `since` and `until`, both ISO timestamps.

    Returns (own, meta). `own` is a Counter of everything countable. `meta` holds the models,
    versions, skills and slash commands seen, the session's recorded cost and the token usage of each
    model call. File modified times are unreliable, so each event's own timestamp decides.

    `seen` holds the `uuid` of every event counted so far, and this call adds to it. A forked or
    resumed session copies earlier events into its own transcript, and a copy keeps its `uuid`.
    """
    seen = set() if seen is None else seen
    own = Counter()
    meta = {'models': Counter(), 'versions': set(), 'skills': Counter(), 'slash': Counter(), 'cost': None, 'usage': {}}
    names = {}
    last_text, last_model, stamp = None, None, ''
    with open(path, errors='replace') as handle:
        for line in handle:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get('type')
            if kind == 'cost-state':
                # Cumulative for the session, so it can include spend from before the window.
                meta['cost'] = event.get('totalCostUSD')
                continue
            stamp = event.get('timestamp') or stamp
            if stamp and (stamp < since or (until and stamp > until)):
                continue
            if event.get('uuid'):
                if event['uuid'] in seen:
                    continue
                seen.add(event['uuid'])
            if event.get('version'):
                meta['versions'].add(event['version'])
            if kind == 'system' and 'compact' in str(event.get('subtype', '')):
                own['compactions'] += 1
            if kind not in ('assistant', 'user'):
                continue
            message = event.get('message', {})
            command = slash_command(event)
            if command:
                meta['slash'][command.split()[0]] += 1
            if is_prompt(event):
                own['prompts'] += 1
                if last_text:
                    replies.append(dict(reply_facts(last_text), model=last_model))
                last_text = None
            if kind == 'assistant':
                if message.get('usage') and message.get('id'):
                    # One model call is written as several lines that repeat its usage, so key by call.
                    meta['usage'][message['id']] = message['usage']
                if message.get('model'):
                    meta['models'][message['model']] += 1
            content = message.get('content')
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get('type')
                if kind == 'assistant' and btype == 'text' and not event.get('isSidechain'):
                    last_text, last_model = block.get('text', ''), message.get('model')
                elif btype == 'tool_use':
                    name, args = block.get('name', '?'), block.get('input') or {}
                    names[block.get('id')] = name
                    if PLUMBING.match(name):
                        own['plumbing_calls'] += 1
                        continue
                    own['tool_calls'] += 1
                    own['tool:' + name] += 1
                    if name.startswith('mcp__'):
                        own['mcp:' + name.split('__')[1]] += 1
                    if name == 'Bash':
                        own.update(bash_facts(str(args.get('command', ''))))
                    elif name == 'Skill':
                        meta['skills'][str(args.get('skill'))] += 1
                    elif name == 'Agent':
                        own['agent_spawns'] += 1
                        if not args.get('model') and args.get('subagent_type') != 'fork':
                            own['agent_spawns_without_model'] += 1
                    elif name in ('Write', 'Edit'):
                        target = str(args.get('file_path', ''))
                        added = str(args.get('content') or args.get('new_string') or '')
                        if TEST_PATH.search(target):
                            own['test_functions_added'] += len(TEST_FUNC.findall(added))
                        elif CODE_PATH.search(target):
                            own['production_lines_written'] += added.count('\n') + 1
                elif btype == 'tool_result' and block.get('is_error'):
                    name = names.get(block.get('tool_use_id'), '?')
                    if PLUMBING.match(name):
                        continue
                    category = classify_error(result_text(block))
                    own['tool_errors'] += 1
                    own['error:' + category] += 1
                    own['error_tool:' + name] += 1
                    if category in ('hook_block', 'worktree_guard'):
                        own['guard_blocks'] += 1
    if last_text:
        replies.append(dict(reply_facts(last_text), model=last_model))
    return own, meta


def alias(name):
    return 'proj-' + hashlib.sha1(name.encode()).hexdigest()[:6]


def percentile(values, share):
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def version_key(version):
    return [int(part) if part.isdigit() else 0 for part in version.split('.')]


def reply_stats(replies):
    words = sum(r['words'] for r in replies) or 1
    count = len(replies) or 1
    return {
        'count': len(replies),
        'median_words': statistics.median([r['words'] for r in replies]) if replies else 0,
        'p90_words': percentile([r['words'] for r in replies], 0.9),
        'dashes_per_1000_words': round(1000 * sum(r['dashes'] for r in replies) / words, 2),
        'semicolons_per_1000_words': round(1000 * sum(r['semicolons'] for r in replies) / words, 2),
        'copied_marks_per_1000_words': round(1000 * sum(r['copied_marks'] for r in replies) / words, 2),
        'share_with_bold': round(sum(r['bold'] for r in replies) / count, 4),
        'share_ending_in_offer': round(sum(r['offer'] for r in replies) / count, 4),
    }


def setup_facts(home):
    """Sizes of what loads into every session, and housekeeping counts."""
    facts = {}
    always = []
    for path in [home / 'CLAUDE.md', home / 'machine.md', *sorted((home / 'rules').glob('*.md'))]:
        if not path.is_file():
            continue
        text = path.read_text(errors='replace')
        head = text.split('---', 2)[1] if text.startswith('---') and text.count('---') >= 2 else ''
        if path.parent.name == 'rules' and re.search(r'^paths:', head, re.M):
            continue
        always.append((path.name, len(text)))
    facts['always_loaded_chars'] = sum(size for _, size in always)
    facts['always_loaded_files'] = dict(always)
    indexes = sorted(((p.stat().st_size, p.parent.parent.name) for p in (home / 'projects').glob('*/memory/MEMORY.md')),
                     reverse=True)
    facts['largest_memory_index_bytes'] = indexes[0][0] if indexes else 0
    facts['memory_indexes_over_3000_bytes'] = sum(1 for size, _ in indexes if size > 3000)
    folders = [p.name for p in (home / 'projects').iterdir() if p.is_dir()] if (home / 'projects').is_dir() else []
    facts['project_folders'] = len(folders)
    facts['eval_leftover_folders'] = sum(1 for name in folders if EVAL_SLUG.search(name))
    try:
        settings = json.loads((home / 'settings.json').read_text())
    except (OSError, ValueError):
        settings = {}
    facts['cleanup_period_days'] = settings.get('cleanupPeriodDays')
    facts['allow_rules'] = len(settings.get('permissions', {}).get('allow', []))
    facts['user_prompt_hooks'] = len(settings.get('hooks', {}).get('UserPromptSubmit', []))
    facts['local_skills'] = sum(1 for p in (home / 'skills').iterdir()) if (home / 'skills').is_dir() else 0
    return facts


def concentration(sessions, totals):
    """Metrics where one session holds half or more of the count, so a mean would mislead."""
    found = {}
    for metric in CONCENTRATED:
        total = totals[metric]
        if total < 10:
            continue
        top = max(sessions.values(), key=lambda s: s['all'][metric])
        held = top['all'][metric]
        if held * 2 >= total:
            found[metric] = {'session': top['id'], 'count': held, 'total': total, 'share': round(held / total, 2)}
    return found


def collect(home, days, use_alias=False, now=None):
    now = now or time.time()
    cutoff = now - days * 86400
    since = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(cutoff))
    until = time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(now))
    totals, replies = Counter(), []
    split = {'main': Counter(), 'subagents': Counter()}
    sessions, per_project = {}, Counter()
    versions, skills, slash = set(), Counter(), Counter()
    usage, seen, transcripts, skipped_eval = {}, set(), [], 0
    root = home / 'projects'

    def record(session_id, project):
        return sessions.setdefault(session_id, {
            'id': session_id[:8], 'project': alias(project) if use_alias else project, 'own': Counter(),
            'all': Counter(), 'context': [], 'cost': None, 'models': Counter(), 'versions': set(), 'main': False,
            'file': None})

    for project in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        files = [f for f in project.rglob('*.jsonl') if f.stat().st_mtime >= cutoff]
        if EVAL_SLUG.search(project.name):
            skipped_eval += len(files)
            continue
        transcripts += [(created(path), str(path), path, project.name) for path in files]

    # Oldest first across every project, so an event counts for the session it happened in, not for a fork.
    for _, _, path, project_name in sorted(transcripts):
        is_sub = 'subagents' in path.parts
        own, meta = scan(path, replies if not is_sub else [], since, until, seen)
        if not own['tool_calls'] and not own['prompts'] and not own['plumbing_calls']:
            continue
        totals.update(own)
        calls = {call: use for call, use in meta['usage'].items() if call not in usage}
        usage.update(calls)
        split['subagents' if is_sub else 'main'].update({key: own[key] for key in SPLIT_KEYS})
        session = record(path.parent.parent.name if is_sub else path.stem, project_name)
        session['all'].update(own)
        if is_sub:
            totals['subagent_transcripts'] += 1
            continue
        session['main'] = True
        session['own'] = own
        session['file'] = None if use_alias else str(path)
        session['context'] = [context_of(use) for use in calls.values()]
        session['cost'], session['models'], session['versions'] = meta['cost'], meta['models'], meta['versions']
        per_project[session['project']] += 1
        versions |= meta['versions']
        skills.update(meta['skills'])
        slash.update(meta['slash'])
        if meta['skills'] or meta['slash']:
            totals['sessions_with_skill'] += 1

    mains = [s for s in sessions.values() if s['main']]
    tool_calls = totals['tool_calls']
    contexts = [c for s in mains for c in s['context']]

    def group(prefix):
        return dict(Counter({k[len(prefix):]: v for k, v in totals.items() if k.startswith(prefix)}).most_common())

    def largest(session):
        own = session['own']
        return {
            'session': session['id'], 'project': session['project'], 'tool_calls': own['tool_calls'],
            'subagent_tool_calls': session['all']['tool_calls'] - own['tool_calls'], 'prompts': own['prompts'],
            'compactions': own['compactions'], 'polling_loops': session['all']['polling_loop'],
            'mean_context_tokens': int(statistics.mean(session['context'])) if session['context'] else 0,
            'peak_context_tokens': max(session['context'], default=0),
            'cost_usd_cumulative': round(session['cost'], 2) if session['cost'] else None,
            'model': session['models'].most_common(1)[0][0] if session['models'] else None,
            'version': max(session['versions'], key=version_key) if session['versions'] else None,
        }

    by_model = Counter(r['model'] for r in replies)
    gradle = totals['gradle_test_runs'] or 1
    produced = totals['production_lines_written'] or 1
    return {
        'schema_version': SCHEMA,
        'window_days': days,
        'window_end': until[:10],
        'sessions': len(mains),
        'subagent_transcripts': totals['subagent_transcripts'],
        'eval_transcripts_skipped': skipped_eval,
        'claude_code_versions': sorted(versions, key=version_key),
        'sessions_by_project': dict(per_project.most_common()),
        'prompts_median': statistics.median([s['own']['prompts'] for s in mains]) if mains else 0,
        'tool_calls': tool_calls,
        'plumbing_calls': totals['plumbing_calls'],
        'tool_calls_median': statistics.median([s['own']['tool_calls'] for s in mains]) if mains else 0,
        'tool_calls_p90': percentile([s['own']['tool_calls'] for s in mains], 0.9),
        'tool_errors': totals['tool_errors'],
        'tool_error_rate': round(totals['tool_errors'] / (tool_calls or 1), 4),
        'errors_by_category': group('error:'),
        'errors_by_tool': group('error_tool:'),
        'workarounds': {key: totals[key] for key in (
            'shell_for_read_or_search', 'shell_file_write', 'sleep', 'polling_loop', 'timeout_binary')},
        'shell_for_read_share': round(totals['shell_for_read_or_search'] / (tool_calls or 1), 4),
        'main_and_subagents': {part: dict(counts) for part, counts in split.items()},
        'concentration': concentration(sessions, totals),
        'largest_sessions': [largest(s) for s in sorted(mains, key=lambda s: -s['all']['tool_calls'])[:5]],
        # Every main session, sorted by ID, so a review can pick its sample without a second scan.
        'session_list': [{'session': s['id'], 'project': s['project'], 'file': s['file'],
                          'tool_calls': s['all']['tool_calls'], 'tool_errors': s['all']['tool_errors'],
                          'prompts': s['own']['prompts'], 'compactions': s['own']['compactions']}
                         for s in sorted(mains, key=lambda s: s['id'])],
        'tests': {
            'test_functions_added': totals['test_functions_added'],
            'production_lines_written': totals['production_lines_written'],
            'tests_per_100_production_lines': round(100 * totals['test_functions_added'] / produced, 2),
            'gradle_test_runs': totals['gradle_test_runs'],
            'gradle_test_unfiltered': totals['gradle_test_unfiltered'],
            'gradle_test_whole_project': totals['gradle_test_whole_project'],
            'gradle_unfiltered_share': round(totals['gradle_test_unfiltered'] / gradle, 4),
            'xcodebuild_test_runs': totals['xcodebuild_test_runs'],
            'xcodebuild_test_unfiltered': totals['xcodebuild_test_unfiltered'],
        },
        'replies': reply_stats(replies),
        'replies_by_model': {model: reply_stats([r for r in replies if r['model'] == model])
                             for model, count in by_model.most_common() if model and count >= 10},
        'tokens': {
            'model_calls': len(usage),
            'input': sum(int(u.get('input_tokens') or 0) for u in usage.values()),
            'output': sum(int(u.get('output_tokens') or 0) for u in usage.values()),
            'cache_read': sum(int(u.get('cache_read_input_tokens') or 0) for u in usage.values()),
            'cache_creation': sum(int(u.get('cache_creation_input_tokens') or 0) for u in usage.values()),
        },
        'context': {
            'mean_tokens_per_call': int(statistics.mean(contexts)) if contexts else 0,
            'peak_tokens': max(contexts, default=0),
        },
        'session_cost_usd_cumulative': round(sum(s['cost'] or 0 for s in mains), 2),
        'skills': {'skill_tool': dict(skills.most_common()), 'slash_commands': dict(slash.most_common()),
                   'sessions_with_skill': totals['sessions_with_skill']},
        'token_commands': {'total': totals['token_commands'], 'connector_upload': totals['token_commands_connector'],
                           'other': totals['token_commands_other']},
        'subagents': {'spawns': totals['agent_spawns'], 'spawns_without_model': totals['agent_spawns_without_model']},
        'compactions': totals['compactions'],
        'mcp_calls_by_server': group('mcp:'),
        'top_tools': dict(list(group('tool:').items())[:12]),
        'setup': setup_facts(home),
    }


def clean(text, cap):
    """One line of transcript text with token-shaped strings redacted, cut to `cap` characters."""
    text = re.sub(r'\s+', ' ', SECRET.sub('<redacted-token>', str(text or ''))).strip()
    return text if len(text) <= cap else text[:cap] + f' ...[+{len(text) - cap} chars]'


def turns_of(path):
    """One dict per turn of the main thread. A typed prompt or a slash command starts a turn."""
    turns, turn, names, last_text = [], None, {}, ''

    def start(number, stamp, prompt):
        nonlocal turn, last_text
        if turn:
            turn['final'] = last_text
        turn = {'line': number, 'stamp': stamp, 'prompt': prompt, 'before': last_text, 'final': '',
                'tools': Counter(), 'notes': []}
        turns.append(turn)
        last_text = ''

    with open(path, errors='replace') as handle:
        for number, line in enumerate(handle, 1):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get('type')
            if kind == 'system' and 'compact' in str(event.get('subtype', '')) and turn:
                turn['notes'].append(f'COMPACTION at line {number}')
            if kind not in ('assistant', 'user') or event.get('isSidechain'):
                continue
            command = slash_command(event)
            if command or is_prompt(event):
                start(number, event.get('timestamp') or '', command or typed_text(event))
                continue
            content = event.get('message', {}).get('content')
            if not isinstance(content, list):
                continue
            if turn is None:
                start(number, event.get('timestamp') or '', '(the session starts with no typed prompt)')
            for block in content:
                if not isinstance(block, dict):
                    continue
                btype = block.get('type')
                if kind == 'assistant' and btype == 'text':
                    last_text = block.get('text', '')
                elif btype == 'tool_use':
                    name, args = block.get('name', '?'), block.get('input') or {}
                    names[block.get('id')] = name
                    turn['tools'][name] += 1
                    if name == 'Bash':
                        facts = bash_facts(str(args.get('command', '')))
                        for fact, label in (('token_commands', 'TOKEN in a command'), ('polling_loop', 'POLL loop'),
                                            ('gradle_test_unfiltered', 'UNFILTERED test run')):
                            if facts[fact]:
                                turn['notes'].append(f'{label} at line {number}')
                    elif name == 'Skill':
                        turn['notes'].append(f"SKILL {args.get('skill')}")
                    elif name == 'Agent':
                        turn['notes'].append(
                            f"AGENT {args.get('subagent_type') or 'default'} / {args.get('model') or 'no-model'}: "
                            f"{clean(args.get('description'), 80)} (brief {len(str(args.get('prompt')))} chars, line {number})")
                elif btype == 'tool_result' and block.get('is_error'):
                    text = result_text(block)
                    turn['notes'].append(f"ERROR {names.get(block.get('tool_use_id'), '?')} "
                                         f'[{classify_error(text)}] line {number}: {clean(text, 160)}')
    if turn:
        turn['final'] = last_text
    return turns


def digest(path, out_dir):
    """Write prompts.md and timeline.md for one transcript, so a reviewer can read the whole session."""
    turns = turns_of(path)
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / 'prompts.md', 'w') as out:
        out.write('# Every typed prompt, with the end of the reply that came before it\n\n')
        for index, turn in enumerate(turns, 1):
            out.write(f"## P{index} | {turn['stamp'][:16]} | line {turn['line']}\n")
            if turn['before']:
                out.write(f"REPLY BEFORE (tail): {clean(turn['before'][-500:], 500)}\n\n")
            out.write(f"PROMPT: {clean(turn['prompt'], 2500)}\n\n")
    with open(out_dir / 'timeline.md', 'w') as out:
        out.write('# One block per turn\n\n')
        for index, turn in enumerate(turns, 1):
            calls = ', '.join(f'{name} {count}' for name, count in turn['tools'].most_common(8))
            out.write(f"## T{index} | {turn['stamp'][:16]} | line {turn['line']} | {sum(turn['tools'].values())} tool calls\n")
            out.write(f"PROMPT: {clean(turn['prompt'], 400)}\n")
            if calls:
                out.write(f'TOOLS: {calls}\n')
            for note in turn['notes'][:40]:
                out.write(f'- {note}\n')
            if len(turn['notes']) > 40:
                out.write(f"- ...[{len(turn['notes']) - 40} more notes]\n")
            out.write(f"FINAL REPLY ({len(turn['final'].split())} words): {clean(turn['final'], 700)}\n\n")
    return len(turns)


def show(path, first, count=12, out=sys.stdout):
    """Print a short, redacted view of `count` transcript events from line `first`."""
    with open(path, errors='replace') as handle:
        for number, line in enumerate(handle, 1):
            if number < first:
                continue
            if number >= first + count:
                break
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get('type')
            if kind == 'system':
                print(number, 'system', event.get('subtype'), file=out)
            if kind not in ('assistant', 'user'):
                continue
            content = event.get('message', {}).get('content')
            if isinstance(content, str):
                print(number, kind, 'TEXT', clean(content, 900), file=out)
                continue
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                btype = block.get('type')
                if btype == 'text':
                    print(number, kind, 'TEXT', clean(block.get('text'), 900), file=out)
                elif btype == 'tool_use':
                    print(number, kind, 'CALL', block.get('name'), clean(json.dumps(block.get('input')), 700), file=out)
                elif btype == 'tool_result':
                    label = 'RESULT ERROR' if block.get('is_error') else 'RESULT'
                    print(number, kind, label, clean(result_text(block), 500), file=out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--home', type=Path, default=Path.home() / '.claude')
    parser.add_argument('--days', type=int, default=14)
    parser.add_argument('--until', help='last day of the window as YYYY-MM-DD, to recount an earlier run')
    parser.add_argument('--alias', action='store_true', help='hash project names')
    parser.add_argument('--out', type=Path, help='the JSON file to write, or the folder for --digest')
    parser.add_argument('--digest', type=Path, metavar='TRANSCRIPT', help='write prompts.md and timeline.md to --out')
    parser.add_argument('--show', type=Path, metavar='TRANSCRIPT', help='print events from --line')
    parser.add_argument('--line', type=int, default=1)
    parser.add_argument('--count', type=int, default=12)
    args = parser.parse_args(argv)
    if args.show:
        show(args.show, args.line, args.count)
        return 0
    if args.digest:
        if not args.out:
            parser.error('--digest needs --out DIR')
        print(f'{digest(args.digest, args.out)} turns written to {args.out}')
        return 0
    now = calendar.timegm(time.strptime(args.until + 'T23:59:59', '%Y-%m-%dT%H:%M:%S')) if args.until else None
    text = json.dumps(collect(args.home, args.days, args.alias, now), indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + '\n')
    else:
        print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
