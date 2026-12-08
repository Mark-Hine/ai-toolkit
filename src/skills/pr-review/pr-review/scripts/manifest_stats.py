#!/usr/bin/env python3
"""Print the figures a promotion manifest asserts, so every count in it comes from one command.

Stdlib-only. Implements the counting half of protocol.md §6 for template.md's manifest checks.
For the range MERGE_BASE..SOURCE_HEAD it prints:

  - the commit count, with and without merges;
  - `git diff --shortstat`, with and without `-w`;
  - every merge, split into release merges on the source branch (its first-parent line), feature
    merges and back-merges of an integration branch into a feature branch, with a total that
    matches `git log --merges`;
  - the ticket keys in commit subjects and bodies, in the `KEY-1`, `KEY_1` and `KEY 1` forms,
    and the keys that appear only in bodies;
  - the non-merge commits that carry no key, by SHA and author;
  - the files changed by status, with renames grouped by similarity so that R100 (moved
    unchanged) stays apart from R0xx (moved and edited).

Each text line starts with a fixed label, such as `unticketed non-merge commits: 10`, so a claim in
findings.json can quote it as its `expected` value (references/output.md, `claims`).

Exit 0 on success and 2 when git cannot read the range or MERGE_BASE is not an ancestor of SOURCE_HEAD.
"""

import argparse
import collections
import json
import re
import subprocess
import sys

SHORT = 9
# Branch names that an ordinary "Merge branch 'X' into Y" merge back into a feature branch.
INTEGRATION_BRANCHES = ("develop", "dev", "main", "master", "trunk", "sit", "uat", "staging", "qa")
# "Merge branch 'develop' into feat/x", "Merge remote-tracking branch 'origin/develop' into feat/x" and
# "Merge branch 'develop' of https://host/repo into feat/x". Only a remote-tracking name loses its
# remote prefix, so a feature branch called 'feature/develop' keeps its full name. A `release/` branch
# counts as an integration branch, and GitLab quotes the target, as in "into 'main'".
BACK_MERGE_RE = re.compile(r"^Merge (?P<remote>remote-tracking )?branch '(?P<src>[^']+)'(?: of \S+)? into '?(?P<dst>[^'\s]+)'?")
GENERIC_KEY_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9]{1,9})[-_](\d{2,})(?![A-Za-z0-9])")
FIELD, RECORD = "\x1f", "\x1e"


class GitError(Exception):
    pass


def git(repo, *args):
    out = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if out.returncode != 0:
        raise GitError(out.stderr.strip() or "git %s failed" % args[0])
    return out.stdout


def key_regex(key):
    """Match KEY-123, KEY_123 and KEY 123, in any case, as one ticket."""
    return re.compile(r"(?<![A-Za-z0-9])%s[-_ ](\d+)(?![A-Za-z0-9])" % re.escape(key), re.IGNORECASE)


def infer_key(texts):
    counts = collections.Counter(m.group(1) for t in texts for m in GENERIC_KEY_RE.finditer(t))
    return counts.most_common(1)[0] if counts else (None, 0)


def commits(repo, rng):
    fmt = FIELD.join(["%H", "%P", "%an", "%s", "%b"]) + RECORD
    out = git(repo, "log", "--format=" + fmt, rng)
    rows = []
    for raw in out.split(RECORD):
        raw = raw.lstrip("\n")
        if not raw:
            continue
        sha, parents, author, subject, body = (raw.split(FIELD) + [""] * 5)[:5]
        rows.append({"sha": sha, "parents": parents.split(), "author": author,
                     "subject": subject, "body": body.strip()})
    return rows


def classify_merge(subject, integration):
    m = BACK_MERGE_RE.match(subject)
    if not m:
        return "feature"
    src = m.group("src").split("/", 1)[1] if m.group("remote") and "/" in m.group("src") else m.group("src")
    names = {b.lower() for b in integration}
    is_integration = lambda b: b.lower() in names or b.lower().startswith("release/")
    if is_integration(src) and not is_integration(m.group("dst")):
        return "back"
    return "feature"


