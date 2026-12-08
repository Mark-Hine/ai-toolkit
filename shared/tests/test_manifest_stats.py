"""Figures from the pr-review manifest counter (protocol.md §6), run against a scratch promotion history."""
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
    'manifest_stats', REPO_ROOT / 'claude/plugins/pr-review/skills/pr-review/scripts/manifest_stats.py')
manifest_stats = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manifest_stats)

ENV = dict(os.environ, GIT_AUTHOR_NAME='Test', GIT_AUTHOR_EMAIL='test@example.com',
           GIT_COMMITTER_NAME='Test', GIT_COMMITTER_EMAIL='test@example.com', GIT_CONFIG_GLOBAL=os.devnull)
LONG = ''.join('val line%d = %d\n' % (n, n) for n in range(40))


class ManifestStatsTests(unittest.TestCase):
    """A sit branch that takes one release merge of develop, which holds 2 feature PRs and a back-merge."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        self.write('old/Same.kt', LONG)
        self.write('old/Edited.kt', LONG.replace('line', 'item'))
        self.commit('base')
        self.base = self.git('rev-parse', 'HEAD')
        self.git('branch', 'sit')
        self.git('checkout', '-q', '-b', 'develop')

        self.git('checkout', '-q', '-b', 'feat/ABC-12', self.base)
        self.write('b.kt', 'b\n')
        self.commit('ABC 12 spaced key in the subject')

        self.git('checkout', '-q', '-b', 'feat/ABC-10', 'develop')
        self.write('a.kt', 'a\n')
        self.commit('ABC-10 add a')
        self.write('a.kt', 'a2\n')
        self.commit('fix things', 'Refs ABC_11 in the body only.')
        self.git('checkout', '-q', 'develop')
        self.git('merge', '-q', '--no-ff', '-m', 'Merged PR 5: [ABC-10] Feature A', 'feat/ABC-10')

        self.git('checkout', '-q', 'feat/ABC-12')
        self.git('merge', '-q', '--no-ff', '-m', "Merge branch 'develop' into feat/ABC-12", 'develop')
        self.write('b.kt', 'b2\n')
        self.commit('tidy')
        (self.repo / 'archive').mkdir()
        self.git('mv', 'old/Same.kt', 'archive/Same.kt')
        self.git('mv', 'old/Edited.kt', 'archive/Edited.kt')
        with open(self.repo / 'archive/Edited.kt', 'a') as fh:
            fh.write('val added = true\n')
        self.commit('ABC-13 archive the old screens')
        self.git('checkout', '-q', 'develop')
        self.git('merge', '-q', '--no-ff', '-m', 'Merged PR 6: Feature B', 'feat/ABC-12')

        self.git('checkout', '-q', 'sit')
        self.git('merge', '-q', '--no-ff', '-m', 'Merged PR 7: Release 1', 'develop')
        self.head = self.git('rev-parse', 'HEAD')
        self.stats = manifest_stats.stats(str(self.repo), self.base, self.head, 'ABC')

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(['git', '-c', 'commit.gpgsign=false', *args], cwd=self.repo, env=ENV,
                              capture_output=True, text=True, check=True).stdout.strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, subject, body=None):
        if not (self.repo / '.git').exists():
            self.git('init', '-q', '-b', 'main')
        self.git('add', '-A')
        self.git('commit', '-q', '-m', subject, *(['-m', body] if body else []))

    def test_commit_counts(self):
        self.assertEqual(9, self.stats['commits'])
        self.assertEqual(5, self.stats['non_merge_commits'])

    def test_merges_split_into_release_feature_and_back_merges(self):
        m = self.stats['merges']
        self.assertEqual(4, m['total'])
        self.assertEqual(m['total'], m['git_log_merges'])
        self.assertEqual(['Merged PR 7: Release 1'], [r['subject'] for r in m['release']])
        self.assertEqual({'Merged PR 5: [ABC-10] Feature A', 'Merged PR 6: Feature B'},
                         {r['subject'] for r in m['feature']})
        self.assertEqual(["Merge branch 'develop' into feat/ABC-12"], [r['subject'] for r in m['back']])

    def test_ticket_keys_in_every_form_and_the_body_only_ones(self):
        keys = {k['key']: k for k in self.stats['ticket_keys']}
        self.assertEqual(['ABC-10', 'ABC-11', 'ABC-12', 'ABC-13'], sorted(keys))
        self.assertEqual(['ABC-11'], self.stats['body_only_keys'])
        self.assertGreaterEqual(keys['ABC-12']['subject'], 1)

    def test_unticketed_non_merge_commits_by_sha_and_author(self):
        self.assertEqual([('tidy', 'Test')], [(r['subject'], r['author']) for r in self.stats['unticketed']])
        self.assertEqual(9, len(self.stats['unticketed'][0]['sha']))

    def test_renames_keep_r100_apart_from_edited_moves(self):
        r, f = self.stats['renames'], self.stats['files']
        self.assertEqual([{'old': 'old/Same.kt', 'new': 'archive/Same.kt'}], r['r100'])
        self.assertEqual(['archive/Edited.kt'], [x['new'] for x in r['edited']])
        self.assertRegex(r['edited'][0]['similarity'], r'^R0\d\d$')
        self.assertEqual((2, 0, 0, 2), (f['added'], f['modified'], f['deleted'], f['renamed']))
        self.assertEqual(f['total'], 4)

    def test_shortstat_with_and_without_whitespace(self):
        self.assertIn('4 files changed', self.stats['shortstat'])
        self.assertIn('files changed', self.stats['shortstat_ignore_space'])

    def test_key_is_inferred_when_not_given(self):
        s = manifest_stats.stats(str(self.repo), self.base, self.head)
        self.assertEqual(('ABC', True), (s['ticket_key'], s['ticket_key_inferred']))

    def test_text_lines_carry_fixed_labels_for_claims(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = manifest_stats.main([self.base, self.head, '--ticket-key', 'ABC', '--repo', str(self.repo)])
        self.assertEqual(0, code)
        for line in ('commits: 9', 'non-merge commits: 5', 'merges: 4 (git log --merges: 4)',
                     '  release merges (first-parent): 1', '  feature merges: 2', '  back-merges: 1',
                     'ticket keys: 4', 'keys only in bodies: 1: ABC-11', 'unticketed non-merge commits: 1',
                     'renames R100 (unchanged): 1', 'renames R0xx (edited): 1', '  archive: R100 1, R0'):
            self.assertIn(line, out.getvalue())

    def test_back_merge_subjects(self):
        integration = manifest_stats.INTEGRATION_BRANCHES
        for subject, kind in (("Merge branch 'develop' of https://host/repo into feat/x", 'back'),
                              ("Merge branch 'Develop' into feat/x", 'back'),
                              ("Merge remote-tracking branch 'origin/develop' into fix/a", 'back'),
                              ("Merge branch 'feature/develop' into feat/x", 'feature'),
                              ("Merge branch 'feat/x' into develop", 'feature'),
                              ("Merge branch 'develop' into 'main'", 'feature'),
                              ("Merge branch 'develop' into 'feat/y'", 'back'),
                              ("Merge remote-tracking branch 'upstream/release/sit' into feat/x", 'back'),
                              ("Merge branch 'develop' into release/1.2", 'feature'),
                              ('Merged PR 5: Feature A', 'feature')):
            with self.subTest(subject=subject):
                self.assertEqual(kind, manifest_stats.classify_merge(subject, integration))

    def test_a_ref_that_reads_as_an_option_is_refused(self):
        with self.assertRaises(manifest_stats.GitError):
            manifest_stats.stats(str(self.repo), '--output=x', self.head)
        self.assertFalse((self.repo / 'x').exists())

    def test_a_base_that_is_not_an_ancestor_of_the_head_is_refused(self):
        self.git('checkout', '-q', '-b', 'hotfix', self.base)
        self.write('only-on-hotfix.kt', 'h\n')
        self.commit('hotfix')
        with self.assertRaisesRegex(manifest_stats.GitError, 'is not an ancestor'):
            manifest_stats.stats(str(self.repo), 'hotfix', self.head)
        with self.assertRaisesRegex(manifest_stats.GitError, 'is not an ancestor'):
            manifest_stats.stats(str(self.repo), self.head, self.base)

    def test_the_second_shortstat_ignores_whitespace(self):
        self.write('b.kt', 'b2   \n')
        self.commit('ABC-14 trailing spaces only')
        s = manifest_stats.stats(str(self.repo), self.head, self.git('rev-parse', 'HEAD'), 'ABC')
        self.assertIn('1 file changed', s['shortstat'])
        self.assertEqual('', s['shortstat_ignore_space'])

    def test_json_and_a_bad_range(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, manifest_stats.main([self.base, self.head, '--json', '--repo', str(self.repo)]))
            self.assertEqual(2, manifest_stats.main(['nope', self.head, '--repo', str(self.repo)]))
        self.assertEqual(9, json.loads(out.getvalue())['commits'])


if __name__ == '__main__':
    unittest.main()
