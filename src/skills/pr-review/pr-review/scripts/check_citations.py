#!/usr/bin/env python3
"""Check every file:line a findings.json cites against the commit the review is pinned to.

Stdlib-only. Implements the citation half of protocol.md §6. A citation is a finding's `file` and
`line`, a `symptom_sites` entry, or a backticked span in its prose that is only a citation, such as
`Foo.kt:12`, `src/Foo.kt:12-15` or `:40`. A bare `:N` refers to the last file named before it in
the same text, or to the finding's own file when none was named. A bare file name that several
modules share resolves through a backticked module name just before it, as in `app` `Main.kt:12`.

Errors (exit 1):
  missing     the file is not in the tree at --ref
  ambiguous   a bare file name matches several files, and neither a module name before it nor
              the finding's own module picks one
  range       a cited line is outside the file

Warnings (printed, exit 0 unless there are errors):
  blank       a cited line or range edge is blank, the usual sign of an off-by-one
  token       the identifier quoted just before a citation is not within 3 lines of it

Exit 0 when there are no errors, 1 when there are, and 2 on a usage error.
"""

import argparse
import json
import os
import re
import subprocess
import sys

PROSE_FIELDS = ("finding", "pr_comment", "root_cause", "merge_base_behaviour", "verify_fixed_when")
SPAN_RE = re.compile(r"`([^`\n]+)`")
CITATION_RE = re.compile(r"^(?P<file>[\w.@/-]+\.[A-Za-z0-9]+)?:(?P<a>\d+)(?:-(?P<b>\d+))?$")
FILE_ONLY_RE = re.compile(r"^[\w.@/-]+\.(?:kt|kts|java|swift|m|h|ts|tsx|js|jsx|py|xml|gradle|json|yml|yaml|md)$")
IDENT_RE = re.compile(r"^[A-Za-z_][\w.]*(?:\(\))?$")
NEAR = 3


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)


class Tree:
    """The files at one commit, read lazily."""

    def __init__(self, repo, ref):
        self.repo, self.ref = repo, ref
        out = git(repo, "ls-tree", "-r", "--name-only", ref)
        if out.returncode != 0:
            raise ValueError(out.stderr.strip() or "cannot list %s" % ref)
        self.paths = set(out.stdout.split())
        self.by_name = {}
        for p in self.paths:
            self.by_name.setdefault(os.path.basename(p), []).append(p)
        self._lines = {}

    def lines(self, path):
        if path not in self._lines:
            out = git(self.repo, "show", "%s:%s" % (self.ref, path))
            self._lines[path] = out.stdout.split("\n") if out.returncode == 0 else None
        return self._lines[path]

    def modules(self):
        return {p.split("/", 1)[0] for p in self.paths if "/" in p}

    def resolve(self, name, home, module=None):
        """Return (path, None) or (None, verdict) for a cited file name."""
        name = name.lstrip("/")
        if name in self.paths:
            return name, None
        if "/" in name:
            hits = [p for p in self.paths if p.endswith("/" + name)]
            if len(hits) == 1:
                return hits[0], None
            return (None, "missing") if not hits else (None, "ambiguous")
        hits = self.by_name.get(name, [])
        if len(hits) == 1:
            return hits[0], None
        if not hits:
            return None, "missing"
        for scope in (module, (home or "").split("/", 1)[0]):
            local = [p for p in hits if p.split("/", 1)[0] == scope]
            if len(local) == 1:
                return local[0], None
        return None, "ambiguous"


def citations(finding, modules=()):
    """Yield (path_or_name, a, b, field, quoted_identifier, module) for every citation in a finding."""
    home = finding.get("file") or ""
    if home and finding.get("line"):
        yield home, int(finding["line"]), None, "file", None, None
    for site in finding.get("symptom_sites") or []:
        m = re.match(r"^(.*):(\d+)(?:-(\d+))?$", site)
        if m:
            yield m.group(1), int(m.group(2)), int(m.group(3)) if m.group(3) else None, "symptom_sites", None, None
    for field in PROSE_FIELDS:
        text = finding.get(field) or ""
        last_file, last_module, last_ident, last_end = home, None, None, -1
        for m in SPAN_RE.finditer(text):
            span = m.group(1).strip()
            c = CITATION_RE.match(span)
            if c:
                module = None
                if c.group("file"):
                    last_file = c.group("file")
                    module = last_module if last_module and text[last_end:m.start()].strip() == "" else None
                    last_module = module
                else:
                    module = last_module
                gap = text[last_end:m.start()] if last_end >= 0 else ""
                ident = last_ident if last_ident and len(gap) <= 80 and ". " not in gap else None
                b = int(c.group("b")) if c.group("b") else None
                yield last_file, int(c.group("a")), b, field, ident, module
                last_ident, last_end = None, m.end()
            elif span in modules:
                last_module, last_end = span, m.end()
            elif FILE_ONLY_RE.match(span):
                last_file, last_module, last_ident, last_end = span, None, None, m.end()
            elif IDENT_RE.match(span):
                last_ident, last_end = span, m.end()


def check(doc, tree):
    """Return a list of (level, finding_id, citation, message)."""
    results = []
    for f in doc.get("findings", []):
        fid = f.get("id", "?")
        for name, a, b, field, ident, module in citations(f, tree.modules()):
            label = "%s:%d%s" % (os.path.basename(name), a, "-%d" % b if b else "")
            path, verdict = tree.resolve(name, f.get("file"), module)
            if verdict:
                results.append(("error", fid, label, "%s file %s (%s)" % (verdict, name, field)))
                continue
            lines = tree.lines(path)
            end = b or a
            if lines is None or a < 1 or end < a or end > len(lines):
                size = 0 if lines is None else len(lines)
                results.append(("error", fid, label, "range: %s has %d lines (%s)" % (path, size, field)))
                continue
            edges = {a, end}
            if any(not lines[n - 1].strip() for n in edges):
                results.append(("warn", fid, label, "blank line at a cited edge in %s (%s)" % (path, field)))
            if ident:
                key = ident.rstrip("()").rsplit(".", 1)[-1]
                window = "\n".join(lines[max(0, a - 1 - NEAR):end + NEAR])
                if key not in window:
                    results.append(("warn", fid, label,
                                    "`%s` is not within %d lines of %s (%s)" % (ident, NEAR, path, field)))
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check a review's file:line citations against the pinned commit.")
    ap.add_argument("findings", help="the review's findings.json")
    ap.add_argument("--ref", required=True, help="the commit the review is pinned to, such as SOURCE_HEAD")
    ap.add_argument("--repo", default=".", help="repository to read the tree from (default: the current directory)")
    ap.add_argument("--json", action="store_true", help="print the results as JSON")
    args = ap.parse_args(argv)
    try:
        doc = json.load(open(args.findings))
    except (OSError, ValueError) as err:
        print("cannot read %s: %s" % (args.findings, err), file=sys.stderr)
        return 2
    try:
        tree = Tree(args.repo, args.ref)
    except ValueError as err:
        print(err, file=sys.stderr)
        return 2
    results = check(doc, tree)
    if args.json:
        print(json.dumps([{"level": lv, "id": i, "citation": c, "message": m} for lv, i, c, m in results], indent=2))
    else:
        for level, fid, cite, msg in results:
            print("%-5s %-4s %s  %s" % (level, fid, cite, msg))
        errors = sum(1 for r in results if r[0] == "error")
        print("%d error(s), %d warning(s)" % (errors, len(results) - errors))
    return 1 if any(r[0] == "error" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
