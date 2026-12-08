#!/usr/bin/env python3
"""Re-run the claims in a findings.json and check its evidence excerpts against their saved output.

Stdlib-only. Implements the claims half of protocol.md §6. A claim is a top-level `claims` entry
(references/output.md):

  {"text": "10 of the 31 non-merge commits carry no key",
   "command": "python3 scripts/manifest_stats.py a9dccc8a2 cb562f0ea --ticket-key C30",
   "expected": ["non-merge commits: 31", "unticketed non-merge commits: 10"]}

`text` is quoted verbatim from the review's prose. `command` runs in --repo, or `source` names a
saved output file relative to findings.json. `expected` is one string or a list, and every string
must appear in the output. A string that starts or ends with a digit must not run into another
digit, so `10` does not match `110`.

Errors (exit 1):
  claim     a claim is malformed, its command is refused, or its output lacks an expected string
  excerpt   an evidence excerpt has no `excerpt_source` (a warning with --allow-unsourced-excerpts),
            the file is missing, outside the folder, findings.json itself or the review document, or
            a non-blank excerpt line, trimmed, is not a whole line of that file. Colour codes and a
            CI log's timestamp prefix are ignored. In an XML report it may also equal a line of an
            attribute value or of the text between tags, with entities decoded

Warnings (printed, exit 0 unless there are errors):
  uncovered a number or commit SHA in a finding, the manifest, the scope note, a carried-over
            row or the credit list sits in no claim text whose expected output holds it
  stale     a claim's text is not in the review's prose
  lines     a claim counts lines with `grep -c` or `wc -l`. A line count is a record count only when
            no record sits in a loop or spans lines, so check the loops or count the records

A command is a pipeline of read-only programs, each from PATH and outside the checkout, with only
the options listed in SPECS and GIT_SHORT and no redirection, `;`, `&&` or substitution. A jq
filter may not load modules. File arguments, git paths included, must resolve inside the checkout,
symlinks included, and a stage that fails fails the claim. It runs
without a shell, with a scrubbed environment and a time limit, because findings.json is written
after reading untrusted PR content and the poster may run with a host token.

Exit 0 when there are no errors, 1 when there are, and 2 on a usage error.
"""

import argparse
import html
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FINDING_FIELDS = ("title", "finding", "pr_comment", "root_cause", "merge_base_behaviour", "verify_fixed_when")
TIMEOUT = 120
KEEP_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "SYSTEMROOT", "TZ")
GAP_LINES = {"…", "...", "[…]", "[...]"}

# Read-only programs and the options each may take. An option is allowed only when it is listed here
# exactly, so an abbreviated long option (`--outpu`), a combined short flag that hides a refused one
# (`-uo`) or an unknown program is refused. Positionals that name files must resolve inside the
# checkout, symlinks included.
GIT_SUBCOMMANDS = {"log", "show", "diff", "rev-list", "rev-parse", "ls-tree", "ls-files", "grep", "merge-base",
                   "cat-file", "shortlog", "blame", "name-rev", "describe", "for-each-ref", "diff-tree"}
GIT_LONG = {"--oneline", "--stat", "--shortstat", "--numstat", "--name-only", "--name-status", "--merges",
            "--no-merges", "--first-parent", "--count", "--reverse", "--ignore-all-space", "--ignore-space-change",
            "--find-renames", "--no-renames", "--patch", "--no-patch", "--cc", "--abbrev-commit", "--no-commit-id",
            "--root", "--full-tree", "--cached", "--summary", "--all", "--topo-order", "--left-right",
            "--is-ancestor", "--verify", "--short", "--tags", "--heads", "--porcelain", "--line-porcelain",
            "--no-color", "--ignore-case", "--fixed-strings", "--extended-regexp", "--line-number",
            "--files-with-matches", "--word-regexp", "--invert-match", "--follow", "--numbered", "--ancestry-path",
            "--email", "--show-number", "--date-order", "--no-abbrev", "--full-history", "--simplify-merges"}
GIT_LONG_VALUED = {"--format", "--pretty", "--max-count", "--author", "--committer", "--grep", "--since", "--until",
                   "--after", "--before", "--diff-filter", "--abbrev", "--short", "--find-renames", "--date", "--sort",
                   "--skip", "--min-parents", "--max-parents", "--stat", "--ancestry-path"}
