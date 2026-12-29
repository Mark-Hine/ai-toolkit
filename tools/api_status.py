#!/usr/bin/env python3
"""Check that the APIs the rules recommend are not deprecated or gone. Standard library only.

`tools/api_status.toml` lists each API with the reference page that states its status. Result classes: OK,
DEPRECATED (in a stable release), PRE-RELEASE (deprecated only in an alpha, beta or rc, warn), GONE (no
page, or the page no longer names the member) and UNREACHABLE (the page could not be read). Exit 1 on
DEPRECATED, GONE or UNREACHABLE. A deprecation announced only in release notes is not found.
"""
import argparse
import gzip
import json
import re
import sys
import tomllib
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import linkcheck  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'tools/api_status.toml'
KINDS = ('apple', 'android', 'javadoc')
APPLE = 'https://developer.apple.com/tutorials/data/documentation/{}.json'
ANDROID = 'https://developer.android.com/reference/kotlin/{}'
PRE_RELEASE = re.compile(r'-(alpha|beta|rc)', re.I)


def load(path=CONFIG):
    config = tomllib.loads(path.read_text())
    config['hosts'] = tomllib.loads((ROOT / 'tools/linkcheck.toml').read_text()).get('hosts', {})
    return config


def page_url(entry):
    if 'apple' in entry:
        return APPLE.format(entry['apple'])
    return ANDROID.format(entry['android']) if 'android' in entry else entry['javadoc']


def lint(config, root):
    """(errors, warnings). A stale name only wastes a request, so it is a warning."""
    text = '\n'.join(p.read_text(errors='replace') for pattern in config['include'] for p in sorted(root.glob(pattern))
                     if p.name != 'source-anchors.md')
    errors, warnings, seen = [], [], set()
    for entry in config['api']:
        kinds = [k for k in KINDS if k in entry]
        if len(kinds) != 1:
            errors.append(f'{entry["name"]}: needs exactly one of {", ".join(KINDS)}')
            continue
        key = (page_url(entry), entry.get('member'))
        if key in seen:
            errors.append(f'{entry["name"]}: listed twice')
        seen.add(key)
        if not re.search(rf'\b{re.escape(entry["name"])}\b', text):
            warnings.append(f'{entry["name"]}: no rule uses this name any more, remove it')
    return errors, warnings


def apple_status(body, entry):
    data = json.loads(body)
    rows = data.get('metadata', {}).get('platforms') or []
    ios = [row for row in rows if row.get('name') == 'iOS']
    if ios:
        since = ios[0].get('deprecatedAt')
        return ('DEPRECATED', f'iOS {since}' if since else 'iOS') if since or ios[0].get('deprecated') else ('OK', '')
    return ('DEPRECATED', 'see the page') if data.get('deprecationSummary') else ('OK', '')


def deprecation(html):
    """(deprecated, version or '') for one member or class block of an Android reference page."""
    found = re.search(r'Deprecated in\s*(?:<a[^>]*>)?\s*([^<]+)', html)
    return bool(found) or 'is deprecated.' in html, found[1].strip() if found else ''


def android_status(html, entry):
    if '<h1' not in html and '<h3' not in html:
        return 'UNREACHABLE', 'the page has no reference content'
    if 'member' not in entry:
        head = html[max(html.find('<h1'), 0):]
        blocks = [head[:head.find('<h2')] if '<h2' in head else head]
    else:
        heads = list(re.finditer(r'<h3[^>]*\bdata-text="(?:[^"]*\.)?([^".]+)"', html))
        ends = [m.start() for m in heads[1:]] + [len(html)]
        blocks = [html[m.start():end] for m, end in zip(heads, ends) if m[1] == entry['member']]
        if not blocks:
            return 'GONE', f'the page no longer names {entry["member"]}'
    states = [deprecation(block) for block in blocks]
    if not all(deprecated for deprecated, _ in states):
        return 'OK', ''  # one overload is still current
    versions = [version for _, version in states if version]
    status = 'PRE-RELEASE' if versions and all(PRE_RELEASE.search(v) for v in versions) else 'DEPRECATED'
    return status, ', '.join(sorted(set(versions))) or 'see the page'


def javadoc_status(html, entry):
    start = html.find('class="class-description"')
    if start < 0:
        return 'UNREACHABLE', 'the page has no class description'
    end = html.find('</section>', start)
    return ('DEPRECATED', 'see the page') if 'deprecated-label' in html[start:end] else ('OK', '')


def check(entry, checker):
    url = page_url(entry)
    result = {'name': entry['name'], 'url': url}
    host, policy = checker.host_policy(url)
    attempts, status, body = checker.config.get('retries', 3), None, b''
    detail = ''
    with checker.lock_for(host, policy):
        for attempt in range(attempts):
            try:
                status, _, body = checker.request(url, policy, 'GET')
                break
            except urllib.error.HTTPError as exc:
                status, detail = exc.code, f'HTTP {exc.code}'
                if exc.code != 429 and exc.code < 500:
                    break
            except Exception as exc:  # noqa: BLE001 - reported as UNREACHABLE
                status, detail = None, type(exc).__name__
            checker.wait(attempt, attempts)
    if status in (404, 410):
        return dict(result, status='GONE', detail=detail)
    if status != 200:
        return dict(result, status='UNREACHABLE', detail=detail)
    if body[:2] == b'\x1f\x8b':
        body = gzip.decompress(body)
    read = apple_status if 'apple' in entry else android_status if 'android' in entry else javadoc_status
    try:
        state, detail = read(body.decode('utf-8', errors='replace'), entry)
    except (ValueError, AttributeError) as exc:
        state, detail = 'UNREACHABLE', type(exc).__name__
    return dict(result, status=state, detail=detail)


def report(results):
    counts = {}
    for r in results:
        counts[r['status']] = counts.get(r['status'], 0) + 1
    lines = [f'# API status, {len(results)} checked', '', '| Status | Count |', '|---|---|']
    lines += [f'| {k} | {v} |' for k, v in sorted(counts.items())] + ['']
    for status in ('DEPRECATED', 'GONE', 'UNREACHABLE', 'PRE-RELEASE'):
        rows = [r for r in results if r['status'] == status]
        if rows:
            lines += [f'## {status}', '', '| API | Detail | Page |', '|---|---|---|']
            lines += [f'| `{r["name"]}` | {r["detail"]} | {r["url"]} |' for r in rows] + ['']
    return '\n'.join(lines), counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--lint', action='store_true', help='check the list offline')
    parser.add_argument('--only', help='check only APIs whose name contains this substring')
    parser.add_argument('--report', type=Path, help='write a markdown report here')
    args = parser.parse_args(argv)
    config = load()
    if args.lint:
        errors, warnings = lint(config, ROOT)
        for w in warnings:
            print(f'::warning::{w}')
        for e in errors:
            print(f'::error::{e}')
        print(f'api_status: {len(config["api"])} APIs, {len(errors)} errors, {len(warnings)} warnings')
        return 1 if errors else 0
    entries = [e for e in config['api'] if not args.only or args.only in e['name']]
    checker = linkcheck.Checker(config)
    with ThreadPoolExecutor(max_workers=config.get('workers', 8)) as pool:
        results = list(pool.map(lambda e: check(e, checker), entries))
    text, counts = report(results)
    print(text)
    if args.report:
        args.report.write_text(text)
    return 1 if any(counts.get(s) for s in ('DEPRECATED', 'GONE', 'UNREACHABLE')) else 0


if __name__ == '__main__':
    sys.exit(main())
