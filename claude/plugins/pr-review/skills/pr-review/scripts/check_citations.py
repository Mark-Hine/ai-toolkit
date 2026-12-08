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
  bare        a bare `:N` sits in a sentence that names more than one file, so a reader cannot
              tell which file it means. The check binds it to the last file named

Warnings (printed, exit 0 unless there are errors):
  blank       a cited line or range edge is blank, the usual sign of an off-by-one
  token       the identifier quoted just before a citation is not within 3 lines of it, unless it
              sits within 3 lines of the citation before it in the same text
  lines       a sentence quotes identifiers that none of its cited lines hold, and this cited
              line or range holds none of them either

The rows of a `carried_over` table are checked the same way as findings, through their `evidence`.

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
FILE_WORD_RE = re.compile(r"(?<![\w/.@-])[\w.@-]+\.(?:kt|kts|java|swift|m|h|ts|tsx|js|jsx|py|xml|gradle|json|yml|yaml|md)"
                          r"(?![\w])")
# A sentence ends at a full stop, question or exclamation mark before a space, or at a line break.
# A line break ends a sentence only before a blank line, a list item, a heading, a quote or a table
# row. A sentence wrapped across lines stays one sentence.
SENTENCE_END_RE = re.compile(r"[.!?](?=\s)|\n(?=[ \t]*(?:\n|[-*+>#|]\s?|\d+[.)]\s|$))")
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
    """Yield (path_or_name, a, b, field, quoted_identifier, module, offset) for every citation in a finding.

    `offset` is where the citation starts in a prose field, and -1 for `file` and `symptom_sites`.
    """
    home = finding.get("file") or ""
    if home and finding.get("line"):
        yield home, int(finding["line"]), None, "file", None, None, -1
    for site in finding.get("symptom_sites") or []:
        m = re.match(r"^(.*):(\d+)(?:-(\d+))?$", site)
        if m:
            yield (m.group(1), int(m.group(2)), int(m.group(3)) if m.group(3) else None, "symptom_sites",
                   None, None, -1)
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
                yield last_file, int(c.group("a")), b, field, ident, module, m.start()
                last_ident, last_end = None, m.end()
            elif span in modules:
                last_module, last_end = span, m.end()
            elif FILE_ONLY_RE.match(span):
                last_file, last_module, last_ident, last_end = span, None, None, m.end()
            elif IDENT_RE.match(span):
                last_ident, last_end = span, m.end()


def ident_key(ident):
    return ident.rstrip("()").rsplit(".", 1)[-1]


def sentences(text):
    """Return (start, end) for each sentence, ignoring full stops inside backticks."""
    masked = SPAN_RE.sub(lambda m: "`" + "x" * (len(m.group(0)) - 2) + "`", text)
    bounds = [0] + [m.end() for m in SENTENCE_END_RE.finditer(masked)] + [len(text)]
    return list(zip(bounds, bounds[1:]))