# Short options per subcommand, because one letter means different things: `-n` is a count for log and
# a flag for blame and shortlog. A letter that takes a value where git treats it as a flag would let
# the next argument, such as `--output=<file>`, skip the check.
GIT_SHORT = {
    "log": dict(flags="pswz", valued="nSGL"), "rev-list": dict(flags="", valued="n"),
    "show": dict(flags="pswz", valued="nSG"), "diff": dict(flags="pswzbRr", valued="SG"),
    "diff-tree": dict(flags="pswzbRrt", valued="SG"), "blame": dict(flags="bltsefnwc", valued="L"),
    "shortlog": dict(flags="nsec", valued=""), "grep": dict(flags="cilnvwEFhIo", valued="e"),
    "ls-tree": dict(flags="rtdlz", valued=""), "ls-files": dict(flags="cdmosz", valued=""),
    "cat-file": dict(flags="tsep", valued=""),
}
GIT_NUMERIC_RE = re.compile(r"^-(?:\d+|U\d+|M\d{0,3}%?)$")
SPECS = {
    # flags: short options without a value. valued: short options that take one. long: long options
    # without a value. long_valued: long options that take one as `--name=value`. lead: how many
    # positionals come before the files (a pattern or a filter). files: False when no positional is a file.
    "grep": dict(flags="cinvwxEFohHlrsq", valued="emABC", long={"--count"}, long_valued={"--include", "--exclude"},
                 lead=1),
    "wc": dict(flags="lcwm"),
    "sort": dict(flags="nrubfV", valued="kt", long={"--numeric-sort", "--reverse", "--unique"}),
    "uniq": dict(flags="cdui", files=False, max_positionals=0),
    "head": dict(valued="nc", numeric=True),
    "tail": dict(valued="nc", numeric=True),
    "cut": dict(flags="s", valued="dfcb"),
    "tr": dict(flags="dsc", files=False, max_positionals=2),
    "cat": dict(flags="n"),
    "jq": dict(flags="rcSsnje", long={"--raw-output", "--compact-output", "--slurp", "--sort-keys"}, lead=1),
    "manifest_stats.py": dict(long={"--json"}, long_valued={"--ticket-key", "--integration-branch"},
                              long_separate=True, files=False, max_positionals=2),
}
SPECS["egrep"] = SPECS["fgrep"] = SPECS["grep"]
PYTHONS = {"python3", "python"}
SIGPIPE_CODES = {-13, 141}

SPAN_RE = re.compile(r"`[^`\n]*`")
NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?!\d)|\d+")
SHA_RE = re.compile(r"(?<![\w/.-])[0-9a-f]{7,40}(?![\w])")
MASK_RES = (re.compile(r"\d{4}-\d{2}-\d{2}"),                                     # dates
            re.compile(r"\b[A-Za-z][A-Za-z0-9]*[-_]\d+"),                          # keys, emulator-5554
            re.compile(r"\d+(?:\.\d+)*:\d+"),                                      # ratios, times
            re.compile(r"\d+(?:\.\d+)+"))                                          # versions, decimals
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
LABEL_WORDS = {"pr", "prs", "thread", "threads", "issue", "api", "sdk", "sc", "android", "ios", "version", "v",
               "java", "jdk", "kotlin", "swift", "xcode", "iphone", "pixel", "phase", "step", "section",
               "level", "gradle", "agp", "python", "node"}


# ---------------------------------------------------------------------------------------------
# Running a claim.
# ---------------------------------------------------------------------------------------------

def split_pipeline(command):
    """Split on unquoted `|`. Refuse unquoted shell syntax, because a claim runs without a shell."""
    segments, buf, quote, escaped = [], [], None, False
    for ch in command:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\" and quote != "'":
            buf.append(ch)
            escaped = True
        elif quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "'\"":
            buf.append(ch)
            quote = ch
        elif ch == "|":
            segments.append("".join(buf))
            buf = []
        elif ch in ";&<>()`\n":
            raise ValueError("only a plain pipeline is allowed, found %r" % ch)
        else:
            buf.append(ch)
    if quote:
        raise ValueError("unbalanced quote")
    segments.append("".join(buf))
    stages = [shlex.split(seg) for seg in segments]
    if any(not st for st in stages):
        raise ValueError("empty pipeline stage")
    return stages


