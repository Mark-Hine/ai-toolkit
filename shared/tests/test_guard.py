"""Behavioral checks for the shared guard. No tested shell command is executed."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
import unittest.mock


GUARD = Path(__file__).resolve().parents[1] / 'hooks' / 'guard.py'
spec = importlib.util.spec_from_file_location('toolkit_guard', GUARD)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class GuardTests(unittest.TestCase):
    def shell(self, command, role=''):
        return guard.check({'tool_name': 'exec_command', 'tool_input': {'cmd': command}}, role)

    def test_destructive_git_with_ordinary_separators(self):
        for command in ('git reset --hard', 'git checkout -- .', 'git checkout .', 'git checkout :/',
                        'git restore .', 'git restore --staged --worktree .', 'git clean -fd', 'git clean -xdf'):
            for suffix in ('', '; git status', '&&git status', '\ngit status', '| cat'):
                with self.subTest(command=command, suffix=suffix):
                    self.assertIsNotNone(self.shell(command + suffix))

    def test_destructive_git_in_later_or_nested_commands(self):
        for command in ('git status;git reset --hard', '(git reset --hard)',
                        "sh -c 'git reset --hard; git status'",
                        'git -C /tmp/example -c color.ui=false reset --hard'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))

    def test_protected_pushes(self):
        for ref in ('main', 'master', 'develop', 'release/1.0', 'HEAD:main', '"main"',
                    'HEAD:refs/heads/main', 'refs/heads/main', '+HEAD:feature/example'):
            with self.subTest(ref=ref):
                self.assertIsNotNone(self.shell('git push origin ' + ref))
        for command in ('git push', 'git push origin', 'git push --all origin',
                        'git push origin feature/a --force-with-lease',
                        'git push origin feature/a -f', 'git push --mirror origin',
                        'git push origin HEAD', 'git push -u origin @',
                        'git push origin --delete feature/old', 'git push -d origin feature/old',
                        'git push origin :feature/old', 'git push origin --tags feature/x',
                        'FOO=1 git push origin main', 'bash -c "git push origin main"',
                        'eval "git push origin main"', 'git push origin main; echo done'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))

    def test_safe_git_and_feature_pushes(self):
        for command in ('git status', 'git diff --stat', 'git reset --soft HEAD~1',
                        'git push origin HEAD:feature/example', 'git push -u origin feat/MBS-1-slug',
                        'git restore --staged .', 'git restore -S .', 'git checkout -b feat/x',
                        'git branch --list', 'grep -n main README.md', 'git log origin/main..HEAD',
                        'git push origin feature/example && git status',
                        'git push origin feature/example; git status',
                        'git push origin feature/example\ngit status',
                        'git push origin feature/example 2>&1', 'git push -u origin feat/a:feat/a 2>&1 | tail -3',
                        'git push origin feature/example 2>/dev/null', 'git push origin feature/example > push.log'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command))

    def test_redirects_do_not_hide_a_bad_push(self):
        for command in ('git push origin main 2>&1', 'git push 2>&1', 'git push origin 2>&1',
                        'git push origin HEAD 2>/dev/null', 'git push origin feature/x --force 2>&1',
                        'git push origin 2>x main', 'git 2>x push origin main', 'git <<X push origin main\nX',
                        'git reset >x --hard', 'git push origin feat/x &>x --force', "bash 2>x -c 'git reset --hard'",
                        'eval 2>x git reset --hard', 'git clean 2>&1 -fd'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))

    def test_push_flags_are_scoped_to_the_push_segment(self):
        safe = ('git worktree remove --force scratch && git push origin feature/x',
                'git push origin feature/x; tool --force',
                'python3 -c "s=a+new+b"; git push origin feature/x',
                'echo +main | cat; git push origin feature/x',
                "echo 'run: git push origin main later'")
        for command in safe:
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command))
        for command in ('git push -uf origin feature/x', 'git push -fu origin feature/x',
                        'git push --force-if-includes origin feature/x',
                        'git push --force-with-lease=main origin feature/x',
                        'sudo git push origin develop', 'git -C repo push origin main',
                        'git status; git push origin +feature/x'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))

    def test_ios_research_queries(self):
        for command in ('xcodebuild -version', 'xcodebuild -showsdks',
                        'xcodebuild -workspace App.xcworkspace -scheme App -showBuildSettings',
                        'xcodebuild -list -project App.xcodeproj -json',
                        'xcrun xcodebuild -version', 'xcrun simctl list devices available',
                        'xcrun --show-sdk-path', 'swift --version', 'swift package describe',
                        'swift package show-dependencies', 'pod outdated'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'ios-researcher'))
        for command in ('xcodebuild build', 'xcodebuild -version build',
                        'xcodebuild -list -resolvePackageDependencies', 'swift package update',
                        'pod install', 'xcrun simctl erase all', 'xcrun simctl boot device',
                        'xcodebuild -list; touch App.swift'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'ios-researcher'))

    def test_ios_verifier_evidence_commands(self):
        for command in ('xcodebuild test -workspace App.xcworkspace -scheme "App Tests" '
                        '-destination "platform=iOS Simulator,id=device" '
                        '-only-testing:AppTests/Login -resultBundlePath /tmp/tests.xcresult',
                        'xcodebuild test-without-building -scheme App',
                        'xcrun xcresulttool get test-results summary --path /tmp/tests.xcresult',
                        'xcrun simctl launch device com.example.app',
                        'xcrun simctl openurl device example://home',
                        'xcrun simctl io device screenshot /tmp/screen.png',
                        'xcrun simctl ui device content_size',
                        'xcrun simctl ui device content_size accessibility-extra-large',
                        'xcrun simctl ui device appearance dark',
                        'xcrun simctl spawn device log show --last 3m --predicate '
                        '\'processImagePath CONTAINS "App"\' --style compact',
                        'xcrun simctl listapps device', 'xcrun simctl bootstatus device -b',
                        'axe --version', 'axe describe-ui --udid device',
                        'axe tap --label "Continue" --wait-timeout 5 --udid device', 'axe tap --id Search --udid device',
                        'axe tap -x 120 -y 240 --udid device', "axe type 'hello' --udid device",
                        'axe gesture scroll-down --udid device', 'axe button home --udid device',
                        'axe screenshot --output /tmp/journey-1.png --udid device'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'ios-verifier'))
        for command in ('xcodebuild test clean', 'xcodebuild test archive',
                        'xcodebuild test -resultBundlePath App.swift',
                        'xcodebuild test -scheme', 'xcodebuild test OTHER_SWIFT_FLAGS=-unsafe',
                        'xcrun simctl install device app.app', 'xcrun simctl erase all',
                        'xcrun simctl spawn device sh -c "touch App.swift"',
                        'xcrun simctl io device screenshot App.swift',
                        'xcrun xcresulttool export object --output-path App.swift',
                        'axe screenshot --output App.swift --udid device', 'axe screenshot --udid device',
                        'axe type --file App.swift --udid device', 'axe record-video --udid device',
                        'swift package update', 'git status'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'ios-verifier'))

    def test_web_verifier_evidence_commands(self):
        for command in ('npm test', 'npm test -- --run src/cart', 'npm run lint', 'npm run test:e2e',
                        'pnpm test', 'pnpm typecheck', 'pnpm run check-types', 'yarn lint', 'bun test',
                        'npx vitest run src/cart.test.ts', 'npx jest --ci', 'npx tsc --noEmit -p .',
                        'npx eslint src', 'npx playwright test e2e/checkout.spec.ts',
                        'pnpm exec playwright test', 'npm exec -- vitest run',
                        'npx playwright screenshot --channel chrome --viewport-size "390, 844" '
                        'http://localhost:3000 /tmp/home.png', 'node --version', 'sleep 2',
                        'npx --no-install playwright --version',
                        'npx --no-install playwright cli open http://localhost:3000 --browser=chrome',
                        'PLAYWRIGHT_MCP_OUTPUT_DIR=/tmp/run npx --no-install playwright cli snapshot',
                        'PLAYWRIGHT_MCP_OUTPUT_DIR=/tmp/run npx --no-install playwright cli click e4',
                        'npx --no-install playwright cli fill e7 "Ada"',
                        'npx --no-install playwright cli screenshot --filename=/tmp/run/cart-1.png',
                        'npx --no-install playwright cli close'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'web-verifier'))
        for command in ('npm install', 'npm ci', 'pnpm add left-pad', 'npm run build', 'npm run deploy',
                        'npm start', 'yarn dev', 'npm run lint -- --fix', 'npx eslint --fix src',
                        'npx vitest -u', 'npx jest --updateSnapshot', 'npx playwright test --update-snapshots',
                        'npx playwright install', 'npx playwright screenshot http://localhost:3000 src/app.tsx',
                        'npx tsc', 'npx prettier --write .', 'npx create-next-app', 'npm view react',
                        'npm test; rm -rf src', 'git status', 'curl http://localhost:3000',
                        'npx --no-install playwright cli eval "document.title"',
                        'npx --no-install playwright cli state-save auth.json',
                        'npx --no-install playwright cli screenshot --filename=src/app.tsx',
                        'npx --no-install playwright cli snapshot --filename=src/app.tsx',
                        'PLAYWRIGHT_MCP_OUTPUT_DIR=/tmp/run npm install',
                        'PLAYWRIGHT_MCP_OUTPUT_DIR=/tmp/run npx --no-install playwright cli upload a.txt'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'web-verifier'))

    def test_web_researcher_package_queries(self):
        for command in ('npm view next version', 'npm outdated', 'pnpm outdated', 'npm ls react',
                        'pnpm why react', 'yarn info react', 'node --version'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'web-researcher'))
        for command in ('npm test', 'npm install', 'npx vitest run', 'pnpm update', 'sleep 2'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'web-researcher'))

    def test_web_reviewer_cannot_edit(self):
        event = {'tool_name': 'Edit', 'tool_input': {'file_path': 'src/app/page.tsx'}}
        self.assertIsNotNone(guard.check(event, 'web-reviewer'))
        self.assertEqual('web-verifier', guard.resolve_role({'agent_type': 'web-kit:web-verifier'}, ''))

    def test_verifier_setup_commands_name_the_caller(self):
        for role in ('android-verifier', 'ios-verifier', 'web-verifier'):
            for command in ('git worktree add --detach /tmp/pr-1 abc123', 'pod install',
                            'swift package resolve', 'npm ci'):
                with self.subTest(role=role, command=command):
                    reason = self.shell(command, role)
                    self.assertIsNotNone(reason)
                    self.assertIn('prepare the checkout', reason)

    def test_timeout_wrappers(self):
        wrapper = 'timeout'
        for command in (f'{wrapper} 30 ./gradlew test', f'sudo {wrapper} 30 ./gradlew test',
                        f'time {wrapper} 5 ls', f'xargs {wrapper} 5 ls', f'xargs -n 1 {wrapper} 5 ls',
                        f'nice -n 5 {wrapper} 5 ls', f'caffeinate -t 60 {wrapper} 5 ls',
                        f'eval {wrapper} 5 ls', f'FOO=1 {wrapper} 5 ls',
                        f"sh -c '{wrapper} 30 ./gradlew test'",
                        wrapper, f'/usr/bin/{wrapper} 30 task',
                        f'env FLAG=1 {wrapper} 30 task', f'sudo -u example {wrapper} 30 task',
                        f'command {wrapper} 30 task', f'exec {wrapper} 30 task',
                        f'true && {wrapper} 30 task', f'true\n{wrapper} 30 task',
                        f'({wrapper} 30 task)', f'if true; then {wrapper} 30 task; fi',
                        f'echo $({wrapper} 30 task)', f'echo "$({wrapper} 30 task)"',
                        f'echo "`{wrapper} 30 task`"', f'/bin/zsh -lc "{wrapper} 30 task"'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))

    def test_timeout_in_arguments_and_comments_is_data(self):
        wrapper = 'timeout'
        for command in (f'echo "A bridge heartbeat {wrapper} expires the lease"',
                        f'printf "%s" "{wrapper} 30 task"', f'rg {wrapper} docs',
                        f'cat {wrapper}', f'# {wrapper} 30 task\necho ready',
                        "echo 'git reset --hard'", f"python3 -c 'print(\"{wrapper} example\")'",
                        'adb shell am start --timeout 1000 com.x/.Main'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command))

    def test_literal_heredoc_document_content(self):
        body = "A bridge heartbeat timeout expires the lease.\ntimeout 30 task\ngit reset --hard\nAn unmatched ' quote\n"
        for header, end in (("cat > spec.md <<'SPEC'\n", 'SPEC'),
                            ('cat <<"SPEC" > spec.md\n', 'SPEC'),
                            ('cat <<\\SPEC > spec.md\n', 'SPEC'),
                            ("cat <<-'SPEC' > spec.md\n", '\tSPEC')):
            with self.subTest(header=header):
                self.assertIsNone(self.shell(header + body + end + '\n'))

    def test_heredoc_does_not_hide_surrounding_commands(self):
        document = "cat <<'SPEC' > spec.md\ntimeout is documented here\nSPEC\n"
        for command in ('timeout 30 task', 'git reset --hard', 'git push origin main'):
            for source in (command + '\n' + document, document + command,
                           "cat <<'SPEC'; " + command + '\ntext\nSPEC\n'):
                with self.subTest(source=source):
                    self.assertIsNotNone(self.shell(source))

    def test_multiple_heredocs_and_nested_shell(self):
        self.assertIsNone(self.shell("cat <<'ONE' <<'TWO'\ntimeout 1 task\nONE\ngit reset --hard\nTWO\n"))
        self.assertIsNotNone(self.shell("cat <<'ONE' <<'TWO'\ntext\nONE\ntext\nTWO\ntimeout 1 task"))
        self.assertIsNone(self.shell('sh -c "cat <<\'EOF\'\ntimeout is data\nEOF\n"'))
        self.assertIsNotNone(self.shell('sh -c "cat <<\'EOF\'\ntext\nEOF\ntimeout 1 task"'))

    def test_unquoted_heredoc_expansions_remain_checked(self):
        self.assertIsNotNone(self.shell('cat <<EOF\n$(timeout 30 task)\nEOF\n'))
        self.assertIsNotNone(self.shell('cat <<EOF\n$(git reset --hard)\nEOF\n'))

    def test_multiline_arguments_do_not_create_heredocs(self):
        self.assertIsNotNone(self.shell('echo "example\ncat <<\'EOF\'\n"\ntimeout 1 task\n# EOF'))
        self.assertIsNotNone(self.shell('echo "$(git reset --hard)"'))

    def test_unterminated_heredoc_is_not_discarded(self):
        self.assertIsNotNone(self.shell("cat <<'EOF'\ntext\ntimeout 1 task"))

    PUSH = 'git push origin main'

    def test_message_blocks_do_not_hide_a_later_push(self):
        for body in ("don't", 'say "can\'t load" once', '5" screens', 'an open ( bracket', 'a ` backtick', "it's # odd"):
            for start in ('git commit -m "$(cat <<\'EOF\'\n%s\nEOF\n)"', "cat <<'EOF'\n%s\nEOF\ntrue", 'cat > a.md <<\\EOF\n%s\nEOF\ntrue'):
                with self.subTest(body=body, start=start):
                    self.assertIsNotNone(self.shell(start % body + ' && ' + self.PUSH))
                    self.assertIsNone(self.shell(start % body + ' && git push origin fix/x:fix/x'))
        # An expanding body runs its substitutions and nothing else.
        self.assertIsNotNone(self.shell("cat <<EOF\ndon't\nEOF\n" + self.PUSH))
        self.assertIsNotNone(self.shell("cat <<EOF\ndon't $(git reset --hard)\nEOF"))
        self.assertIsNotNone(self.shell('cat <<EOF\nsay "$(git -C "a b" reset --hard)"\nEOF'))
        self.assertIsNone(self.shell("cat <<EOF\ndon't git reset --hard, or \\`git clean -fd\\`\nEOF"))

    def test_quoted_heredoc_markers_do_not_hide_commands(self):
        for command in ("echo '<<X'\n%s\nX", 'echo "<<X"\n%s\nX', 'echo a # <<X\n%s\nX', 'cat <<<X\n%s\nX',
                        'echo \\<<X\n%s\nX'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command % self.PUSH))

    def test_split_and_nested_commands_are_read(self):
        for command in ('git reset \\\n --hard', 'git reset \\\r\n --hard', 'git push origin feat/x \\\n  --force',
                        'git push origin "ma\\\nin"', 'gh issue comment 1 -b fixes#12 && ' + self.PUSH,
                        '``git clean -fd', '$()git reset --hard', 'echo "``" ``#b && ' + self.PUSH,
                        'echo a\\\n#b && ' + self.PUSH, 'echo a\\ #b && ' + self.PUSH,
                        'echo ${#name} && ' + self.PUSH, 'echo `%s`' % self.PUSH, 'echo "`%s`"' % self.PUSH,
                        'echo "$(git -C $(pwd) push origin main)"', 'x=$(echo $(git reset --hard))',
                        'echo "$(echo ")" && git reset --hard)"', 'echo $(( 1 + $(git reset --hard) ))',
                        'echo "$(case "$x" in a) %s;; esac)"' % self.PUSH, "echo $'it\\'s' && " + self.PUSH,
                        "bash -euo pipefail -c '%s'" % self.PUSH, "bash -o pipefail -c '%s'" % self.PUSH,
                        "bash +e -c '%s'" % self.PUSH, "bash -c -e '%s'" % self.PUSH,
                        "bash --rcfile x -c '%s'" % self.PUSH, 'git push origin $(git branch --show-current)'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command))

    def test_text_that_only_names_a_blocked_command_is_allowed(self):
        for command in ("git commit -m 'docs: say why `git reset --hard` is blocked'", 'command -v timeout',
                        'command -V timeout && echo ok', "git status # don't git push origin main",
                        'echo "\\`git reset --hard\\`"', "bash -euo pipefail script.sh '%s'" % self.PUSH,
                        'echo "$(case "$x" in a) echo b;; esac)" && git status'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command))

    def test_unreadable_commands_are_refused_only_when_risky(self):
        for command in ('echo "open && ' + self.PUSH, "echo 'open\ngit reset --hard", 'echo $(git clean -fd',
                        'echo `git checkout .', "echo 'open; timeout 5 ls", 'git \\\n reset --hard\necho $(',
                        'git re"set" --hard\necho $('):
            with self.subTest(command=command):
                self.assertIn('could not read', self.shell(command))
        for command in ('echo "open', 'echo $(date', "echo 'digit pushes"):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command))

    def test_monitor_commands_are_checked(self):
        event = {'tool_name': 'Monitor', 'tool_input': {'command': self.PUSH, 'description': 'x'}}
        self.assertIsNotNone(guard.check(event))
        self.assertIsNone(guard.check({'tool_name': 'Monitor', 'tool_input': {'command': 'tail -f build.log'}}))
        self.assertIsNotNone(guard.check({'tool_name': 'Monitor', 'tool_input': {'command': './gradlew test'}},
                                         'android-researcher'))

    def test_long_commands_are_read_well_inside_the_hook_timeout(self):
        body = '\n'.join(f'- Line {n} says what changed in `file{n}.kt`, and "why".' for n in range(5000))
        started = time.perf_counter()
        self.assertIsNone(self.shell("gh pr create --title x --body '" + body + "'"))
        self.assertIsNone(self.shell("gh pr create --body-file - <<'EOF'\n" + body + '\nEOF'))
        self.assertLess(time.perf_counter() - started, 3)

    def test_specialists_can_read_required_files(self):
        for role in ('android-researcher', 'android-verifier', 'ios-researcher', 'ios-verifier',
                     'web-researcher', 'web-verifier'):
            for command in ('cat AGENTS.md', 'cat app/build.gradle.kts gradle/libs.versions.toml',
                            'cat ~/.agents/skills/android-standards/references/testing.md',
                            "cat 'journeys/login screen.xml'", 'ls -la journeys',
                            'rg --files app', 'rg -n targetSdk app/build.gradle.kts',
                            "sed -n '1,200p' AGENTS.md"):
                with self.subTest(role=role, command=command):
                    self.assertIsNone(self.shell(command, role))

    def test_specialist_read_commands_cannot_execute_or_write(self):
        for role in ('android-researcher', 'android-verifier', 'ios-researcher', 'ios-verifier',
                     'web-researcher', 'web-verifier'):
            for command in ('rg --pre ./rewrite.sh query app',
                            'rg --pre=./rewrite.sh query app',
                            'rg --hostname-bin=./rewrite.sh query app',
                            "sed -i '' '1p' AGENTS.md", "sed -n 'w output.txt' AGENTS.md",
                            "sed -n '1p' AGENTS.md -e 'w output.txt'",
                            'cat AGENTS.md > overwritten.txt',
                            'cat AGENTS.md; touch source.kt', 'cat $(touch source.kt)',
                            'python3 edit.py'):
                with self.subTest(role=role, command=command):
                    self.assertIsNotNone(self.shell(command, role))

    def test_specialists_can_search_with_grep_or_rg(self):
        for role in sorted(guard.SHELL_LIMITED_ROLES):
            for command in ('grep -n targetSdk app/build.gradle.kts', 'grep -rnE "foo|bar" app',
                            "grep -n -A75 'fun <T> load(' Api.kt", 'grep -rnA 3 -m 5 foo app',
                            'grep -ri -e foo -e bar --include=*.{kt,kts} app', 'grep -rne --filter docs',
                            'grep -nE "^end$" notes.md', 'grep -nE "^(a$|b$)" notes.md', "grep -c '$schema' config.json",
                            'grep -rn foo "$HOME/notes"', 'grep -n -- --filter docs/grep.md',
                            'rg -n "foo|bar" app', "rg -n 'a; b && c > d' app", 'rg -n foo $HOME/notes'):
                with self.subTest(role=role, command=command):
                    self.assertIsNone(self.shell(command, role))

    def test_specialist_searches_cannot_execute_or_write(self):
        for role in sorted(guard.SHELL_LIMITED_ROLES):
            # Options of ugrep, which Claude Code runs as grep, that run a command, open a screen or touch a file.
            for option in ('--filter=./x.sh', '--filt=./x.sh', '--pager=./x.sh', '--view=./x.sh', '--save-config=x',
                           '--config=x', '---x', '-Q', '-nQ', '-f patterns.txt', '-A x', '-', '""--filter=./x.sh',
                           '\\--filter=./x.sh', '{--filter=./x.sh,-n}', '-{-filter=./x.sh,n}', '$X--filter=./x.sh',
                           '"$X"--filter=./x.sh', "$'--filter=./x.sh'", '-e -{n,-filter=./x.sh}',
                           '-e --filter={x,./x.sh}', '-e -n\\ {x,y}', '-e \\-{n,-filter=./x.sh}',
                           "'-'{-filter=./x.sh,n}"):
                with self.subTest(role=role, option=option):
                    self.assertIsNotNone(self.shell('grep ' + option + ' foo app', role))
            for command in ('grep foo app | head', 'grep foo app; touch x', 'grep foo app && touch x',
                            'grep foo app > out.txt', 'grep foo app\ntouch x', 'grep "foo\nbar" app',
                            'grep "$(touch x)" app', 'grep "`touch x`" app', 'grep foo <(touch x)',
                            'grep foo =(touch x)', "grep foo *(e:'touch x':)",
                            "grep \\' app; touch x; echo \\'", "grep $'a\\' b' app; touch x; echo $'c\\' d'",
                            'rg "foo|bar" app | head', 'rg "$(touch x)" app', 'rg {--pre=./x.sh,foo} app',
                            'rg \\-{-pre=./x.sh,n} foo app', 'grep foo --include=*.kt;touch x',
                            'rg "foo|bar" --pre=./x.sh app', 'rg --p$X""re=./x.sh foo app',
                            'rg "--p${X}re=./x.sh" foo app', "rg '--p'$X're=./x.sh' foo app"):
                with self.subTest(role=role, command=command):
                    self.assertIsNotNone(self.shell(command, role))

    def test_specialist_commands_cannot_hide_a_command_or_option_in_an_expansion(self):
        for role in sorted(guard.SHELL_LIMITED_ROLES):
            # zsh runs the text in =(...) and in a glob qualifier. Braces, $'...' and an unset variable build options.
            for command in ('cat =(touch x)', "ls *(e:'touch x':)", 'ls *(N)', "sed -n 1p {-e,'w x'} notes.md",
                            "sed -n 1p $'-i' notes.md", 'sed -n 1p $X-i notes.md', "sed -n 1p '-'{i,n} notes.md",
                            'sed -n 1p \\-{i,n} notes.md', 'cat ${(e)X}'):
                with self.subTest(role=role, command=command):
                    self.assertIsNotNone(self.shell(command, role))
            for command in ("cat 'notes (draft).md'", 'cat notes\\ \\(draft\\).md', 'cat app/{Main,Other}.kt',
                            'cat *.{kt,kts}', 'cat $HOME/notes.md', 'cat "$TMPDIR/out.txt"',
                            'grep -rn foo app/{main,test}'):
                with self.subTest(role=role, command=command):
                    self.assertIsNone(self.shell(command, role))
        for role, command in (('android-verifier', './gradlew test =(touch x)'),
                              ('android-verifier', 'adb devices =(touch x)'),
                              ('android-researcher', 'android docs search =(touch x)'),
                              ('ios-verifier', 'xcodebuild test -scheme =(touch x)'),
                              ('web-verifier', 'npx vitest run =(touch x)')):
            with self.subTest(role=role, command=command):
                self.assertIsNotNone(self.shell(command, role))

    def test_quoted_shell_syntax_stays_blocked_outside_searches(self):
        # adb passes its arguments to the device's shell, which would run the second command.
        for command in ('adb shell input "tap 1 2; pm clear com.example.app"',
                        "adb shell am start 'com.x/.Main && pm clear com.x'"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'android-verifier'))

    def test_researcher_documentation_queries(self):
        for command in ('android docs search Compose', 'android docs fetch kb://compose',
                        'android sdk list'):
            self.assertIsNone(self.shell(command, 'android-researcher'))
        self.assertIsNotNone(self.shell('./gradlew test', 'android-researcher'))

    def test_verifier_build_and_test_evidence(self):
        for command in ('./gradlew :app:compileDebugKotlin', './gradlew assembleDebug',
                        './gradlew :core:ui:testDebugUnitTest --tests example.SomeTest',
                        './gradlew :test --console=plain --offline',
                        './gradlew -q :app:assembleDebug :app:testDebugUnitTest --console plain',
                        './gradlew :app:connectedDebugAndroidTest --no-daemon --stacktrace'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'android-verifier'))

    def test_verifier_rejects_mutating_tasks_and_init_scripts(self):
        for command in ('./gradlew test clean', './gradlew test -I edit.gradle',
                        './gradlew test --init-script=edit.gradle', './gradlew installDebug',
                        './gradlew test --tests', './gradlew test --tests --init-script=edit.gradle',
                        './gradlew --offline', './gradlew test --console unsupported'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'android-verifier'))

    def test_verifier_device_evidence(self):
        for command in ('adb logcat -d -s AndroidRuntime:E',
                        'adb -s emulator-5554 logcat -d -s AndroidRuntime:E',
                        'adb shell input tap 10 20', 'android layout --diff',
                        'android screen capture -o /tmp/journey.png', 'adb devices',
                        'android input --device=emulator-5554 tap text=Offers --match=single --wait=3000',
                        'android input --device=emulator-5554 key back', 'android input --help',
                        'adb -s emulator-5554 shell uiautomator dump /dev/tty',
                        'adb shell am force-stop com.android.cli.interact.instrumentation'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'android-verifier'))

    def test_verifier_rejects_other_device_changes(self):
        for command in ('adb shell am force-stop com.example.app', 'adb shell uiautomator dump /sdcard/ui.xml',
                        'adb shell pm clear com.example.app', 'android emulator remove Pixel_9_Pro'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'android-verifier'))
        self.assertIsNotNone(self.shell('android input key back', 'android-researcher'))
        self.assertIsNotNone(self.shell('axe tap --label Done --udid device', 'ios-researcher'))

    def test_verifier_configuration_capture_settings(self):
        for command in ('adb shell settings get system font_scale',
                        'adb -s emulator-5554 shell settings put system font_scale 2.0',
                        'adb shell settings put system font_scale 1', 'adb shell cmd uimode night',
                        'adb -s emulator-5556 shell cmd uimode night yes', 'adb shell cmd uimode night no'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'android-verifier'))
        for command in ('adb shell settings put global font_scale 2.0',
                        'adb shell settings delete system font_scale',
                        'adb shell settings put system screen_brightness 10',
                        'adb shell settings put system font_scale 2.0 extra',
                        'adb shell settings put secure font_scale 2.0',
                        'adb shell cmd uimode night auto', 'adb shell cmd package uninstall com.x'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'android-verifier'))
        self.assertIsNotNone(self.shell('adb shell settings put system font_scale 2.0', 'android-researcher'))

    def test_android_binaries_by_absolute_or_home_path(self):
        for command in ('~/.local/bin/android layout', '/Users/example/.local/bin/android screen capture -o /tmp/a.png',
                        '/opt/sdk/platform-tools/adb -s emulator-5554 logcat -d',
                        '~/Library/Android/sdk/platform-tools/adb devices'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'android-verifier'))
        self.assertIsNone(self.shell('~/.local/bin/android docs search Compose', 'android-researcher'))
        # The path changes only the binary's name, so every subcommand restriction still applies.
        for command in ('~/.local/bin/android emulator remove Pixel_9_Pro',
                        '/opt/sdk/platform-tools/adb shell pm clear com.example.app',
                        '/opt/sdk/platform-tools/adb logcat -f source.xml',
                        './android layout', 'tools/adb devices', '/opt/bin/notadb devices',
                        '~/.local/bin/android layout; touch source.kt'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'android-verifier'))
        self.assertIsNotNone(self.shell('~/.local/bin/android layout', 'android-researcher'))

    def test_verifier_gradle_with_android_home(self):
        self.assertIsNone(self.shell('ANDROID_HOME=/x ./gradlew :app:assembleSitDebug', 'android-verifier'))
        self.assertIsNone(self.shell('ANDROID_HOME=~/Library/Android/sdk ./gradlew test --console=plain',
                                     'android-verifier'))
        for command in ('ANDROID_HOME=/x ./gradlew installDebug', 'ANDROID_HOME=/x ./gradlew test -I edit.gradle',
                        'JAVA_HOME=/x ./gradlew test', 'ANDROID_HOME=/x OTHER=1 ./gradlew test',
                        'ANDROID_HOME= ./gradlew test', 'ANDROID_HOME=/x ./gradlew test && rm -rf app',
                        'ANDROID_HOME=$(touch x) ./gradlew test'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'android-verifier'))
        self.assertIsNotNone(self.shell('ANDROID_HOME=/x ./gradlew test', 'android-researcher'))

    def test_verifier_reads_app_pid(self):
        for command in ('adb shell pidof com.example.app', 'adb -s emulator-5554 shell pidof com.example.app.sit',
                        '~/Library/Android/sdk/platform-tools/adb -s emulator-5554 shell pidof com.x'):
            with self.subTest(command=command):
                self.assertIsNone(self.shell(command, 'android-verifier'))
        for command in ('adb shell pidof com.x extra', 'adb shell pidof -s com.x', 'adb shell pidof',
                        'adb shell pidof com.x; adb shell pm clear com.x'):
            with self.subTest(command=command):
                self.assertIsNotNone(self.shell(command, 'android-verifier'))
        self.assertIsNotNone(self.shell('adb shell pidof com.x', 'android-researcher'))

    def test_verifier_install_and_launch_name_the_caller(self):
        for command in ('adb install -r app/build/outputs/apk/debug/app-debug.apk',
                        'adb -s emulator-5554 install app.apk', 'adb install-multiple a.apk b.apk',
                        'adb uninstall com.example.app', '~/.local/bin/android run --apks=app.apk',
                        'android run', '/opt/sdk/platform-tools/adb install app.apk'):
            with self.subTest(command=command):
                self.assertEqual(guard.INSTALL_REASON, self.shell(command, 'android-verifier'))
        self.assertIn('run-app', guard.INSTALL_REASON)
        chained = self.shell('adb install app.apk && adb shell am start com.x/.Main', 'android-verifier')
        self.assertIsNotNone(chained)
        self.assertNotEqual(guard.INSTALL_REASON, chained)

    def test_verifier_logcat_cannot_write_workspace_files(self):
        for prefix in ('adb logcat ', 'adb -s emulator-5554 logcat '):
            for flag in ('-f source.xml', '-fsource.xml', '--file source.xml', '--file=source.xml',
                         '--output=source.xml'):
                with self.subTest(prefix=prefix, flag=flag):
                    self.assertIsNotNone(self.shell(prefix + flag, 'android-verifier'))

    def test_protected_patch_operations(self):
        for operation in ('Add File', 'Update File', 'Delete File', 'Move to'):
            for path in ('.env', '.env.local', '.envrc', 'local.properties', 'keystore.properties',
                         'google-services.json', 'AuthKey_ABC123.p8', '.git/config', '.git/hooks/pre-commit',
                         'signing/private.pem', 'app/libs/vendor.aar',
                         'gradle/wrapper/gradle-wrapper.jar',
                         'App/App.entitlements', 'ExportOptions.plist',
                         'App/Secrets.swift', 'App/secrets.plist', 'Config/Secrets.Debug.xcconfig',
                         'Podfile.lock', 'Workspace/xcshareddata/swiftpm/Package.resolved',
                         'app/src/main/res/xml/network_security_config.xml'):
                patch = '*** Begin Patch\n*** ' + operation + ': ' + path + '\n*** End Patch'
                for tool_input in (patch, {'patch': patch}):
                    with self.subTest(operation=operation, path=path, tool_input=tool_input):
                        self.assertIsNotNone(guard.check({'tool_name': 'apply_patch', 'tool_input': tool_input}))

    def test_env_templates_and_source_files_are_editable(self):
        for tool, key in (('Edit', 'file_path'), ('Write', 'file_path'), ('NotebookEdit', 'notebook_path'),
                          ('write_to_file', 'TargetFile'), ('multi_replace_file_content', 'TargetFile')):
            for path in ('.env.example', '.env.sample', 'app/src/main/Main.kt', 'App/Foo.swift', 'notes.ipynb'):
                with self.subTest(tool=tool, path=path):
                    event = {'tool_name': tool, 'tool_input': {key: path}}
                    if key == 'TargetFile':
                        event = {'toolCall': {'name': tool, 'args': {key: path}}}
                    self.assertIsNone(guard.check(event))

    def test_protected_paths_through_every_tool_shape(self):
        for tool, key in (('Edit', 'file_path'), ('Write', 'file_path'), ('NotebookEdit', 'notebook_path')):
            self.assertIsNotNone(guard.check({'tool_name': tool, 'tool_input': {key: 'app/release.jks'}}))
        for tool in ('write_to_file', 'replace_file_content', 'multi_replace_file_content'):
            self.assertIsNotNone(guard.check({'toolCall': {'name': tool, 'args': {'TargetFile': 'ios/Podfile.lock'}}}))

    def test_ci_definitions_ask_on_claude_and_deny_elsewhere(self):
        for path in ('.github/workflows/ci.yml', 'azure-pipelines.yml', 'ci/azure-pipelines-review.yaml'):
            event = {'tool_name': 'Edit', 'tool_input': {'file_path': path}}
            with self.subTest(path=path):
                self.assertEqual('ask', guard.evaluate(event)[0])
                self.assertIn('"ask"', guard.render('claude', guard.evaluate(event)))
                self.assertIn('"deny"', guard.render('codex', guard.evaluate(event)))
                self.assertIn('"ask"', guard.render('antigravity', guard.evaluate(event)))

    def test_role_comes_from_argv_then_agent_type(self):
        self.assertEqual('android-researcher', guard.resolve_role({}, 'android-researcher'))
        self.assertEqual('android-researcher', guard.resolve_role({'agent_type': 'android-kit:android-researcher'}))
        self.assertEqual('ios-verifier', guard.resolve_role({'agent_type': 'ios-kit:ios-verifier'}, ''))
        self.assertEqual('ui-reviewer', guard.resolve_role({'agent_type': 'ui-reviewer'}))
        self.assertEqual('', guard.resolve_role({'agent_type': 'Explore'}))
        self.assertEqual('', guard.resolve_role({'agent_type': 'general-purpose'}))
        self.assertEqual('android-verifier', guard.resolve_role({'agent_type': 'ios-kit:ios-verifier'}, 'android-verifier'))
        self.assertEqual('android-verifier', guard.resolve_role({'role': 'android-verifier'}))

    def test_role_from_agent_type_limits_a_subagent(self):
        event = {'tool_name': 'Bash', 'tool_input': {'command': './gradlew installDebug'},
                 'agent_type': 'android-kit:android-verifier'}
        self.assertIsNotNone(guard.check(event, guard.resolve_role(event)))
        event['agent_type'] = 'Explore'
        self.assertIsNone(guard.check(event, guard.resolve_role(event)))

    def test_render_per_host(self):
        self.assertEqual('', guard.render('claude', None))
        self.assertEqual('', guard.render('codex', None))
        self.assertEqual({'decision': 'ask'}, json.loads(guard.render('antigravity', None)))
        self.assertEqual({'decision': 'deny', 'reason': 'x'}, json.loads(guard.render('antigravity', ('deny', 'x'))))
        claude = json.loads(guard.render('claude', ('deny', 'x')))['hookSpecificOutput']
        self.assertEqual(('PreToolUse', 'deny', 'x'),
                         (claude['hookEventName'], claude['permissionDecision'], claude['permissionDecisionReason']))

    def test_main_denies_on_invalid_input_and_never_raises(self):
        for agent in ('claude', 'codex', 'antigravity'):
            out = io.StringIO()
            with unittest.mock.patch('sys.stdout', out):
                self.assertEqual(0, guard.main(['--agent', agent], stdin=io.StringIO('not json')))
            self.assertIn('deny', out.getvalue())
            out = io.StringIO()
            with unittest.mock.patch('sys.stdout', out):
                payload = json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'git status'}})
                guard.main(['--agent', agent], stdin=io.StringIO(payload))
            self.assertNotIn('deny', out.getvalue())
            if agent == 'antigravity':
                self.assertIn('ask', out.getvalue())

    def test_patch_role_boundaries(self):
        event = {'tool_name': 'apply_patch', 'tool_input':
                 '*** Begin Patch\n*** Add File: app/src/main/Main.kt\n+package app\n*** End Patch'}
        self.assertIsNone(guard.check(event))
        for role in ('android-researcher', 'android-reviewer', 'android-verifier',
                     'ios-researcher', 'ios-reviewer', 'ios-verifier',
                     'web-researcher', 'web-reviewer', 'web-verifier'):
            self.assertIsNotNone(guard.check(event, role))

    def test_hook_wire_response(self):
        denied = subprocess.run([sys.executable, str(GUARD), '--agent', 'codex'], text=True, capture_output=True,
                                input=json.dumps({'tool_name': 'exec_command',
                                                  'tool_input': {'cmd': 'git reset --hard; git status'}}),
                                check=True)
        output = json.loads(denied.stdout)['hookSpecificOutput']
        self.assertEqual('PreToolUse', output['hookEventName'])
        self.assertEqual('deny', output['permissionDecision'])
        allowed = subprocess.run([sys.executable, str(GUARD)], text=True, capture_output=True,
                                 input=json.dumps({'tool_name': 'exec_command',
                                                   'tool_input': {'cmd': 'git status'}}), check=True)
        self.assertEqual('', allowed.stdout)
        antigravity = subprocess.run([sys.executable, str(GUARD), '--agent', 'antigravity'], text=True,
                                     capture_output=True, check=True,
                                     input=json.dumps({'toolCall': {'name': 'run_command', 'args': {'CommandLine': 'git status'}}}))
        self.assertEqual({'decision': 'ask'}, json.loads(antigravity.stdout))
        antigravity = subprocess.run([sys.executable, str(GUARD), '--agent', 'antigravity'], text=True,
                                     capture_output=True, check=True,
                                     input=json.dumps({'toolCall': {'name': 'run_command', 'args': {'CommandLine': 'git push origin main'}}}))
        self.assertEqual('deny', json.loads(antigravity.stdout)['decision'])


if __name__ == '__main__':
    unittest.main()
