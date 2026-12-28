"""The doctor collector counts workarounds, test runs, cost and reply style from transcripts."""
import calendar
import importlib.util
import io
import json
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('doctor', REPO / 'tools/doctor.py')
doctor = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(doctor)


def assistant(*blocks, model=None, call=None, usage=None, stamp=None):
    message = {'content': list(blocks)}
    if model:
        message['model'] = model
    if call:
        message.update(id=call, usage=usage or {})
    return dict({'type': 'assistant', 'message': message}, **({'timestamp': stamp} if stamp else {}))


def say(text, **extra):
    return assistant({'type': 'text', 'text': text}, **extra)


def use(tool_id, name, **args):
    return {'type': 'tool_use', 'id': tool_id, 'name': name, 'input': args}


def result(tool_id, text, error=False):
    return {'type': 'user', 'message': {'content': [
        {'type': 'tool_result', 'tool_use_id': tool_id, 'content': text, 'is_error': error}]}}


def prompt(text):
    return {'type': 'user', 'message': {'content': text}}


def slash(name, args=''):
    return prompt(f'<command-message>{name}</command-message>\n<command-name>/{name}</command-name>\n'
                  f'<command-args>{args}</command-args>')


# Built at run time, so the file holds no token-shaped literal for a secret scanner to flag.
FAKE_JWT = 'eyJ' + 'a' * 12 + '.' + 'b' * 12


class BashFactsTest(unittest.TestCase):
    def test_counts_shell_search_only_when_it_leads_the_command(self):
        self.assertEqual(doctor.bash_facts('grep -rn foo src')['shell_for_read_or_search'], 1)
        self.assertEqual(doctor.bash_facts('git log | grep foo')['shell_for_read_or_search'], 0)

    def test_separates_a_plain_sleep_from_a_polling_loop(self):
        self.assertEqual(doctor.bash_facts('sleep 5')['polling_loop'], 0)
        facts = doctor.bash_facts('until adb shell getprop sys.boot_completed; do sleep 2; done')
        self.assertEqual((facts['sleep'], facts['polling_loop']), (1, 1))

    def test_grades_gradle_test_runs_by_filter_and_module(self):
        filtered = doctor.bash_facts("./gradlew :app:testDebugUnitTest --tests 'a.B'")
        module = doctor.bash_facts('./gradlew :app:testDebugUnitTest')
        whole = doctor.bash_facts('./gradlew test')
        self.assertEqual((filtered['gradle_test_runs'], filtered['gradle_test_unfiltered']), (1, 0))
        self.assertEqual((module['gradle_test_unfiltered'], module['gradle_test_whole_project']), (1, 0))
        self.assertEqual(whole['gradle_test_whole_project'], 1)
        self.assertEqual(doctor.bash_facts('./gradlew assembleDebug')['gradle_test_runs'], 0)
        self.assertEqual(doctor.bash_facts('./gradlew :app:compileDebugUnitTestKotlin')['gradle_test_runs'], 0)

    def test_separates_a_connector_upload_token_from_any_other_token(self):
        upload = doctor.bash_facts(f"curl -H 'Authorization: Bearer {FAKE_JWT}' https://api.media.atlassian.com/upload")
        typed = doctor.bash_facts(f"curl -H 'Authorization: Bearer {FAKE_JWT}' https://example.test/api")
        self.assertEqual((upload['token_commands'], upload['token_commands_connector']), (1, 1))
        self.assertEqual((typed['token_commands'], typed['token_commands_other']), (1, 1))
        self.assertEqual(doctor.bash_facts('curl -H "Authorization: Bearer $TOKEN" https://example.test')['token_commands'], 0)