def parse_pipeline(command, repo=None):
    """Return argv lists, one per stage, ready to run. Raises ValueError when refused.

    With `repo`, every file argument must resolve inside it and every program must come from PATH
    outside it.
    """
    return [check_stage(argv, repo) for argv in split_pipeline(command)]


def inside(root, value):
    path = os.path.realpath(os.path.join(root, value))
    return os.path.commonpath([root, path]) == root


def check_options(name, args, spec, root):
    """Check one program's arguments against its spec. Returns nothing, raises ValueError."""
    flags, valued = spec.get("flags", ""), spec.get("valued", "")
    long, long_valued = spec.get("long", set()), spec.get("long_valued", set())
    positionals, i, pattern_given = [], 0, False
    while i < len(args):
        a = args[i]
        if a.startswith("--") and len(a) > 2:
            key, eq, _ = a.partition("=")
            if key in long and not eq:
                pass
            elif key in long_valued and eq:
                pass
            elif key in long_valued and spec.get("long_separate") and i + 1 < len(args):
                i += 1
            else:
                raise ValueError("%s option %s is not allowed" % (name, a))
        elif a.startswith("-") and a != "-":
            if spec.get("numeric") and re.match(r"^-\d+$", a):
                i += 1
                continue
            for j, ch in enumerate(a[1:], 1):
                if ch in flags:
                    continue
                if ch in valued:
                    if j == len(a) - 1:
                        i += 1
                        take_value(i, args, name, ch)
                    pattern_given = pattern_given or ch == "e"
                    break
                raise ValueError("%s option -%s is not allowed" % (name, ch))
        else:
            positionals.append(a)
        i += 1
    if "max_positionals" in spec and len(positionals) > spec["max_positionals"]:
        raise ValueError("%s takes at most %d arguments here" % (name, spec["max_positionals"]))
    if spec.get("files", True) and root:
        lead = 0 if pattern_given else spec.get("lead", 0)
        for value in positionals[lead:]:
            if value != "-" and not inside(root, value):
                raise ValueError("%s is outside the checkout" % value)


def check_git(args, root=None):
    if not args or args[0] not in GIT_SUBCOMMANDS:
        raise ValueError("git %s is not an allowed subcommand" % (args[0] if args else ""))
    sub = args[0]
    short = GIT_SHORT.get(sub, dict(flags="", valued=""))
    i, seen_separator, positionals, pattern_given = 1, False, [], False
    while i < len(args):
        a = args[i]
        if seen_separator or not a.startswith("-") or a == "-":
            positionals.append(a)
        elif a == "--":
            seen_separator = True
        elif a.startswith("--"):
            key, eq, _ = a.partition("=")
            if not ((key in GIT_LONG and not eq) or (key in GIT_LONG_VALUED and eq)):
                raise ValueError("git option %s is not allowed" % a)
        elif GIT_NUMERIC_RE.match(a):
            pass
        else:
            for j, ch in enumerate(a[1:], 1):
                if ch in short["flags"]:
                    continue
                if ch in short["valued"]:
                    if j == len(a) - 1:
                        i += 1
                        take_value(i, args, "git " + sub, ch)
                    pattern_given = pattern_given or (sub == "grep" and ch == "e")
                    break
                raise ValueError("git %s option -%s is not allowed" % (sub, ch))
        i += 1
    # `git diff` reads files outside the repository as if --no-index were given, so every positional
    # that names a path must stay inside the checkout. A git grep pattern comes first and is not a path.
    lead = 1 if sub == "grep" and not pattern_given else 0
    if root:
        for value in positionals[lead:]:
            if not inside(root, value):
                raise ValueError("%s is outside the checkout" % value)


def take_value(i, args, name, ch):
    """Check the separate value of a short option. A value that looks like a long option is refused,
    because a spec that wrongly lists a flag as taking a value would let it through unchecked."""
    if i >= len(args):
        raise ValueError("%s option -%s needs a value" % (name, ch))
    if args[i].startswith("--"):
        raise ValueError("%s option -%s takes a value, not %s" % (name, ch, args[i]))


