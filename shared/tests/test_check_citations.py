"""Verdicts of the pr-review citation check (protocol.md §6), run against a scratch repository."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'check_citations', REPO_ROOT / 'claude/plugins/pr-review/skills/pr-review/scripts/check_citations.py')
check_citations = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_citations)

ENV = dict(os.environ, GIT_AUTHOR_NAME='Test', GIT_AUTHOR_EMAIL='test@example.com',
           GIT_COMMITTER_NAME='Test', GIT_COMMITTER_EMAIL='test@example.com', GIT_CONFIG_GLOBAL=os.devnull)

STORE = '\n'.join(['class Store {', '', '    /**', '     * Gate on the flag and the release.', '     */',
                   '    fun isReleaseEnabled(): Boolean = false', '}']) + '\n'
VIEW = '\n'.join(['fun Screen() {', '    val total = getAmount()', '}']) + '\n'
MAIN = 'class MainActivity\n'


class CitationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        files = {'Core/src/Store.kt': STORE, 'Core/src/View.kt': VIEW,
                 'app/src/MainActivity.kt': MAIN, 'nz/src/MainActivity.kt': MAIN}
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git('init', '-q', '-b', 'main')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'base')
        self.tree = check_citations.Tree(str(self.repo), 'HEAD')

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(['git', '-c', 'commit.gpgsign=false', *args], cwd=self.repo, env=ENV,
                       capture_output=True, text=True, check=True)

    def verdicts(self, finding):
        finding = dict({'id': 'M1', 'file': 'Core/src/Store.kt', 'line': 6}, **finding)
        return [(level, msg.split(' ', 1)[0]) for level, _, _, msg in
                check_citations.check({'findings': [finding]}, self.tree)]

    def test_clean_citations_pass(self):
        self.assertEqual(self.verdicts({'finding': '`isReleaseEnabled` (`Store.kt:6`) and `Core/src/View.kt:2`.'}), [])

    def test_missing_file_and_out_of_range_line_are_errors(self):
        self.assertEqual(self.verdicts({'finding': 'See `Gone.kt:3` and `Store.kt:40`.'}),
                         [('error', 'missing'), ('error', 'range:')])

    def test_bare_line_refers_to_the_last_named_file(self):
        # View.kt has 3 lines, so `:6` after naming it is out of range even though Store.kt:6 exists.
        self.assertEqual(self.verdicts({'finding': 'The header (`View.kt:2`) and the getter at `:6`.'}),
                         [('error', 'range:')])

    def test_blank_edge_warns_of_an_off_by_one(self):
        self.assertEqual(self.verdicts({'finding': 'The rule at `Store.kt:2-5`.'}), [('warn', 'blank')])

    def test_quoted_identifier_far_from_its_line_warns(self):
        self.assertEqual(self.verdicts({'finding': '`getAmount` (`Store.kt:6`) is never shown.'}),
                         [('warn', '`getAmount`')])

    def test_shared_file_name_needs_a_module(self):
        self.assertEqual(self.verdicts({'finding': 'Both shells: `MainActivity.kt:1`.'}), [('error', 'ambiguous')])
        self.assertEqual(self.verdicts({'finding': 'Both shells: `app` `MainActivity.kt:1`, `nz` `MainActivity.kt:1`.'}), [])

    def test_symptom_sites_are_checked(self):
        self.assertEqual(self.verdicts({'symptom_sites': ['Core/src/View.kt:9']}), [('error', 'range:')])

    def test_bare_line_in_a_sentence_naming_two_files_is_an_error(self):
        # PR 79796 bound a bare `:242` to the wrong file this way.
        self.assertEqual(self.verdicts({'finding': 'The gate in `View.kt:2` and `Store.kt:6`, starting at `:3`.'}),
                         [('error', 'bare:')])
        self.assertEqual(self.verdicts({'finding': 'Both View.kt and `Store.kt` matter, see `:6`.'}),
                         [('error', 'bare:')])

    def test_bare_line_after_one_named_file_still_binds_to_it(self):
        self.assertEqual(self.verdicts({'finding': '`Store.kt` is unchanged. The getter at `:6` still returns false.'}),
                         [])

    def test_cited_line_holding_none_of_the_sentences_identifiers_warns(self):
        self.assertEqual(self.verdicts({'finding': '`total` is shown at `View.kt:1`.'}), [('warn', 'lines:')])
        # The identifier sits on another file's cited line, so this line needs none.
        self.assertEqual(self.verdicts({'finding': '`total` (`View.kt:2`) and the class at `Store.kt:1`.'}), [])

    def test_a_repeat_citation_of_the_same_file_keeps_the_identifier(self):
        self.assertEqual(self.verdicts({'finding': '`total` at `View.kt:2` and again at `View.kt:1`.'}),
                         [('warn', 'lines:')])

    def test_prose_that_looks_like_a_file_name_is_not_a_file(self):
        self.assertEqual(self.verdicts({'finding': 'Next.js and `Store.kt` both matter, see `:6`.'}), [])

    def test_a_wrapped_line_does_not_end_a_sentence(self):
        self.assertEqual(self.verdicts({'finding': 'The screen is `View.kt` and\n`Store.kt` has the getter at `:6`.'}),
                         [('error', 'bare:')])
        # A blank line or a new list item does end one.
        for text in ('The screen is `View.kt`.\n\n`Store.kt` has the getter at `:6`',
                     '- The screen is `View.kt`\n- `Store.kt` has the getter at `:6`'):
            with self.subTest(text=text):
                self.assertEqual(self.verdicts({'finding': text}), [])

    def test_an_identifier_after_its_citation_binds_to_it(self):
        self.assertEqual(self.verdicts({'finding': '`View.kt:2` shows `total` and `Store.kt:6` holds `isReleaseEnabled`.'}),
                         [])

    def test_carried_over_rows_are_checked(self):
        doc = {'findings': [], 'carried_over': [{'id': '79310-M1', 'evidence': '`Store.kt` is unchanged. `:40` still.'}]}
        self.assertEqual([('error', '79310-M1')], [(lv, fid) for lv, fid, _, _ in check_citations.check(doc, self.tree)])

    def test_main_exit_codes(self):
        good = self.repo / 'good.json'
        good.write_text(json.dumps({'findings': [{'id': 'N1', 'file': 'Core/src/View.kt', 'line': 2}]}))
        bad = self.repo / 'bad.json'
        bad.write_text(json.dumps({'findings': [{'id': 'N1', 'file': 'Core/src/View.kt', 'line': 30}]}))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(check_citations.main([str(good), '--ref', 'HEAD', '--repo', str(self.repo)]), 0)
            self.assertEqual(check_citations.main([str(bad), '--ref', 'HEAD', '--repo', str(self.repo)]), 1)
            self.assertEqual(check_citations.main([str(good), '--ref', 'nope', '--repo', str(self.repo)]), 2)


if __name__ == '__main__':
    unittest.main()