def name_status(repo, base, head):
    args = ["diff", "-M", "--name-status", "-z", base, head]
    out = git(repo, *args).split("\0")
    rows, i = [], 0
    while i < len(out) and out[i]:
        status = out[i]
        if status[0] in "RC":
            rows.append({"status": status, "old": out[i + 1], "path": out[i + 2]})
            i += 3
        else:
            rows.append({"status": status, "old": None, "path": out[i + 1]})
            i += 2
    return rows


def destination_dir(path):
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else (parts[0] if len(parts) > 1 else ".")


def stats(repo, base, head, ticket_key=None, integration=INTEGRATION_BRANCHES):
    for ref in (base, head):
        # A ref that starts with a dash would reach git as an option, such as --output=FILE.
        if not ref or ref.startswith("-"):
            raise GitError("not a commit: %r" % ref)
    # Every figure assumes the range and the diff compare the same 2 trees, which holds only when
    # base is an ancestor of head. Exit 1 means it is not. A bad ref fails in `git log` below.
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, head], cwd=repo, capture_output=True).returncode == 1:
        raise GitError("%s is not an ancestor of %s. Pass the merge-base of the 2 branches" % (base, head))
    rng = "%s..%s" % (base, head)
    rows = commits(repo, rng)
    merges = [r for r in rows if len(r["parents"]) > 1]
    plain = [r for r in rows if len(r["parents"]) <= 1]
    log_merges = len(git(repo, "log", "--merges", "--format=%H", rng).split())
    first_parent = set(git(repo, "rev-list", "--first-parent", "--merges", rng).split())

    groups = {"release": [], "feature": [], "back": []}
    for r in merges:
        kind = "release" if r["sha"] in first_parent else classify_merge(r["subject"], integration)
        groups[kind].append(r)

    inferred = False
    if not ticket_key:
        ticket_key, _ = infer_key([r["subject"] + "\n" + r["body"] for r in rows])
        inferred = ticket_key is not None
    keys = collections.OrderedDict()
    unticketed = []
    if ticket_key:
        rx = key_regex(ticket_key)
        norm = lambda m: "%s-%s" % (ticket_key.upper(), m.group(1))
        for r in rows:
            in_subject = {norm(m) for m in rx.finditer(r["subject"])}
            in_body = {norm(m) for m in rx.finditer(r["body"])}
            for k in in_subject | in_body:
                entry = keys.setdefault(k, {"subject": 0, "body": 0})
                entry["subject"] += k in in_subject
                entry["body"] += k in in_body
            if len(r["parents"]) <= 1 and not (in_subject or in_body):
                unticketed.append(r)
    else:
        unticketed = list(plain)
    keys = collections.OrderedDict(sorted(keys.items(), key=lambda kv: (len(kv[0]), kv[0])))
    body_only = [k for k, v in keys.items() if not v["subject"]]

    files = name_status(repo, base, head)
    by_status = collections.Counter(f["status"][0] for f in files)
    renames = [f for f in files if f["status"].startswith("R")]
    exact = [f for f in renames if f["status"] == "R100"]
    edited = [f for f in renames if f["status"] != "R100"]
    by_dir = collections.OrderedDict()
    for f in sorted(renames, key=lambda f: f["path"]):
        by_dir.setdefault(destination_dir(f["path"]), collections.Counter())[f["status"]] += 1

    return {
        "range": rng,
        "commits": len(rows),
        "non_merge_commits": len(plain),
        "shortstat": git(repo, "diff", "--shortstat", base, head).strip(),
        "shortstat_ignore_space": git(repo, "diff", "-w", "--shortstat", base, head).strip(),
        "merges": {
            "total": len(merges), "git_log_merges": log_merges,
            "release": [summary(r) for r in groups["release"]],
            "feature": [summary(r) for r in groups["feature"]],
            "back": [summary(r) for r in groups["back"]],
        },
        "ticket_key": ticket_key.upper() if ticket_key else None,
        "ticket_key_inferred": inferred,
        "ticket_keys": [dict(key=k, **v) for k, v in keys.items()],
        "body_only_keys": body_only,
        "unticketed": [summary(r) for r in unticketed],
        "files": {"total": len(files), "added": by_status["A"], "modified": by_status["M"],
                  "deleted": by_status["D"], "renamed": by_status["R"], "copied": by_status["C"],
                  "type_changed": by_status["T"]},
        "renames": {
            "r100": [{"old": f["old"], "new": f["path"]} for f in exact],
            "edited": [{"similarity": f["status"], "old": f["old"], "new": f["path"]} for f in edited],
            "by_destination": {d: dict(sorted(c.items(), reverse=True)) for d, c in by_dir.items()},
        },
    }