JQ_MODULE_RE = re.compile(r"\b(?:import|include|modulemeta|get_search_list|input_filename)\b|\$__loc__")


def check_jq_filter(args):
    """Refuse jq module loading. `import "x" as $d {search: "/dir"}` reads a JSON file from any folder."""
    for a in args:
        if not a.startswith("-") and JQ_MODULE_RE.search(a):
            raise ValueError("jq filter may not load modules: %s" % a[:60])


def resolve_program(prog, root):
    path = shutil.which(prog, path=os.environ.get("PATH", os.defpath))
    if not path:
        raise ValueError("%s is not installed" % prog)
    if root and inside(root, path):
        raise ValueError("%s resolves inside the checkout" % prog)
    return path


def check_stage(argv, root=None):
    root = os.path.realpath(root) if root else None
    prog, args = argv[0], argv[1:]
    if "/" in prog or "\\" in prog:
        if os.path.basename(prog) not in SPECS or not prog.endswith("manifest_stats.py"):
            raise ValueError("name a program, not a path: %s" % prog)
        prog = os.path.basename(prog)
    if prog in PYTHONS:
        # Only this skill's own script, always this copy, whatever path the claim names.
        if not args or os.path.basename(args[0]) != "manifest_stats.py":
            raise ValueError("python runs only manifest_stats.py")
        prog, args = "manifest_stats.py", args[1:]
    if prog == "manifest_stats.py":
        check_options(prog, args, SPECS[prog], root)
        return [sys.executable, os.path.join(HERE, prog)] + args
    if prog == "git":
        check_git(args, root)
    elif prog == "jq":
        check_options(prog, args, SPECS[prog], root)
        check_jq_filter(args)
    elif prog in SPECS:
        check_options(prog, args, SPECS[prog], root)
    else:
        raise ValueError("%s is not an allowed program" % prog)
    return [resolve_program(prog, root) if root else prog] + args