class ReplyFactsTest(unittest.TestCase):
    def test_ignores_code_when_counting_punctuation(self):
        facts = doctor.reply_facts('Done.\n```kotlin\nval a = 1; val b = 2\n```\nUse `a; b` here.')
        self.assertEqual(facts['semicolons'], 0)

    def test_detects_dash_bold_and_closing_offer(self):
        facts = doctor.reply_facts('It works \u2014 **mostly**. Want me to fix the rest?')
        self.assertEqual((facts['dashes'], facts['bold'], facts['offer']), (1, 1, 1))

    def test_leaves_copied_wording_out_of_the_own_marks(self):
        copied = [
            'The page is "Setup \N{EM DASH} getting started".',
            'It says \N{LEFT DOUBLE QUOTATION MARK}Done; closed\N{RIGHT DOUBLE QUOTATION MARK}.',
            'Open [Setup \N{EN DASH} [Android] build](https://example.com/page) first.',
            '| Row 3 | \N{EM DASH} | HIGH |',
            'Row 3 \N{MIDDLE DOT} \N{EM DASH} \N{MIDDLE DOT} HIGH',
            '**Finding:** \N{EM DASH}',
        ]
        for text in copied:
            with self.subTest(text=text):
                facts = doctor.reply_facts(text)
                self.assertEqual((facts['dashes'], facts['semicolons'], facts['copied_marks']), (0, 0, 1))

    def test_keeps_the_dashes_and_semicolons_the_model_chose(self):
        own = [
            ('It works \N{EM DASH} mostly.', (1, 0)),
            ('Findings Q4\N{EN DASH}Q9 hold.', (1, 0)),
            ('Note: \N{EM DASH} this one is odd.', (1, 0)),
            ('I read the code; I did not run it.', (0, 1)),
            ('- the new wording;\n- the new row;', (0, 2)),
            ('I fixed ABC-123 \N{EM DASH} the null check was missing.', (1, 0)),
            ('**M1** \N{EM DASH} the cache is stale.', (1, 0)),
        ]
        for text, expected in own:
            with self.subTest(text=text):
                facts = doctor.reply_facts(text)
                self.assertEqual((facts['dashes'], facts['semicolons'], facts['copied_marks']), (*expected, 0))

    def test_a_stray_quote_mark_does_not_hide_a_dash(self):
        stray = [
            'The 6" board \N{EM DASH} I measured it. Then "Done" appears.',
            'He said "wait.\nIt works \N{EM DASH} mostly, then "go".',
        ]
        for text in stray:
            with self.subTest(text=text):
                self.assertEqual(doctor.reply_facts(text)['dashes'], 1)

    def test_a_title_outside_quotes_and_links_counts_as_own(self):
        # Nothing marks this title as copied, and leaving it out would also hide a label the model wrote.
        facts = doctor.reply_facts('### ABC-12 \N{EM DASH} Fix the login screen')
        self.assertEqual((facts['dashes'], facts['copied_marks']), (1, 0))