def sentence_checks(f, text, field, cited, modules, names=None):
    """Errors for an ambiguous bare `:N`, warnings for cited lines that hold none of their identifiers.

    `cited` holds (offset, label, lines_text, token_warned) for each citation in this field that
    resolved. `names` is the set of file names in the tree. A file name outside backticks counts as
    named only when the tree has it, so prose such as "Next.js" is not taken for a file.

    A citation's identifiers are the backticked ones between it and its neighbouring citations in the
    sentence, before and after it, so "`A.kt:2` calls `bar()`" binds `bar()` to `A.kt:2`. One with none
    of its own, such as "again at `A.kt:6`", takes those of the citation before it when both cite the
    same file. A citation warns when it has identifiers and its lines hold none of them, or when the
    sentence quotes an identifier that no cited line holds and this line holds none of the sentence's
    identifiers.
    """
    fid, results = f.get("id", "?"), []
    by_offset = {c[0]: c for c in cited}
    for start, end in sentences(text):
        sentence = text[start:end]
        files, bare, idents = set(), [], []
        items = []  # ("ident", span) or ("cite", entry), in sentence order
        for m in SPAN_RE.finditer(sentence):
            span = m.group(1).strip()
            c = CITATION_RE.match(span)
            if c and c.group("file"):
                files.add(os.path.basename(c.group("file")))
            elif c:
                bare.append(span)
            elif FILE_ONLY_RE.match(span):
                files.add(os.path.basename(span))
            elif IDENT_RE.match(span) and span not in modules:
                idents.append(span)
                items.append(("ident", span))
            entry = by_offset.get(start + m.start()) if c else None
            if entry:
                items.append(("cite", entry))
        bound, prev = [], None
        cites = [k for k, item in enumerate(items) if item[0] == "cite"]
        for n, k in enumerate(cites):
            lo = cites[n - 1] + 1 if n else 0
            hi = cites[n + 1] if n + 1 < len(cites) else len(items)
            entry = items[k][1]
            name = entry[1].rsplit(":", 1)[0]
            near = [v for kind, v in items[lo:hi] if kind == "ident"]
            mine = near or (prev[1] if prev and prev[0] == name else [])
            bound.append((entry, mine))
            prev = (name, mine)
        words = {os.path.basename(w) for w in FILE_WORD_RE.findall(SPAN_RE.sub(" ", sentence))}
        files |= words if names is None else words & names
        if bare and len(files) > 1:
            for span in bare:
                results.append(("error", fid, span, "bare: the sentence names %s, so `%s` is ambiguous. Name the file "
                                "(%s)" % (", ".join(sorted(files)), span, field)))
        keys = {ident_key(i) for i in idents}
        unheld = keys - {k for entry, _ in bound for k in keys if k in entry[2]}
        for entry, mine in bound:
            if entry[3]:
                continue
            mine_keys = {ident_key(i) for i in mine}
            holds_mine = any(k in entry[2] for k in mine_keys)
            holds_any = any(k in entry[2] for k in keys)
            if (mine_keys and not holds_mine) or (unheld and not holds_any):
                shown = mine if mine_keys and not holds_mine else idents
                results.append(("warn", fid, entry[1], "lines: %s holds none of %s (%s)" % (
                    entry[1], ", ".join("`%s`" % i for i in shown), field)))
    return results


def entries(doc):
    """Findings, then the rows of a carried_over table as findings with no home file."""
    out = list(doc.get("findings", []))
    for row in doc.get("carried_over") or []:
        if isinstance(row, dict) and isinstance(row.get("evidence"), str):
            out.append({"id": row.get("id", "?"), "finding": row["evidence"]})
    return out


def check(doc, tree):
    """Return a list of (level, finding_id, citation, message)."""
    results = []
    modules, names = tree.modules(), set(tree.by_name)
    for f in entries(doc):
        fid = f.get("id", "?")
        cited, prev_window = {}, {}
        for name, a, b, field, ident, module, offset in citations(f, modules):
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
            token_warned = False
            window = "\n".join(lines[max(0, a - 1 - NEAR):end + NEAR])
            # An identifier that follows a citation and sits near it, as `bar()` in "`A.kt:2` calls
            # `bar()` and `A.kt:1` ...", belongs to that citation, not to the next one.
            follows_prev = ident and ident_key(ident) in prev_window.get(field, "")
            if offset >= 0:
                prev_window[field] = window
            if ident and not follows_prev:
                if ident_key(ident) not in window:
                    token_warned = True
                    results.append(("warn", fid, label,
                                    "`%s` is not within %d lines of %s (%s)" % (ident, NEAR, path, field)))
            if offset >= 0:
                cited.setdefault(field, []).append((offset, label, "\n".join(lines[a - 1:end]), token_warned))
        for field in PROSE_FIELDS:
            if f.get(field):
                results += sentence_checks(f, f[field], field, cited.get(field, []), modules, names)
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