def run_pipeline(stages, cwd):
    """Run the stages piped together. Raises ValueError when a stage fails, so a broken upstream
    command cannot pass as empty output."""
    env = {k: os.environ[k] for k in KEEP_ENV if k in os.environ}
    env["GIT_PAGER"] = "cat"
    procs, prev = [], None
    try:
        for i, argv in enumerate(stages):
            last = i == len(stages) - 1
            p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=prev.stdout if prev else subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE if last else subprocess.DEVNULL)
            if prev:
                prev.stdout.close()
            procs.append(p)
            prev = p
        out, err = procs[-1].communicate(timeout=TIMEOUT)
        for p in procs[:-1]:
            p.wait(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        for p in procs:
            p.kill()
        raise ValueError("timed out after %d s" % TIMEOUT)
    except OSError as e:
        raise ValueError(str(e))
    for n, (argv, p) in enumerate(zip(stages, procs), 1):
        last = n == len(procs)
        name = os.path.basename(argv[0])
        grep_miss = p.returncode == 1 and (name in ("grep", "egrep", "fgrep") or (name == "git" and argv[1:2] == ["grep"]))
        if p.returncode and not grep_miss and not (not last and p.returncode in SIGPIPE_CODES):
            detail = err.decode(errors="replace").strip().splitlines()[-1:] if last else []
            name = "manifest_stats.py" if argv[0] == sys.executable else os.path.basename(argv[0])
            raise ValueError("stage %d (%s) exited %d%s" % (n, name, p.returncode, ": " + detail[0] if detail else ""))
    return out.decode(errors="replace"), err.decode(errors="replace"), procs[-1].returncode


def contains(output, expected):
    """True when `expected` is in `output`, without a digit running into either end."""
    pattern = re.escape(expected)
    if expected[:1].isdigit():
        pattern = r"(?<!\d)" + pattern
    if expected[-1:].isdigit():
        pattern += r"(?!\d)"
    flat = lambda s: re.sub(r"\s+", " ", s)
    return re.search(pattern, output) is not None or re.search(flat(pattern), flat(output)) is not None


def counts_lines(command):
    try:
        stages = parse_pipeline(command)
    except ValueError:
        return False
    for argv in stages:
        prog = os.path.basename(argv[0])
        flags = [a for a in argv[1:] if a.startswith("-") and not a.startswith("--")]
        if prog in ("grep", "egrep", "fgrep") and (any("c" in f for f in flags) or "--count" in argv):
            return True
        if prog == "wc" and any("l" in f for f in flags):
            return True
    return False


def expected_list(claim):
    exp = claim.get("expected")
    return [exp] if isinstance(exp, str) else exp


def claim_shape(claim):
    if not isinstance(claim, dict):
        return "must be an object"
    for field in ("text", "command", "source"):
        if claim.get(field) is not None and not isinstance(claim[field], str):
            return "%s must be a string" % field
    if not (claim.get("text") or "").strip():
        return "text is required"
    exp = expected_list(claim)
    if not isinstance(exp, list) or not exp or not all(isinstance(e, str) and e.strip() for e in exp):
        return "expected must be a non-empty string or list of strings"
    if bool(claim.get("command")) == bool(claim.get("source")):
        return "give exactly one of command or source"
    if claim.get("source") and not safe_relative(claim["source"]):
        return "source %r must be relative to findings.json, without '..'" % claim["source"]
    return None


def safe_relative(path):
    parts = str(path).replace("\\", "/").split("/")
    return not (os.path.isabs(path) or re.match(r"^[A-Za-z]:", path) or ".." in parts)


def read_saved(base_dir, rel, findings_path=None):
    """Read a saved output file beside findings.json. Returns (text, None) or (None, problem).

    The file must resolve inside the folder that holds findings.json, symlinks included, and must not
    be findings.json itself, which would quote the review back to itself.
    """
    if not isinstance(rel, str) or not safe_relative(rel):
        return None, "%r must be relative to findings.json, without '..'" % (rel,)
    root = os.path.realpath(base_dir)
    path = os.path.realpath(os.path.join(root, rel))
    if os.path.commonpath([root, path]) != root:
        return None, "%s resolves outside the folder that holds findings.json" % rel
    if findings_path and path == os.path.realpath(findings_path):
        return None, "%s is findings.json itself, not saved output" % rel
    if REVIEW_OUTPUT_RE.match(os.path.basename(path)):
        return None, "%s is the review document, not saved output" % rel
    try:
        with open(path, errors="replace") as fh:
            return fh.read(), None
    except OSError as e:
        return None, "cannot read %s: %s" % (rel, e.strerror)


def check_claim(claim, repo, base_dir, findings_path=None):
    """Return None when the claim holds, else a message."""
    shape = claim_shape(claim)
    if shape:
        return shape
    if claim.get("source"):
        out, problem = read_saved(base_dir, claim["source"], findings_path)
        if problem:
            return "source " + problem
        err, code = "", 0
    else:
        try:
            out, err, code = run_pipeline(parse_pipeline(claim["command"], repo), repo)
        except ValueError as e:
            return "command refused or failed: %s" % e
    missing = [e for e in expected_list(claim) if not contains(out, e)]
    if not missing:
        return None
    tail = (out.strip() or err.strip()).splitlines()[-3:]
    return "expected %s not in the output (exit %d%s)" % (
        ", ".join(repr(m) for m in missing), code, "; last lines: " + " | ".join(tail) if tail else "; no output")


# ---------------------------------------------------------------------------------------------
# Excerpts.
# ---------------------------------------------------------------------------------------------

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# The timestamp a CI log prefixes to every line, as in Azure Pipelines `2026-12-08T01:02:03.1234567Z `.
LOG_STAMP_RE = re.compile(r"^\ufeff?\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z? ")


def excerpt_units(raw):
    """The strings an excerpt line may equal: each trimmed line, and in an XML report each line of an
    attribute value or of the text between tags, with entities decoded. A JUnit report escapes `<`
    and newlines inside a failure message, and an excerpt quotes the message as the test printed it.
    Colour codes and a CI log's timestamp prefix are dropped, because the excerpt quotes what a
    reader sees."""
    raw = ANSI_RE.sub("", raw)
    units = set()

    def add(block):
        for line in block.splitlines():
            units.add(line.strip())
            units.add(LOG_STAMP_RE.sub("", line).strip())

    add(raw)
    add(html.unescape(raw))
    for value in re.findall(r'="([^"]*)"', raw):
        add(html.unescape(value))
    for run in re.split(r"<[^>]*>", raw):
        add(html.unescape(run))
    units.discard("")
    return units


# Files the review itself writes. Quoting one as evidence quotes the review back to itself.
REVIEW_OUTPUT_RE = re.compile(r"^(?:pr-review-.*|review)\.md$", re.IGNORECASE)


def excerpt_problems(doc, base_dir, findings_path=None, allow_unsourced=False):
    """Return (level, where, message) for each excerpt that is not verbatim from its saved output."""
    problems = []
    for f in doc.get("findings", []):
        for n, item in enumerate(f.get("evidence") or [], 1):
            if not isinstance(item, dict) or not str(item.get("excerpt") or "").strip():
                continue
            where = "%s evidence %d" % (f.get("id", "?"), n)
            src = item.get("excerpt_source")
            if not src:
                problems.append(("warn" if allow_unsourced else "error", where,
                                 "excerpt has no excerpt_source, the saved output it was copied from"))
                continue
            raw, problem = read_saved(base_dir, src, findings_path)
            if problem:
                problems.append(("error", where, "excerpt_source " + problem))
                continue
            units = excerpt_units(raw)
            for k, line in enumerate(str(item["excerpt"]).splitlines(), 1):
                text = line.strip()
                if text and text not in GAP_LINES and text not in units:
                    problems.append(("error", where, "excerpt line %d is not a whole line, attribute or text run "
                                     "of %s: %s" % (k, src, text[:100])))
    return problems


# ---------------------------------------------------------------------------------------------
# Coverage of numbers and SHAs in the prose.
# ---------------------------------------------------------------------------------------------

def prose(doc):
    """Yield (label, text) for every prose field whose figures must come from a claim."""
    for f in doc.get("findings", []):
        for field in FINDING_FIELDS:
            if f.get(field):
                yield "%s %s" % (f.get("id", "?"), field), str(f[field])
    for c in (doc.get("manifest") or {}).get("checks", []):
        if c.get("note"):
            yield "manifest %s" % c.get("name", "?"), str(c["note"])
    if (doc.get("scope") or {}).get("churn_note"):
        yield "scope churn_note", str(doc["scope"]["churn_note"])
    for c in doc.get("carried_over") or []:
        if isinstance(c, dict) and c.get("evidence"):
            yield "%s carried_over" % c.get("id", "?"), str(c["evidence"])
    for n, g in enumerate(doc.get("genuinely_good") or [], 1):
        yield "genuinely_good %d" % n, str(g)


def mask(text, regexes):
    for rx in regexes:
        text = rx.sub(lambda m: "\0" * len(m.group(0)), text)
    return text


def facts(text, pinned=()):
    """Yield (start, end, kind, value): counts and commit SHAs a reader would take as measured."""
    masked = mask(text, (SPAN_RE,) + MASK_RES)
    for m in NUMBER_RE.finditer(masked):
        s, e = m.span()
        before, after = masked[max(0, s - 1):s], masked[e:e + 1]
        if before and (before.isalnum() or before in "_.#§\0") or after and (after.isalnum() or after in "_\0"):
            continue
        if re.match(r"-[A-Za-z]", masked[e:e + 2]):
            continue  # a compound adjective such as 90-day
        # A label or month counts only right beside the number, so "On Android, 31 commits" still warns.
        prev = re.search(r"([A-Za-z]+) ?$", masked[max(0, s - 12):s])
        nxt = re.match(r" ?([A-Za-z]+)", masked[e:e + 12])
        words = [w.group(1).lower() for w in (prev, nxt) if w]
        if prev and prev.group(1).lower() in LABEL_WORDS or any(w[:3] in MONTHS and len(w) <= 9 and
                                                                 is_month(w) for w in words):
            continue
        yield s, e, "number", m.group(0).replace(",", "")
    for m in SHA_RE.finditer(text):
        sha = m.group(0)
        if not (re.search(r"[a-f]", sha) and re.search(r"\d", sha)):
            continue
        if any(p and (p.startswith(sha) or sha.startswith(p)) for p in pinned):
            continue
        yield m.start(), m.end(), "sha", sha


def is_month(word):
    full = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
            "november", "december")
    return word in full or word in MONTHS or word in ("sept",)


