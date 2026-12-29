"""Deprecated API check, tested against a fake opener. No network."""
import importlib.util
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('api_status', REPO / 'tools/api_status.py')
api_status = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(api_status)

APPLE = 'https://developer.apple.com/tutorials/data/documentation/uikit/x.json'


def member(name, args, deprecated):
    note = '<p><strong>This function is deprecated.</strong> Use the other one.</p>' if deprecated else ''
    return f'<h3 id="{name}({args})" data-text="{name}">{name}</h3><p>Text.</p>{note}'


class ApiStatusTest(unittest.TestCase):
    def status(self, entry, body, code=200):
        def opener(url, method, headers, timeout):
            if code >= 400:
                raise urllib.error.HTTPError(url, code, 'x', {}, None)
            return code, url, body if isinstance(body, bytes) else body.encode()
        checker = api_status.linkcheck.Checker({'retries': 2, 'hosts': {}}, opener=opener, sleep=lambda s: None)
        return api_status.check(dict({'name': 'x'}, **entry), checker)['status']

    def apple(self, *platforms, **metadata):
        return self.status({'apple': 'uikit/x'}, json.dumps({'metadata': dict(metadata, platforms=list(platforms))}))

    def test_apple_reads_the_ios_row_only(self):
        self.assertEqual('OK', self.apple({'name': 'iOS', 'introducedAt': '17.0'}, {'name': 'macOS', 'deprecatedAt': '14.0'}))
        self.assertEqual('DEPRECATED', self.apple({'name': 'iOS', 'introducedAt': '11.0', 'deprecatedAt': '27.0'}))
        self.assertEqual('DEPRECATED', self.apple({'name': 'iOS', 'deprecated': True}))

    def test_apple_page_without_platforms_reads_the_summary(self):
        self.assertEqual('OK', self.status({'apple': 'x'}, json.dumps({'metadata': {}})))
        self.assertEqual('DEPRECATED', self.status({'apple': 'x'}, json.dumps({'metadata': {}, 'deprecationSummary': [{'text': 'Use y.'}]})))

    def test_android_member_is_deprecated_only_when_every_overload_is(self):
        entry = {'android': 'androidx/p/package-summary', 'member': 'rule'}
        other = member('other', '', True)
        self.assertEqual('DEPRECATED', self.status(entry, member('rule', '', True) + member('rule', 'A', True) + '<h3 id="z()"></h3>'))
        self.assertEqual('OK', self.status(entry, member('rule', '', True) + member('rule', 'A', False) + other))
        self.assertEqual('GONE', self.status(entry, other))

    def test_android_class_ignores_a_deprecated_member(self):
        page = '<h1>C</h1><p>Text.</p><h2 id="summary">Summary</h2>' + member('old', '', True)
        self.assertEqual('OK', self.status({'android': 'androidx/p/C'}, page))
        page = '<h1>C</h1><div id="deprecated-in">Deprecated in <a>1.1.0</a></div><h2 id="summary">Summary</h2>'
        self.assertEqual('DEPRECATED', self.status({'android': 'androidx/p/C'}, page))

    def test_a_deprecation_in_a_pre_release_is_only_a_warning(self):
        entry = {'android': 'androidx/p/package-summary', 'member': 'rule'}
        page = member('rule', '', True) + '<div id="deprecated-in">Deprecated in <a href="#">{}</a></div>'
        self.assertEqual('PRE-RELEASE', self.status(entry, page.format('1.14.0-alpha03')))
        self.assertEqual('DEPRECATED', self.status(entry, page.format('1.14.0')))

    def test_javadoc_reads_the_class_description(self):
        nav = '<li><a href="deprecated-list.html">Deprecated</a></li>'
        doc = nav + '<section class="class-description">{}</section><section class="summary"><span class="deprecated-label">Deprecated.</span></section>'
        self.assertEqual('OK', self.status({'javadoc': 'https://d/x.html'}, doc.format('Text.')))
        self.assertEqual('DEPRECATED', self.status({'javadoc': 'https://d/x.html'}, doc.format('<span class="deprecated-label">Deprecated.</span>')))

    def test_a_missing_page_is_gone_and_a_failing_host_is_unreachable(self):
        self.assertEqual('GONE', self.status({'javadoc': 'https://d/x.html'}, '', 404))
        self.assertEqual('UNREACHABLE', self.status({'apple': 'uikit/x'}, '', 503))
        self.assertEqual('UNREACHABLE', self.status({'apple': 'uikit/x'}, 'not json'))
        self.assertEqual('UNREACHABLE', self.status({'javadoc': 'https://d/x.html'}, '<html>Robot check</html>'))

    def test_lint_wants_one_lookup_and_a_name_the_rules_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'rule.md').write_text('Use `goodName` here.')
            entries = [{'name': 'goodName', 'apple': 'a/b'}, {'name': 'staleName', 'apple': 'a/c'},
                       {'name': 'goodName'}, {'name': 'goodName', 'apple': 'a/b', 'javadoc': 'https://d'}]
            errors, warnings = api_status.lint({'include': ['*.md'], 'api': entries}, Path(tmp))
        self.assertEqual(2, len(errors))
        self.assertEqual(1, len(warnings))
        self.assertIn('staleName', warnings[0])

    def test_the_committed_list_is_valid(self):
        self.assertEqual([], api_status.lint(api_status.load(), REPO)[0])


if __name__ == '__main__':
    unittest.main()
