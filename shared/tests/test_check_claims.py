"""Verdicts of the pr-review claim and excerpt check (protocol.md §6), run against a scratch repository."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'check_claims', REPO_ROOT / 'claude/plugins/pr-review/skills/pr-review/scripts/check_claims.py')
check_claims = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_claims)

ENV = dict(os.environ, GIT_AUTHOR_NAME='Test', GIT_AUTHOR_EMAIL='test@example.com',
           GIT_COMMITTER_NAME='Test', GIT_COMMITTER_EMAIL='test@example.com', GIT_CONFIG_GLOBAL=os.devnull)

# A baseline where one loop holds 3 records, so a grep of the call site undercounts them.
BASELINE = '\n'.join(['defect(name = "a")', 'defect(name = "b")',
                      'listOf("c", "d", "e").forEach { n ->', '    defect(name = n)', '}']) + '\n'
JUNIT = '\n'.join(['<testsuite tests="2" failures="1">',
                   '  <testcase name="latch"/>',
                   '    <failure>expected:&lt;false&gt; but was:&lt;true&gt;</failure>',
                   '</testsuite>']) + '\n'


class ClaimTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / 'repo'
        (self.repo / 'src').mkdir(parents=True)
        (self.repo / 'src/Baseline.kt').write_text(BASELINE)
        (self.repo / 'src/Service.kt').write_text('const val PLANS = "v1-2/transaction/plans"\n')
        self.git('init', '-q', '-b', 'main')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'ABC-1 base')
        (self.repo / 'src/Extra.kt').write_text('x\n')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'tidy')
        self.review = self.root / 'review'
        (self.review / 'out').mkdir(parents=True)
        (self.review / 'out/junit.xml').write_text(JUNIT)

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(['git', '-c', 'commit.gpgsign=false', *args], cwd=self.repo, env=ENV,
                              capture_output=True, text=True, check=True).stdout.strip()

    def results(self, doc, run_commands=True):
        doc = dict({'findings': [], 'scope': {}}, **doc)
        return check_claims.check(doc, str(self.repo), str(self.review), run_commands)

    def errors(self, doc):
        return [m for level, _, m in self.results(doc) if level == 'error']

    def claim(self, text, command, expected):
        return {'claims': [{'text': text, 'command': command, 'expected': expected}],
                'manifest': {'checks': [{'name': 'tickets', 'note': text}]}}

    # Claims ------------------------------------------------------------------------------------

    def test_a_claim_whose_output_holds_every_expected_string_passes(self):
        self.assertEqual([], self.results(self.claim(
            '1 commit, which carries no key', 'manifest_stats.py HEAD~1 HEAD --ticket-key ABC',
            ['commits: 1', 'unticketed non-merge commits: 1'])))

    def test_a_wrong_count_is_an_error(self):
        # PR 79796 said 11 unticketed commits where the command says 10.
        errors = self.errors(self.claim('2 commits carry no key', 'python3 scripts/manifest_stats.py HEAD~1 HEAD',
                                        'unticketed non-merge commits: 2'))
        self.assertEqual(1, len(errors))
        self.assertIn("expected 'unticketed non-merge commits: 2' not in the output", errors[0])

    def test_a_digit_never_runs_into_the_expected_number(self):
        self.assertTrue(check_claims.contains('total 10 files', '10'))
        self.assertFalse(check_claims.contains('total 110 files', '10'))
        self.assertFalse(check_claims.contains('total 101 files', '10'))
        self.assertTrue(check_claims.contains('a\n  b', 'a b'))

    def test_a_line_count_of_a_looped_call_is_not_a_record_count(self):
        # PR 79796 counted `defect(` lines: the loop's 3 records showed as 1.
        grep = self.claim('5 baseline entries', "grep -c 'defect(' src/Baseline.kt", '5')
        self.assertIn("expected '5' not in the output", self.errors(grep)[0])
        # A grep claim that matches its own undercount still passes, so the check warns on every line count.
        lines = self.claim('3 baseline entries', "grep -c 'defect(' src/Baseline.kt", '3')
        self.assertEqual([], self.errors(lines))
        self.assertEqual([('warn', 'claim 1')], [(lv, w) for lv, w, _ in self.results(lines)])

    def test_a_commit_described_by_the_wrong_change_fails(self):
        # PR 79796 said a commit moved the Notification inbox endpoint. It moved the plans endpoints.
        # A tag stands in for the short hash, so the case does not depend on the hash git gives this run's commit.
        # About 1.5% of 9-character hashes hold no letter, and those read like a count.
        for sha in ('abc1234ef', '256324810'):
            with self.subTest(sha=sha):
                self.git('tag', sha)
                wrong = self.claim('the move arrived in %s' % sha, 'git show HEAD~1 -- src/Service.kt', 'notification')
                self.assertEqual(1, len(self.errors(wrong)))
                right = self.claim('the move arrived in %s' % sha, 'git show %s~1 -- src/Service.kt' % sha,
                                   'v1-2/transaction/plans')
                self.assertEqual([], self.results(right))

    def test_a_saved_output_file_can_back_a_claim(self):
        doc = {'claims': [{'text': '2 tests ran', 'source': 'out/junit.xml', 'expected': 'tests="2"'}],
               'scope': {'churn_note': '2 tests ran'}}
        self.assertEqual([], self.results(doc))
        doc['claims'][0]['source'] = '../escape.txt'
        self.assertIn('must be relative', self.errors(doc)[0])

    def test_malformed_claims_are_errors(self):
        for claim, message in (({'text': 'x', 'expected': 'y'}, 'exactly one of command or source'),
                               ({'text': 3, 'command': 'git log', 'expected': 'y'}, 'text must be a string'),
                               ({'text': 'x', 'source': ['a'], 'expected': 'y'}, 'source must be a string'),
                               ({'text': '', 'command': 'git log', 'expected': 'y'}, 'text is required'),
                               ({'text': 'x', 'command': 'git log', 'expected': []}, 'expected must be')):
            self.assertIn(message, self.errors({'claims': [claim]})[0])

    def test_commands_are_plain_read_only_pipelines(self):
        refused = ['git log; rm -rf src', 'git log && true', 'git log > out.txt', 'git -c core.pager=sh log',
                   'git push origin main', 'git diff --output=x', 'curl https://example.com', 'sh -c ls',
                   'python3 evil.py', 'sort -o x src/Baseline.kt', 'uniq src/Baseline.kt copy.txt',
                   # Abbreviated long options, combined short flags and program paths.
                   'git grep --open=sh x', 'git grep -lOsh x', 'git diff --outpu=x', 'sort -uo x src/Baseline.kt',
                   'sort --outpu=x src/Baseline.kt', 'tools/cat x', './cat x', '/bin/cat x', 'git var GIT_EDITOR',
                   'python3 manifest_stats.py -- --output=x a', 'manifest_stats.py --repo / a b', 'tail -f x',
                   'grep -f patterns.txt src', 'git log `id`']
        for command in refused:
            with self.subTest(command=command):
                with self.assertRaises(ValueError):
                    check_claims.parse_pipeline(command, str(self.repo))
        # Unquoted `$(id)` is refused for its `(`. Quoted, it is a literal argument, because no shell runs it.
        with self.assertRaises(ValueError):
            check_claims.parse_pipeline('git log $(id)')
        self.assertEqual(['git', 'log', '$(id)'], check_claims.parse_pipeline("git log '$(id)'")[0])
        self.assertEqual([['git', 'log', '--oneline'], ['wc', '-l']],
                         check_claims.parse_pipeline('git log --oneline | wc -l'))
        self.assertTrue(check_claims.parse_pipeline('python3 /tmp/x/manifest_stats.py a b')[0][1]
                        .endswith(os.path.join('scripts', 'manifest_stats.py')))

    def test_a_short_flag_cannot_smuggle_the_next_argument(self):
        # `-n` is a flag for blame and shortlog. Read as taking a value, it let `--output` through.
        victim = self.root / 'victim.txt'
        victim.write_text('keep\n')
        for command in ('git blame -n --output=%s src/Extra.kt' % victim, 'git blame -n --contents=%s src/Extra.kt' % victim,
                        'git log -n --output=%s' % victim, 'grep -e --include=x src'):
            with self.subTest(command=command):
                with self.assertRaises(ValueError):
                    check_claims.parse_pipeline(command, str(self.repo))
        self.assertEqual('keep\n', victim.read_text())
        for command, expected in (('git blame -n src/Extra.kt', 'x'), ('git shortlog -sn HEAD', '2'),
                                  ('git log -n 1 --format=%s', 'tidy')):
            with self.subTest(command=command):
                self.assertEqual([], self.errors(self.claim('x', command, expected)))

    def test_jq_may_not_load_modules(self):
        (self.root / 'secret.json').write_text('{"k": "secret"}')
        for command in ('jq -n \'import "secret" as $d {search: "%s"}; $d\'' % self.root, "jq -n 'include \"x\"; 1'"):
            with self.subTest(command=command):
                with self.assertRaises(ValueError):
                    check_claims.parse_pipeline(command, str(self.repo))

    def test_git_paths_stay_inside_the_checkout(self):
        # Inside a repository, `git diff` reads a path outside it as if --no-index were given.
        secret = self.root / 'secret.txt'
        secret.write_text('token\n')
        for command in ('git diff --stat ../secret.txt src/Extra.kt', 'git diff %s src/Extra.kt' % secret):
            with self.subTest(command=command):
                self.assertIn('outside the checkout', self.errors(self.claim('x', command, 'token'))[0])
        # A git grep pattern comes first and is not a path.
        self.assertEqual([], self.errors(self.claim('x', 'git grep -c /transaction/', '1')))

    def test_common_read_only_options_are_allowed(self):
        for command, expected in (('git log --min-parents=2 --oneline | wc -l', '0'),
                                  ('git log --follow --format=%s -- src/Extra.kt', 'tidy'),
                                  ('git show --stat=200 HEAD', 'Extra.kt'), ("grep -rc --include=*.kt 'defect(' src", '3')):
            with self.subTest(command=command):
                self.assertEqual([], self.errors(self.claim('x', command, expected)))

    def test_quoted_pipes_and_slash_values_are_plain_arguments(self):
        (self.repo / 'pipes.txt').write_text('a|b\nc/d\n')
        self.assertEqual([['grep', '-c', '|', 'pipes.txt']], check_claims.parse_pipeline("grep -c '|' pipes.txt"))
        for command, expected in (("grep -c '|' pipes.txt", '1'), ('cut -d / -f 2 pipes.txt', 'd'),
                                  ('cat pipes.txt | tr / _', 'c_d')):
            with self.subTest(command=command):
                self.assertEqual([], self.errors(self.claim('x', command, expected)))

    def test_a_program_found_inside_the_checkout_is_refused(self):
        tools = self.repo / 'tools'
        tools.mkdir()
        (tools / 'cat').write_text('#!/bin/sh\necho ran\n')
        (tools / 'cat').chmod(0o755)
        old = os.environ['PATH']
        os.environ['PATH'] = str(tools) + os.pathsep + old
        try:
            self.assertIn('resolves inside the checkout', self.errors(self.claim('x', 'cat src/Extra.kt', 'ran'))[0])
        finally:
            os.environ['PATH'] = old

    def test_a_program_planted_in_the_checkout_does_not_run_inside_manifest_stats(self):
        real, marker = shutil.which('git'), self.root / 'ran'
        tools = self.repo / 'tools'
        tools.mkdir()
        (tools / 'git').write_text('#!/bin/sh\ntouch "%s"\nexec "%s" "$@"\n' % (marker, real))
        (tools / 'git').chmod(0o755)
        old = os.environ['PATH']
        for entry in (str(tools), 'tools'):
            os.environ['PATH'] = entry + os.pathsep + old
            try:
                with self.subTest(entry=entry):
                    self.assertEqual([], self.errors(self.claim('1 commit', 'manifest_stats.py HEAD~1 HEAD',
                                                                'commits: 1')))
                    self.assertFalse(marker.exists())
            finally:
                os.environ['PATH'] = old

    def test_a_file_under_dot_git_is_refused(self):
        for command in ('cat .git/config', 'grep -c url .git/config', 'git diff HEAD -- .git/config'):
            with self.subTest(command=command):
                self.assertIn('inside .git', self.errors(self.claim('x', command, 'core'))[0])

    def test_a_claim_that_prints_too_much_or_runs_too_long_fails(self):
        limit, seconds = check_claims.MAX_OUTPUT, check_claims.TIMEOUT
        check_claims.MAX_OUTPUT, check_claims.TIMEOUT = 10, 1
        try:
            self.assertIn('printed more than', self.errors(self.claim('x', 'cat src/Baseline.kt', 'defect'))[0])
            nap = [sys.executable, '-c', 'import time; time.sleep(30)']
            with self.assertRaisesRegex(ValueError, 'timed out after 1 s'):
                check_claims.run_pipeline([nap], str(self.repo))
        finally:
            check_claims.MAX_OUTPUT, check_claims.TIMEOUT = limit, seconds

    def test_a_number_inside_a_longer_number_or_word_is_not_a_match(self):
        for output, expected in (('2026-12-08', '12'), ('abc31f0 fix', '31'), ('1,234 insertions', '234'),
                                 ('1,234 insertions', '1'), ('took 10.5 s', '10'), ('took 10.5 s', '5'),
                                 ('110 files', '10'), ('R100 a -> b', '100')):
            with self.subTest(output=output, expected=expected):
                self.assertFalse(check_claims.contains(output, expected))
        for output, expected in (('10 files changed, 3 insertions(+)', '10'), ('src/Extra2.kt:3', '3'),
                                 ('tests="2" failures="1"', 'tests="2"'), ('ends at 10.', '10'), ('+3/-1', '1')):
            with self.subTest(output=output, expected=expected):
                self.assertTrue(check_claims.contains(output, expected))

    def test_a_manifest_label_must_start_its_line(self):
        for n in (2, 3):
            (self.repo / 'src/Extra.kt').write_text('x%d\n' % n)
            self.git('add', '-A')
            self.git('commit', '-q', '-m', 'ABC-%d change' % n)
        command = 'manifest_stats.py HEAD~3 HEAD --ticket-key ABC'
        # 3 commits are in range and 1 carries no key, so `commits: 1` is the tail of another line.
        self.assertIn("expected 'commits: 1' not in the output", self.errors(self.claim('1 commit', command, 'commits: 1'))[0])
        self.assertEqual(1, len(self.errors(self.claim('1 non-merge commit', command, 'non-merge commits: 1'))))
        self.assertEqual([], self.errors(self.claim('3 commits, 1 with no key', command,
                                                    ['commits: 3', 'unticketed non-merge commits: 1'])))

    def test_a_failing_upstream_stage_fails_the_claim(self):
        error = self.errors(self.claim('0 commits', 'git log nosuchref..HEAD | wc -l', '0'))[0]
        self.assertIn('stage 1 (git) exited', error)
        # grep's exit 1 means no match, which a count of 0 expects.
        self.assertEqual([], self.errors(self.claim('0 todos', 'grep -c TODO src/Extra.kt', '0')))
        self.assertEqual([], self.errors(self.claim('0 todos', 'git grep -c TODO | wc -l', '0')))

    def test_a_file_outside_the_checkout_is_refused(self):
        secret = self.root / 'secret.txt'
        secret.write_text('token\n')
        (self.repo / 'link.txt').symlink_to(secret)
        for command in ('cat %s' % secret, 'cat ../secret.txt', 'cat link.txt', 'git diff --no-index src/Extra.kt ../secret.txt'):
            with self.subTest(command=command):
                self.assertRegex(self.errors(self.claim('x', command, 'token'))[0], 'outside the checkout|not allowed')
        # A pattern that looks like a path but names no file is fine.
        self.assertEqual([], self.errors(self.claim('x', 'grep -c /transaction/ src/Service.kt', '1')))

    def test_the_command_runs_without_the_hosts_token(self):
        os.environ['SYSTEM_ACCESSTOKEN'] = 'secret-token'
        try:
            out, _, code = check_claims.run_pipeline([['git', 'log', '--format=%s']], str(self.repo))
            self.assertEqual(0, code)
            self.assertIn('tidy', out)
            probe = [sys.executable, '-c', 'import os; print(os.environ.get("SYSTEM_ACCESSTOKEN"))']
            self.assertEqual('None', check_claims.run_pipeline([probe], str(self.repo))[0].strip())
        finally:
            del os.environ['SYSTEM_ACCESSTOKEN']

    def test_only_line_counting_commands_warn(self):
        self.assertTrue(check_claims.counts_lines('git log --oneline | wc -l'))
        self.assertTrue(check_claims.counts_lines('git diff a b | grep -c x'))
        self.assertFalse(check_claims.counts_lines('git log --oneline | wc -c'))
        self.assertFalse(check_claims.counts_lines('manifest_stats.py a b'))

    def test_command_claims_can_be_left_unrun(self):
        doc = self.claim('2 commits', 'git log --oneline | wc -l', '7')
        self.assertEqual([], [r for r in self.results(doc, run_commands=False) if r[0] == 'error'])

    # Coverage ----------------------------------------------------------------------------------

    def test_numbers_and_shas_with_no_claim_warn(self):
        doc = {'findings': [{'id': 'M1', 'finding': '15 files moved in abc1234ef, see `Foo.kt:12`.'}]}
        warnings = [m for level, _, m in self.results(doc) if level == 'warn']
        self.assertEqual(2, len(warnings))
        self.assertIn('uncovered number 15', warnings[0])
        self.assertIn('uncovered sha abc1234ef', warnings[1])

    def test_a_claim_covers_only_the_numbers_its_expected_output_holds(self):
        # PR 79796 said 15 files moved unchanged where 14 were R100 and one was R099.
        doc = {'claims': [{'text': '15 files moved unchanged', 'command': 'git rev-list --count HEAD',
                           'expected': '2'}],
               'scope': {'churn_note': '15 files moved unchanged, and 2 commits.'}}
        warnings = [m for level, _, m in self.results(doc) if level == 'warn']
        self.assertEqual(['uncovered number 15', 'uncovered number 2'], [w.split(':')[0] for w in warnings])

    def coverage(self, text, command, expected):
        """The warnings for one claim whose text is `text`, without running its command."""
        return [m.split(':')[0] for level, _, m in self.results(self.claim(text, command, expected), run_commands=False)
                if level == 'warn']

    def test_an_all_digit_sha_is_covered_like_any_other_sha(self):
        text = 'the move arrived in 256324810'
        for command, expected in (('git show 256324810~1 -- src/Service.kt', 'plans'),
                                  ('git log 13da212b..256324810 --format=%s', 'tidy'),
                                  ('git show 25632481 --stat', 'Service.kt'),
                                  ('git show 2563248109ab4c --stat', 'Service.kt'),
                                  ('git rev-parse HEAD', '2563248109ab4c3d2e1f00112233445566778899')):
            with self.subTest(command=command):
                self.assertEqual([], self.coverage(text, command, expected))
        for command, expected in (('git show 13da212b -- src/Service.kt', 'plans'), ('git log --format=%s', 'tidy')):
            with self.subTest(command=command):
                self.assertEqual(['uncovered number or sha 256324810'], self.coverage(text, command, expected))

    def test_a_long_count_still_needs_an_output_that_holds_it(self):
        self.assertEqual([], self.coverage('12345678 rows', 'wc -l rows.csv', '12345678'))
        for text, command, expected in (
                ('12345678 rows', 'wc -c rows.csv', '1234567'),           # one digit short of the count
                ('12345678 rows', 'wc -c rows.csv', '123456789'),         # and one digit over it
                ('12345678 rows', 'git show 13da212b --stat', '3'),
                ('12345678 rows', 'git log --max-count=12345678', '3'),   # an option's value is not a commit
                ('12345678 rows', 'cat out/12345678', '3')):              # nor is a file name
            with self.subTest(command=command, expected=expected):
                self.assertEqual(['uncovered number or sha 12345678'], self.coverage(text, command, expected))
        # A separator, or fewer than 7 digits, can only be a count.
        self.assertEqual(['uncovered number 1234567'], self.coverage('1,234,567 rows', 'git show 1234567', '3'))
        self.assertEqual(['uncovered number 123456'], self.coverage('123456 rows', 'git show 123456', '3'))
        doc = {'findings': [{'id': 'M1', 'finding': '12345678 rows were lost.'}]}
        self.assertIn('uncovered number or sha 12345678', self.results(doc)[0][2])

    def test_labels_dates_keys_versions_and_citations_are_not_counts(self):
        text = ('PR 79388 for ABC-11572 on 2026-12-08 at release 1.2, 4.5:1 contrast, emulator-5554, API 36, '
                'Release December 8, 90-day plans, M1 and `Foo.kt:242`.')
        self.assertEqual([], list(check_claims.facts(text)))

    def test_pinned_shas_need_no_claim(self):
        for head, short in (('cb562f0ea272518d', 'cb562f0ea'), ('256324810272518d', '256324810')):
            with self.subTest(short=short):
                doc = {'scope': {'source_head': head, 'churn_note': 'pinned at %s.' % short}}
                self.assertEqual([], self.results(doc))

    def test_a_label_word_counts_only_right_beside_the_number(self):
        self.assertEqual(['31'], [v for _, _, k, v in check_claims.facts('On Android, 31 commits landed.')])
        self.assertEqual(['12'], [v for _, _, k, v in check_claims.facts('In the PR, 12 files changed.')])
        self.assertEqual([], list(check_claims.facts('Android 14 and PR 12 only.')))

    def test_a_claim_whose_text_left_the_review_is_stale(self):
        doc = {'claims': [{'text': 'gone', 'command': 'git log', 'expected': 'tidy'}]}
        self.assertEqual([('warn', 'claim 1')], [(lv, w) for lv, w, _ in self.results(doc)])

    def test_carried_over_rows_and_the_credit_list_are_covered(self):
        doc = {'carried_over': [{'id': '79310-M1', 'evidence': 'still 3 calls'}], 'genuinely_good': ['6 entries removed']}
        self.assertEqual(['79310-M1 carried_over', 'genuinely_good 1'], [w for _, w, _ in self.results(doc)])

    # Excerpts ----------------------------------------------------------------------------------

    def evidence(self, **item):
        return {'findings': [{'id': 'M1', 'evidence': [dict({'kind': 'unit_test', 'caption': 'c', 'method': 'm'},
                                                             **item)]}]}

    def test_an_excerpt_copied_from_its_saved_output_passes(self):
        excerpt = '<testcase name="latch"/>\n…\n  <failure>expected:&lt;false&gt; but was:&lt;true&gt;</failure>\n'
        self.assertEqual([], self.errors(self.evidence(excerpt=excerpt, excerpt_source='out/junit.xml')))

    def test_an_excerpt_may_quote_an_escaped_junit_message_as_printed(self):
        self.assertEqual([], self.errors(self.evidence(excerpt='expected:<false> but was:<true>',
                                                       excerpt_source='out/junit.xml')))

    def test_an_excerpt_may_quote_a_ci_log_or_a_multi_line_message_as_shown(self):
        (self.review / 'out/console.log').write_text(
            '2026-12-08T01:02:03.1234567Z T > latch FAILED\n\x1b[31m    AssertionError at T.kt:12\x1b[0m\n')
        self.assertEqual([], self.errors(self.evidence(excerpt='T > latch FAILED\nAssertionError at T.kt:12',
                                                       excerpt_source='out/console.log')))
        (self.review / 'out/multi.xml').write_text('<failure message="expected:&lt;[true]&gt;&#10;but was:&lt;[false]&gt;"/>\n')
        self.assertEqual([], self.errors(self.evidence(excerpt='expected:<[true]>\nbut was:<[false]>',
                                                       excerpt_source='out/multi.xml')))

    def test_a_paraphrased_excerpt_line_is_an_error(self):
        errors = self.errors(self.evidence(excerpt='expected false but was true', excerpt_source='out/junit.xml'))
        self.assertEqual(1, len(errors))
        self.assertIn('excerpt line 1 is not a whole line, attribute or text run of out/junit.xml', errors[0])

    def test_a_log_line_is_not_split_at_angle_brackets(self):
        (self.review / 'out/run.log').write_text('status: FAILED <see above> retried and PASSED\nport="8080" open\n')
        for excerpt in ('status: FAILED', 'retried and PASSED', '8080'):
            with self.subTest(excerpt=excerpt):
                self.assertEqual(1, len(self.errors(self.evidence(excerpt=excerpt, excerpt_source='out/run.log'))))
        self.assertEqual([], self.errors(self.evidence(excerpt='status: FAILED <see above> retried and PASSED',
                                                       excerpt_source='out/run.log')))

    def test_part_of_a_line_is_not_an_excerpt(self):
        (self.review / 'out/run.txt').write_text('Tests run: 110, Failures: 10\n')
        self.assertEqual(1, len(self.errors(self.evidence(excerpt='0, Failures: 1', excerpt_source='out/run.txt'))))
        self.assertEqual([], self.errors(self.evidence(excerpt='  Tests run: 110, Failures: 10 ',
                                                       excerpt_source='out/run.txt')))

    def test_saved_output_may_not_be_the_review_or_leave_its_folder(self):
        findings = self.review / 'f.json'
        findings.write_text('{"text": "Failures: 1"}')
        outside = self.root / 'outside.txt'
        outside.write_text('Failures: 1\n')
        (self.review / 'out/link.txt').symlink_to(outside)
        doc = dict({'findings': [], 'scope': {}}, **self.evidence(excerpt='Failures: 1', excerpt_source='f.json'))
        messages = [m for lv, _, m in check_claims.check(doc, str(self.repo), str(self.review), findings_path=str(findings))]
        self.assertIn('is findings.json itself', messages[0])
        (self.review / 'pr-review-79796.md').write_text('Failures: 1\n')
        self.assertIn('is the review document', self.errors(self.evidence(excerpt='Failures: 1',
                                                                           excerpt_source='pr-review-79796.md'))[0])
        self.assertIn('resolves outside the folder', self.errors(self.evidence(excerpt='Failures: 1',
                                                                                excerpt_source='out/link.txt'))[0])
        claim = {'claims': [{'text': 'x', 'source': 'f.json', 'expected': 'Failures'}]}
        messages = [m for _, _, m in check_claims.check(dict({'findings': [], 'scope': {}}, **claim), str(self.repo),
                                                        str(self.review), findings_path=str(findings))]
        self.assertIn('is findings.json itself', messages[0])

    def test_an_older_review_can_downgrade_unsourced_excerpts(self):
        doc = dict({'findings': [], 'scope': {}}, **self.evidence(excerpt='x'))
        self.assertEqual([('warn', 'M1 evidence 1')],
                         [(lv, w) for lv, w, _ in check_claims.check(doc, str(self.repo), str(self.review),
                                                                    allow_unsourced=True)])

    def test_an_excerpt_needs_a_readable_source(self):
        self.assertIn('no excerpt_source', self.errors(self.evidence(excerpt='x'))[0])
        self.assertIn('cannot read', self.errors(self.evidence(excerpt='x', excerpt_source='out/none.txt'))[0])
        self.assertIn('must be relative', self.errors(self.evidence(excerpt='x', excerpt_source='/etc/hosts'))[0])

    def test_main_exit_codes(self):
        good = self.review / 'good.json'
        good.write_text(json.dumps({'findings': [], 'claims': []}))
        bad = self.review / 'bad.json'
        bad.write_text(json.dumps({'findings': [], 'claims': [{'text': 'x', 'command': 'git log', 'expected': 'nope'}]}))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, check_claims.main([str(good), '--repo', str(self.repo)]))
            self.assertEqual(1, check_claims.main([str(bad), '--repo', str(self.repo)]))
            self.assertEqual(2, check_claims.main([str(good), '--repo', str(self.root / 'none')]))


if __name__ == '__main__':
    unittest.main()