def covers(claim, kind, value):
    if kind == "number":
        return any(contains(e.replace(",", ""), value) for e in expected_list(claim))
    pool = " ".join(expected_list(claim) + [str(claim.get("command") or "")])
    return any(len(t) >= 7 and (t.startswith(value) or value.startswith(t)) for t in re.findall(r"[0-9a-f]{7,40}", pool))


def coverage_warnings(doc):
    claims = [c for c in doc.get("claims") or [] if claim_shape(c) is None]
    scope = doc.get("scope") or {}
    pinned = [scope.get(k) for k in ("merge_base", "source_head", "target_head")]
    warnings, used = [], set()
    for label, text in prose(doc):
        spans = []
        for i, c in enumerate(claims):
            start = text.find(c["text"])
            while start >= 0:
                spans.append((start, start + len(c["text"]), i))
                used.add(i)
                start = text.find(c["text"], start + 1)
        for s, e, kind, value in facts(text, pinned):
            if any(cs <= s and e <= ce and covers(claims[i], kind, value) for cs, ce, i in spans):
                continue
            context = text[max(0, s - 40):e + 40].replace("\n", " ")
            warnings.append((label, "uncovered %s %s: ...%s..." % (kind, value, context)))
    for i, c in enumerate(claims):
        if i not in used:
            warnings.append(("claim %d" % (i + 1), "stale: text is not in the review's prose: %s" % c["text"][:80]))
    return warnings