def summary(r):
    return {"sha": r["sha"][:SHORT], "author": r["author"], "subject": r["subject"]}


def render(s):
    m = s["merges"]
    out = ["range: %s" % s["range"],
           "commits: %d" % s["commits"],
           "non-merge commits: %d" % s["non_merge_commits"],
           "shortstat: %s" % s["shortstat"],
           "shortstat -w: %s" % s["shortstat_ignore_space"],
           "merges: %d (git log --merges: %d)" % (m["total"], m["git_log_merges"])]
    for label, kind in (("release merges (first-parent)", "release"), ("feature merges", "feature"),
                        ("back-merges", "back")):
        out.append("  %s: %d" % (label, len(m[kind])))
        out += ["    %s %s" % (r["sha"], r["subject"]) for r in m[kind]]
    if s["ticket_key"]:
        out.append("ticket key: %s%s" % (s["ticket_key"], " (inferred)" if s["ticket_key_inferred"] else ""))
    else:
        out.append("ticket key: none found, pass --ticket-key")
    out.append("ticket keys: %d" % len(s["ticket_keys"]))
    for k in s["ticket_keys"]:
        where = "body only" if not k["subject"] else "subject" + (" and body" if k["body"] else "")
        out.append("  %s %s" % (k["key"], where))
    out.append("keys only in bodies: %d%s" % (len(s["body_only_keys"]),
                                              ": " + ", ".join(s["body_only_keys"]) if s["body_only_keys"] else ""))
    out.append("unticketed non-merge commits: %d" % len(s["unticketed"]))
    out += ["  %s %s | %s" % (r["sha"], r["author"], r["subject"]) for r in s["unticketed"]]
    f = s["files"]
    out.append("files: %d" % f["total"])
    out += ["  %s: %d" % (k.replace("_", " "), f[k]) for k in
            ("added", "modified", "deleted", "renamed", "copied", "type_changed")]
    r = s["renames"]
    out.append("renames R100 (unchanged): %d" % len(r["r100"]))
    out += ["  %s -> %s" % (x["old"], x["new"]) for x in r["r100"]]
    out.append("renames R0xx (edited): %d" % len(r["edited"]))
    out += ["  %s %s -> %s" % (x["similarity"], x["old"], x["new"]) for x in r["edited"]]
    out.append("renames by destination:")
    for d, counts in r["by_destination"].items():
        out.append("  %s: %s" % (d, ", ".join("%s %d" % kv for kv in counts.items())))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Print the figures a promotion manifest asserts.")
    ap.add_argument("merge_base", help="the merge-base of the source and target branches")
    ap.add_argument("source_head", help="the source branch head the review is pinned to")
    ap.add_argument("--ticket-key", help="the project's ticket key, such as ABC (inferred when omitted)")
    ap.add_argument("--integration-branch", action="append", default=None, metavar="NAME",
                    help="a long-lived branch whose merges into a feature branch are back-merges "
                         "(repeatable, default: %s)" % ", ".join(INTEGRATION_BRANCHES))
    ap.add_argument("--repo", default=".", help="repository to read (default: the current directory)")
    ap.add_argument("--json", action="store_true", help="print the figures as JSON")
    args = ap.parse_args(argv)
    try:
        s = stats(args.repo, args.merge_base, args.source_head, args.ticket_key,
                  tuple(args.integration_branch or INTEGRATION_BRANCHES))
    except GitError as err:
        print(err, file=sys.stderr)
        return 2
    print(json.dumps(s, indent=2) if args.json else render(s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