class ClassifyErrorTest(unittest.TestCase):
    def test_names_the_common_failure_classes(self):
        self.assertEqual(doctor.classify_error('PreToolUse:Bash hook blocked this command'), 'hook_block')
        self.assertEqual(doctor.classify_error('File has not been read yet. Read it first.'), 'edit_before_read')
        self.assertEqual(doctor.classify_error('Exit code 1\nboom'), 'nonzero_exit')
        self.assertEqual(doctor.classify_error('something odd'), 'other')


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        (self.home / 'rules').mkdir()
        (self.home / 'CLAUDE.md').write_text('x' * 100)
        (self.home / 'rules/common.md').write_text('y' * 50)
        (self.home / 'rules/scoped.md').write_text('---\npaths:\n  - "**/*.kt"\n---\n' + 'z' * 500)
        self.write('-work-app/s1.jsonl', [
            prompt('fix the bug'),
            assistant(use('t1', 'Bash', command='cat build.gradle'), use('t2', 'Bash', command='./gradlew test')),
            result('t1', 'ok'),
            result('t2', 'Exit code 1', error=True),
            assistant(use('t3', 'Write', file_path='/r/app/src/test/FooTest.kt', content='@Test fun a() {}\n@Test fun b() {}'),
                      use('t4', 'Write', file_path='/r/app/src/main/Foo.kt', content='class Foo\n' * 49),
                      use('t5', 'Agent', subagent_type='Explore', prompt='look')),
            assistant({'type': 'text', 'text': 'Fixed the bug in Foo.'}),
        ])
        self.write('-work-app/s1/subagents/a.jsonl', [assistant(use('u1', 'Read', file_path='/r/a'))])
        self.write('-tmp-trigger-eval-x/e.jsonl', [assistant(use('e1', 'Bash', command='sleep 1'))])

    def write(self, name, events):
        path = self.home / 'projects' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('\n'.join(json.dumps(event) for event in events) + '\n')

    def test_counts_sessions_and_skips_eval_projects(self):
        report = doctor.collect(self.home, days=14)
        self.assertEqual((report['sessions'], report['subagent_transcripts'], report['eval_transcripts_skipped']), (1, 1, 1))
        self.assertEqual(report['tool_calls'], 6)
        self.assertEqual(report['workarounds']['sleep'], 0)

    def test_reports_errors_workarounds_and_test_ratios(self):
        report = doctor.collect(self.home, days=14)
        self.assertEqual(report['errors_by_category'], {'nonzero_exit': 1})
        self.assertEqual(report['workarounds']['shell_for_read_or_search'], 1)
        self.assertEqual(report['tests']['gradle_test_whole_project'], 1)
        self.assertEqual(report['tests']['tests_per_100_production_lines'], 4.0)
        self.assertEqual(report['subagents'], {'spawns': 1, 'spawns_without_model': 1})
        self.assertEqual(report['replies']['count'], 1)

    def test_measures_only_unscoped_rules_as_always_loaded(self):
        setup = doctor.collect(self.home, days=14)['setup']
        self.assertEqual(setup['always_loaded_chars'], 150)
        self.assertEqual(setup['eval_leftover_folders'], 1)

    def test_ignores_events_older_than_the_window(self):
        old = dict(assistant(use('o1', 'Bash', command='sleep 9')), timestamp='2020-01-01T00:00:00.000Z')
        self.write('-work-app/old.jsonl', [old])
        report = doctor.collect(self.home, days=14)
        self.assertEqual((report['sessions'], report['workarounds']['sleep']), (1, 0))

    def test_alias_hides_project_names(self):
        report = doctor.collect(self.home, days=14, use_alias=True)
        self.assertTrue(all(name.startswith('proj-') for name in report['sessions_by_project']))
        self.assertTrue(report['largest_sessions'][0]['project'].startswith('proj-'))
        self.assertIsNone(report['session_list'][0]['file'])

    def test_lists_every_session_with_its_file_for_sampling(self):
        rows = doctor.collect(self.home, days=14)['session_list']
        self.assertEqual([(row['session'], row['tool_calls'], row['tool_errors'], row['prompts']) for row in rows], [('s1', 6, 1, 1)])
        self.assertTrue(rows[0]['file'].endswith('-work-app/s1.jsonl'))

    def test_app_plumbing_tools_stay_out_of_every_rate(self):
        self.write('-work-app/s2.jsonl', [
            prompt('plan it'),
            assistant(use('p1', 'mcp__ccd_turn__update_plan', items=[]), use('p2', 'mcp__ccd_turn__wrap_up', recap='x')),
            result('p1', 'refused', error=True),
        ])
        report = doctor.collect(self.home, days=14)
        self.assertEqual((report['tool_calls'], report['plumbing_calls'], report['tool_errors']), (6, 2, 1))
        self.assertNotIn('ccd_turn', report['mcp_calls_by_server'])
        self.assertEqual(report['sessions'], 2)

    def test_splits_the_main_thread_from_subagents(self):
        split = doctor.collect(self.home, days=14)['main_and_subagents']
        self.assertEqual((split['main']['tool_calls'], split['subagents']['tool_calls']), (5, 1))
        self.assertEqual(split['main']['tool_errors'], 1)

    def test_counts_tokens_once_per_model_call(self):
        usage = {'input_tokens': 10, 'cache_read_input_tokens': 900, 'cache_creation_input_tokens': 90, 'output_tokens': 5}
        self.write('-work-app/s3.jsonl', [
            prompt('go'),
            assistant(use('a1', 'Read', file_path='/r/a'), call='msg_1', usage=usage),
            say('Reading.', call='msg_1', usage=usage),
            say('Done.', call='msg_2', usage=dict(usage, cache_read_input_tokens=100)),
        ])
        report = doctor.collect(self.home, days=14)
        self.assertEqual(report['tokens'], {'model_calls': 2, 'input': 20, 'output': 10, 'cache_read': 1000, 'cache_creation': 180})
        self.assertEqual(report['context'], {'mean_tokens_per_call': 600, 'peak_tokens': 1000})

    def test_reports_reply_style_for_each_model(self):
        events = []
        for index in range(10):
            events += [prompt(f'question {index}'), say('Yes \u2014 it does.', model='model-a')]
        for index in range(10):
            events += [prompt(f'again {index}'), say('Yes, it does.', model='model-b')]
        for index in range(10):
            events += [prompt(f'title {index}'), say('The page is "Setup \N{EM DASH} start".', model='model-c')]
        self.write('-work-app/s4.jsonl', events)
        by_model = doctor.collect(self.home, days=14)['replies_by_model']
        self.assertGreater(by_model['model-a']['dashes_per_1000_words'], 0)
        self.assertEqual(by_model['model-b']['dashes_per_1000_words'], 0)
        self.assertEqual(by_model['model-c']['dashes_per_1000_words'], 0)
        self.assertGreater(by_model['model-c']['copied_marks_per_1000_words'], 0)
        self.assertEqual(by_model['model-a']['copied_marks_per_1000_words'], 0)
        self.assertEqual(by_model['model-a']['count'], 10)

    def test_counts_skills_from_the_tool_and_from_slash_commands(self):
        self.write('-work-app/s5.jsonl', [
            slash('toolkit:orchestrate', 'build T3'),
            assistant(use('k1', 'Skill', skill='android-kit:feature')),
        ])
        skills = doctor.collect(self.home, days=14)['skills']
        self.assertEqual(skills['skill_tool'], {'android-kit:feature': 1})
        self.assertEqual(skills['slash_commands'], {'/toolkit:orchestrate': 1})
        self.assertEqual(skills['sessions_with_skill'], 1)

    def test_names_a_session_that_holds_most_of_a_metric(self):
        loop = 'while ! adb shell dumpsys window | grep -q Home; do sleep 1; done'
        self.write('-work-app/s6.jsonl', [prompt('check the device'),
                                          assistant(*[use(f'l{n}', 'Bash', command=loop) for n in range(12)])])
        report = doctor.collect(self.home, days=14)
        self.assertEqual(report['concentration']['polling_loop'], {'session': 's6', 'count': 12, 'total': 12, 'share': 1.0})
        self.assertEqual(report['largest_sessions'][0]['session'], 's6')
        self.assertEqual(report['largest_sessions'][0]['polling_loops'], 12)

    def test_until_recounts_an_earlier_window(self):
        self.write('-work-app/s7.jsonl', [
            assistant(use('e1', 'Bash', command='sleep 1'), stamp='2026-01-10T00:00:00.000Z'),
            assistant(use('e2', 'Bash', command='sleep 2'), stamp='2026-01-20T00:00:00.000Z'),
        ])
        end = calendar.timegm(time.strptime('2026-01-12', '%Y-%m-%d'))
        report = doctor.collect(self.home, days=14, now=end)
        self.assertEqual((report['workarounds']['sleep'], report['window_end']), (1, '2026-01-12'))

    def forked(self):
        """A session and a fork of it. A fork copies every event with its `uuid` under a new session ID."""
        usage = {'input_tokens': 10, 'cache_read_input_tokens': 90, 'output_tokens': 5}
        events = [
            prompt('check the log'),
            assistant(use('f1', 'Bash', command='cat log.txt'), call='msg_f1', usage=usage, model='model-a'),
            result('f1', 'Exit code 1', error=True),
            {'type': 'system', 'subtype': 'compact_boundary'},
            say('The log is empty.', call='msg_f2', usage=usage, model='model-a'),
        ]
        original = [dict(event, uuid=f'u{index}', sessionId='z-original') for index, event in enumerate(events)]
        return original, [dict(event, sessionId='a-fork') for event in original]

    def test_a_fork_adds_nothing_for_the_events_it_copies(self):
        original, fork = self.forked()
        self.write('-work-app/z-original.jsonl', original)
        before = doctor.collect(self.home, days=14)
        self.write('-work-aaa/a-fork.jsonl', fork)
        after = doctor.collect(self.home, days=14)
        self.assertEqual(before['compactions'], 1)
        for key in ('sessions', 'sessions_by_project', 'tool_calls', 'tool_errors', 'workarounds', 'replies', 'tokens',
                    'context', 'compactions', 'session_list', 'largest_sessions'):
            self.assertEqual(after[key], before[key], key)

    def test_a_fork_counts_only_what_happened_after_it_split(self):
        original, fork = self.forked()
        self.write('-work-app/z-original.jsonl', original)
        self.write('-work-aaa/a-fork.jsonl', fork + [
            dict(prompt('now fix it'), uuid='n1'),
            dict(assistant(use('n1', 'Read', file_path='/r/log.txt'), call='msg_n1', usage={'input_tokens': 7}), uuid='n2'),
            dict(say('Fixed.', call='msg_n2', usage={'input_tokens': 9}), uuid='n3'),
        ])
        report = doctor.collect(self.home, days=14)
        rows = {row['session']: (row['tool_calls'], row['tool_errors'], row['prompts'], row['compactions'])
                for row in report['session_list']}
        self.assertEqual(rows, {'s1': (6, 1, 1, 0), 'z-origin': (1, 1, 1, 1), 'a-fork': (1, 0, 1, 0)})
        self.assertEqual((report['replies']['count'], report['tokens']['model_calls'], report['tokens']['input']), (3, 4, 36))

    def test_counts_a_model_call_once_when_a_fork_splits_its_lines(self):
        usage = {'input_tokens': 10}
        first = dict(say('Reading.', call='msg_s', usage=usage), uuid='s1')
        self.write('-work-app/z1.jsonl', [dict(prompt('go'), uuid='s0'), first])
        self.write('-work-app/z2.jsonl', [dict(prompt('go'), uuid='s0'), first,
                                          dict(assistant(use('x1', 'Read', file_path='/r/a'), call='msg_s', usage=usage), uuid='s2')])
        self.assertEqual(doctor.collect(self.home, days=14)['tokens']['model_calls'], 1)

    def test_records_the_schema_and_the_claude_code_versions(self):
        self.write('-work-app/s8.jsonl', [dict(prompt('hi'), version='2.1.334'), dict(say('Hello.'), version='2.1.99')])
        report = doctor.collect(self.home, days=14)
        self.assertEqual(report['schema_version'], doctor.SCHEMA)
        self.assertEqual(report['claude_code_versions'], ['2.1.99', '2.1.334'])


class DigestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.transcript = self.tmp / 's.jsonl'
        events = [
            slash('toolkit:orchestrate', 'build T3'),
            assistant(use('a1', 'Agent', subagent_type='android-reviewer', model='opus', description='Review T3', prompt='p' * 40)),
            say('T3 is built.'),
            prompt('Check the device'),
            assistant(use('b1', 'Bash', command='until adb shell true; do sleep 1; done'),
                      use('b2', 'Bash', command=f"curl -H 'Authorization: Bearer {FAKE_JWT}' https://example.test")),
            result('b2', 'Exit code 7', error=True),
            {'type': 'system', 'subtype': 'compact_boundary'},
            say(f'The device shows the screen. The token was {FAKE_JWT}.'),
        ]
        self.transcript.write_text('\n'.join(json.dumps(event) for event in events) + '\n')

    def test_a_slash_command_and_a_typed_prompt_each_start_a_turn(self):
        self.assertEqual(doctor.digest(self.transcript, self.tmp / 'out'), 2)
        prompts = (self.tmp / 'out/prompts.md').read_text()
        self.assertIn('PROMPT: /toolkit:orchestrate build T3', prompts)
        self.assertIn('REPLY BEFORE (tail): T3 is built.', prompts)

    def test_the_timeline_tags_what_a_judge_must_find_and_redacts_tokens(self):
        doctor.digest(self.transcript, self.tmp / 'out')
        timeline = (self.tmp / 'out/timeline.md').read_text()
        for tag in ('AGENT android-reviewer / opus: Review T3', 'POLL loop at line 5', 'TOKEN in a command at line 5',
                    'ERROR Bash [nonzero_exit] line 6', 'COMPACTION at line 7', 'TOOLS: Bash 2'):
            self.assertIn(tag, timeline)
        self.assertNotIn(FAKE_JWT, timeline)
        self.assertIn('<redacted-token>', timeline)

    def test_show_prints_a_redacted_view_of_the_lines_asked_for(self):
        out = io.StringIO()
        doctor.show(self.transcript, 5, 2, out)
        text = out.getvalue()
        self.assertIn('5 assistant CALL Bash', text)
        self.assertIn('6 user RESULT ERROR Exit code 7', text)
        self.assertNotIn(FAKE_JWT, text)
        self.assertNotIn('Check the device', text)


if __name__ == '__main__':
    unittest.main()