# ---------------------------------------------------------------------------------------------
# Entry points.
# ---------------------------------------------------------------------------------------------

def check(doc, repo, base_dir, run_commands=True, findings_path=None, allow_unsourced=False):
    """Return a list of (level, where, message).

    With run_commands False, `command` claims are not run. With allow_unsourced, an excerpt that
    names no saved output is a warning, for a review written before `excerpt_source` existed.
    """
    results = []
    claims = doc.get("claims") or []
    if not isinstance(claims, list):
        return [("error", "claims", "claims must be a list")]
    for n, claim in enumerate(claims, 1):
        if not run_commands and isinstance(claim, dict) and claim.get("command") and claim_shape(claim) is None:
            continue
        problem = check_claim(claim, repo, base_dir, findings_path)
        if problem:
            text = claim.get("text", "") if isinstance(claim, dict) else ""
            results.append(("error", "claim %d" % n, "%s [%s]" % (problem, str(text)[:60])))
        elif claim.get("command") and counts_lines(claim["command"]):
            results.append(("warn", "claim %d" % n, "lines: %s counts lines, not records. Check that no record "
                            "sits in a loop such as listOf(...).forEach [%s]" % (claim["command"][:60],
                                                                                  claim["text"][:60])))
    results += excerpt_problems(doc, base_dir, findings_path, allow_unsourced)
    results += [("warn", where, msg) for where, msg in coverage_warnings(doc)]
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description="Re-run a review's claims and check its evidence excerpts.")
    ap.add_argument("findings", help="the review's findings.json")
    ap.add_argument("--repo", default=".", help="checkout the claim commands run in (default: the current directory)")
    ap.add_argument("--json", action="store_true", help="print the results as JSON")
    ap.add_argument("--allow-unsourced-excerpts", action="store_true",
                    help="warn instead of failing on an excerpt with no excerpt_source, for an older review")
    args = ap.parse_args(argv)
    try:
        with open(args.findings) as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as err:
        print("cannot read %s: %s" % (args.findings, err), file=sys.stderr)
        return 2
    if not os.path.isdir(args.repo):
        print("no such checkout: %s" % args.repo, file=sys.stderr)
        return 2
    results = check(doc, args.repo, os.path.dirname(os.path.abspath(args.findings)),
                    findings_path=args.findings, allow_unsourced=args.allow_unsourced_excerpts)
    if args.json:
        print(json.dumps([{"level": lv, "where": w, "message": m} for lv, w, m in results], indent=2))
    else:
        for level, where, msg in results:
            print("%-5s %-24s %s" % (level, where, msg))
        errors = sum(1 for r in results if r[0] == "error")
        print("%d error(s), %d warning(s)" % (errors, len(results) - errors))
    return 1 if any(r[0] == "error" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
