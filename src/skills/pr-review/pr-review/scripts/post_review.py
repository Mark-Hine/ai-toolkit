#!/usr/bin/env python3
"""Post a pr-review findings.json to a pull request on Azure DevOps or GitHub.

Stdlib-only. Reads the canonical findings.json (references/output.md), posts one anchored thread
per Blocker, Question and Major, and keeps one summary that carries the verdict, the scope
statement, a severity legend, an index linking every finding, the nits and the credit list. Nits
live only in the summary, so they never add a thread that a comment-resolution policy would make
the author resolve. Re-runs are idempotent: each thread ends with a readable footer such as
`_pr-review M1 · ..._`, so an existing thread is updated (resolved when the finding is fixed,
reactivated on regression) instead of duplicated. The legacy `[pr-review:M1]` marker is still
recognised. Only a comment that ends with the footer counts, so a person who mentions it is ignored.

Nothing is posted, and no vote is cast, unless the PR's latest commit is the reviewed one in
`scope.source_head`, or when a finding reuses the ID of a different finding already on the PR.

A thread a human resolved as won't fix or by design is never reopened, and a human-resolved
Question thread counts as answered and stops gating the vote. A finding whose rest was re-graded
into another one names it in `regraded_to`. It stops gating, and its thread is closed with a reply
that names the successor, which gates by its own severity and status.

The core (findings -> intended actions) is host-neutral. Each host adapter maps its own thread
statuses onto `active`, `bot_resolved` and `human_resolved`, and the neutral vote onto its own.
--host auto picks the host from findings.json `scope.host`, then the CI environment, then the
`origin` remote URL. --dry-run prints every write unsent, and --emit-threads writes the intended
threads as JSON so another client, such as an MCP server, can post identical content.

Flags trim what is posted: --no-scope, --no-checked and --no-good drop those parts of the summary,
--strip-local-paths replaces absolute local paths in every body with `<local>/name`, and
--no-footers leaves the `_pr-review ..._` footers off. A live run writes the thread it posted for
each finding back into findings.json under `posted`, and a re-run finds its threads by those IDs as
well as by footer, which is what lets --no-footers stay idempotent. A `carried_over` list, the
majors an earlier PR left open, gets its own table in the summary.

On Azure DevOps a thread anchored on a file the PR does not change shows as "no longer exists in
the latest pull request changes", so the poster reads the latest iteration's changes first. A
finding whose file is not among them anchors at its first `symptom_sites` entry that is, and its
body names the root cause it moved from. A finding with no changed site goes into the summary under
"Outside the diff", as GitHub's own refusal does. --emit-threads and a dry run without a token take
the changed files from --changed-files, or from `git diff` in the checkout.

A finding's optional `evidence` items (references/evidence.md) are attached when its thread is
created. Azure DevOps takes each file as a pull-request attachment and the thread embeds it. GitHub
has no attachment API, so the thread names the file or embeds the item's own `url`.
"""

import argparse
import base64
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

# Severity wording shared by thread headers, the summary legend and the index.
SEVERITY = {
    "blocker": ("Blocker", "fix before merge"),
    "question": ("Question", "answer before merge, then resolve this thread"),
    "major": ("Major", "please ticket, does not block the merge"),
    "nit": ("Nit", "optional"),
}
FOOTER = "_pr-review {id} · see the review summary on this PR for every finding_"
REPLY_FOOTER = "_pr-review {id}_"
SUMMARY_FOOTER = "_pr-review summary_"
SUMMARY_ID = "summary"
# The poster ends every body with a footer, or with the legacy marker, on a line of its own. A status reply puts it
# after the sentence. A quoted or mentioned footer is a person's comment.
_MARKER = r"(?:_pr-review (summary|[BQMN]\d+)(?: · [^\n]*)?_|\[pr-review:([^\]\s]+)\])\s*\Z"
FOOTER_LINE_RE = re.compile(r"(?:\A|\n)" + _MARKER)
STATUS_REPLY_RE = re.compile(r"\A(?:Verified fixed at|Retracted\.|Still open at|Regressed at|Partial at|"
                             r"Marked (?:regressed|partial) at|Re-graded as \S+ at) [^\n]* " + _MARKER)

# Finding statuses that still count against the PR. A regressed or partial fix gates like an open one.
GATING = {"open", "regressed", "partial"}
STATUSES = GATING | {"fixed", "retracted"}
# Neutral thread statuses every adapter maps onto.
ACTIVE, BOT_RESOLVED, HUMAN_RESOLVED = "active", "bot_resolved", "human_resolved"
NEUTRAL_VOTES = ("approve", "approve_with_suggestions", "waiting_for_author", "reject")

# Evidence items (references/output.md). Unit tests and transcripts may carry only an excerpt.
EVIDENCE_KINDS = {"unit_test", "render", "device_harness", "device_live", "recording", "transcript"}
FILELESS_KINDS = {"unit_test", "transcript"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
EVIDENCE_EXTS = IMAGE_EXTS | {".mp4", ".mov", ".txt", ".log"}
# Microsoft documents no attachment size limit, so the poster keeps comments light with its own cap.
MAX_EVIDENCE_BYTES = 5 * 1024 * 1024
DRY_RUN_ATTACHMENT = "DRY-RUN-ATTACHMENT/{name}"


# ---------------------------------------------------------------------------------------------
# Core: bodies, markers, validation, vote, reconciliation. Host-neutral.
# ---------------------------------------------------------------------------------------------

def outstanding(f):
    """Whether a finding still counts against the PR itself. One re-graded into another finding does not,
    because its successor counts instead."""
    return f.get("status", "open") in GATING and not f.get("regraded_to")


def marker_of(content):
    """Return the finding ID or 'summary' a comment is tagged with, or None."""
    m = FOOTER_LINE_RE.search(content or "") or STATUS_REPLY_RE.search(content or "")
    return (m.group(1) or m.group(2)) if m else None


def index_threads(threads):
    """Map marker ID -> normalised thread, scanning every comment for a marker."""
    out = {}
    for t in threads:
        for content in t.get("comments", []):
            mid = marker_of(content)
            if mid:
                out.setdefault(mid, t)
                break
    return out


def posted_title(thread, fid):
    """The title in the header finding_body wrote for this finding, or None when the comment has no such header."""
    m = re.match(r"[^\n]*\*\*%s\*\*: ([^\n]+)" % re.escape(fid), (thread.get("comments") or [""])[0] or "")
    return m.group(1).strip() if m else None


def same_title(one, other):
    """Whether two titles name one finding: letter case, spacing, a final stop and local paths do not count."""
    return len({" ".join(strip_local_paths(t).casefold().split()).rstrip(" .:") for t in (one, other)}) == 1


def reused_ids(doc, by_marker):
    """Findings whose ID the PR already uses for a different finding, as one line each."""
    problems = []
    for f in doc.get("findings", []):
        fid, title = f["id"], f.get("title") or ""
        posted = posted_title(by_marker[fid], fid) if fid in by_marker else None
        if posted and title and not same_title(posted, title):
            problems.append(f'{fid}: the PR already has an {fid} comment titled "{posted}", but this {fid} is "{title}". '
                            f"Give a new finding an ID the PR does not use, or keep the posted title if it is the same one")
    return problems


def thread_mentions(thread, text):
    return any(text in (c or "") for c in thread.get("comments", []))


# The poster's own status replies. A resolved thread whose latest poster reply resolved it was
# resolved by the poster. Otherwise a person resolved it, which neither host's status records:
# Azure DevOps sets the same `fixed` status whoever clicks Resolve, and an Actions GITHUB_TOKEN
# cannot always say who it is.
RESOLVING = ("Verified fixed at", "Retracted.", "Re-graded as")
REOPENING = ("Still open at", "Regressed at", "Partial at")
# A --no-footers reply has no marker, so only the poster's exact sentence counts. A person who
# writes "Verified fixed at ..." in their own words has resolved the thread themselves.
_SHA = r"`[0-9a-fA-F]*`"
RESOLVING_EXACT = re.compile(r"^(?:Verified fixed at %s \(criterion met\)\.|Retracted\. This finding was wrong, "
                             r"see the review document for the correction\.|"
                             r"Re-graded as \S+ at %s\. The rest of this finding is tracked there\.)$" % (_SHA, _SHA))
REOPENING_EXACT = re.compile(r"^(?:Still open at %s, re-verified against its criterion\.|"
                             r"(?:Regressed|Partial) at %s\. The fix no longer holds\.)$" % (_SHA, _SHA))


def poster_reply(body, prefixes, exact):
    """A status reply of the poster's: tagged with a footer, or exactly the poster's sentence."""
    body = body or ""
    return bool(marker_of(body) and body.lstrip().startswith(prefixes)) or bool(exact.match(body.strip()))


def resolved_by_poster(bodies):
    for body in reversed(bodies):
        if poster_reply(body, RESOLVING, RESOLVING_EXACT):
            return True
        if poster_reply(body, REOPENING, REOPENING_EXACT):
            return False
    return False


# Absolute paths on a reviewer's machine, which say nothing to the author and expose a user name.
LOCAL_PATH_RE = re.compile(r"(?<![\w.])(?:/(?:Users|home|private|var/folders|tmp|Volumes)/|[A-Za-z]:\\)[^\s`'\")\]|,;]+")


def local_name(path):
    """`<local>/name` for a file, and bare `<local>` for a home folder, whose name is the user's."""
    parts = [p for p in re.split(r"[/\\]", path) if p]
    home = parts[:1] in (["Users"], ["home"]) or [p.lower() for p in parts[1:2]] == ["users"]
    if home and len(parts) <= (3 if parts[0].endswith(":") else 2):
        return "<local>"
    return "<local>/" + parts[-1]


# A home folder whose name has spaces, as in `/Users/Jo Smith/x.kt`. It must be followed by a separator,
# so a path at the end of a sentence does not swallow the words after it.
SPACED_HOME_RE = re.compile(r"(?<![\w.])(?:/(?:Users|home)/|[A-Za-z]:\\Users\\)[^\s/\\`'\")\]|,;]+"
                            r"(?: [^\s/\\`'\")\]|,;]+)+(?=[/\\])[^\s`'\")\]|,;]*")


def strip_local_paths(text):
    text = SPACED_HOME_RE.sub(lambda m: local_name(m.group(0)), text or "")
    return LOCAL_PATH_RE.sub(lambda m: local_name(m.group(0)), text)


def plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def is_image(path):
    return os.path.splitext(path or "")[1].lower() in IMAGE_EXTS


def evidence_block(item, url=None):
    """One evidence item as thread Markdown: the caption and method, then the image, link or excerpt."""
    caption = str(item.get("caption", "")).strip().rstrip(".")
    line = f"**Evidence:** {caption}. Method: {str(item.get('method', '')).strip().rstrip('.')}"
    if item.get("sha"):
        line += f", at `{str(item['sha'])[:12]}`"
    if item.get("device"):
        line += f" on {item['device']}"
    parts = [line + "."]
    path = item.get("path")
    url = item.get("url") or url
    name = os.path.basename(path or url or "")
    if url and is_image(name):
        parts.append(f"![{caption}]({url})")
    elif url:
        parts.append(f"[{name}]({url})")
    elif path:
        parts.append(f"{'Image' if is_image(path) else 'File'} `{name}` is in the review document.")
    if item.get("excerpt"):
        parts.append("```text\n" + str(item["excerpt"]).rstrip("\n") + "\n```")
    return "\n\n".join(parts)


def finding_body(f, urls=None, footer=True, moved_from=None):
    """The thread body. `urls` maps an evidence path to the URL the host gave its uploaded copy.
    `moved_from` is the causal `file:line` when the thread sits at a symptom site instead."""
    urls = urls or {}
    label, action = SEVERITY[f["severity"]]
    parts = [f"**{label}** ({action}) · **{f['id']}**: {f.get('title', '')}".rstrip(": "), "",
             f["pr_comment"]]
    extra = []
    if moved_from:
        extra.append(f"**Root cause at** `{moved_from}`, outside this diff. This thread sits at the first "
                     f"symptom site the PR changes.")
    if f.get("root_cause"):
        extra.append(f"**Why:** {f['root_cause']}")
    if f.get("symptom_sites"):
        extra.append("**Also at:** " + ", ".join(f"`{s}`" for s in f["symptom_sites"]))
    if f.get("verify_fixed_when"):
        extra.append(f"**Verified fixed when:** {f['verify_fixed_when']}")
    extra += [evidence_block(e, urls.get(e.get("path"))) for e in f.get("evidence") or []]
    if extra:
        parts += [""] + ["\n\n".join(extra)]
    if footer:
        parts += ["", FOOTER.format(id=f["id"])]
    return "\n".join(parts)


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def scope_statement(doc):
    s = doc.get("scope") or {}
    rng = f"`{s.get('merge_base', '?')[:12]}..{s.get('source_head', '?')[:12]}`"
    counts = []
    if isinstance(s.get("commits"), int):
        counts.append(plural(s["commits"], "commit"))
    if isinstance(s.get("files"), int):
        counts.append(plural(s["files"], "file"))
    counted = f" ({', '.join(counts)})" if counts else ""
    target = s.get("target", "the target branch")
    if doc.get("mode") == "promotion":
        return (f"This review and any approval cover only the {s.get('source', 'source')} to {target} "
                f"delta, commits {rng}{counted}. They are not technical sign-off of the pre-existing "
                f"{target} baseline, acceptance of the release for production, or closure of any "
                f"standing register finding.")
    return f"This review covers the PR delta only, commits {rng} against `{target}`{counted}."


def checked_line(doc):
    """The checks that ran at the reviewed commit, so the author can see what the verdict rests on."""
    scope = doc.get("scope") or {}
    ran, skipped = scope.get("checked") or [], scope.get("not_checked") or []
    if not ran and not skipped:
        return ""
    line = f"**Checked at `{scope.get('source_head', '?')[:12]}`:** " + ("; ".join(ran) if ran else "nothing ran") + "."
    if skipped:
        line += " **Not checked:** " + "; ".join(skipped) + "."
    return line


def sibling(name):
    """Load a checker script that sits beside this file."""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location(name, os.path.join(here, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def citation_problems(doc, checkout):
    """Citation errors at the reviewed commit, from check_citations.py beside this file (protocol.md §6)."""
    checker = sibling("check_citations")
    head = (doc.get("scope") or {}).get("source_head", "")
    try:
        tree = checker.Tree(checkout, head)
    except ValueError as err:
        raise SystemExit(f"Cannot check citations at {head[:12] or 'an unnamed commit'}: {err}\n"
                         "Run the poster from the reviewed checkout, name it with --checkout, "
                         "or pass --skip-citation-check when no checkout exists.")
    return [f"{fid} {cite}: {msg}" for level, fid, cite, msg in checker.check(doc, tree) if level == "error"]


def claim_problems(doc, checkout, base_dir, run_commands=True, findings_path=None, allow_unsourced=False):
    """Return (errors, warnings) from check_claims.py: claims that fail, excerpts not in their saved output,
    and numbers or SHAs no claim covers (protocol.md §6). Without a checkout, command claims are not run."""
    results = sibling("check_claims").check(doc, checkout, base_dir, run_commands, findings_path, allow_unsourced)
    errors = [f"{where}: {msg}" for level, where, msg in results if level == "error"]
    warnings = [f"{where}: {msg}" for level, where, msg in results if level != "error"]
    return errors, warnings


# Parts of the summary a flag can drop, all on by default.
SUMMARY_PARTS = ("scope", "checked", "good", "footer")


def carried_over_table(doc):
    """The majors an earlier PR left open, under the IDs and threads they were posted with."""
    rows = [r for r in doc.get("carried_over") or [] if isinstance(r, dict)]
    if not rows:
        return []
    lines = ["**Carried over from earlier PRs:**", "", "| ID | Thread | Status | Finding | Evidence at this head |",
             "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {cell(r.get('id', '?'))} | {cell(r.get('thread', ''))} | {cell(r.get('status', 'open'))} "
                     f"| {cell(r.get('title', ''))} | {cell(r.get('evidence', ''))} |")
    return lines + [""]


def summary_body(doc, threads_by_id=None, outside=(), parts=SUMMARY_PARTS):
    threads_by_id = threads_by_id or {}
    outside_ids = {f["id"] for f in outside}
    verdict = doc["verdict"].replace("_", " ").capitalize()
    scope = f" {scope_statement(doc)}" if "scope" in parts else ""
    lines = [f"**Verdict: {verdict}.**{scope}", "",
             "Severity: " + " · ".join(f"**{label}** {action}" for label, action in SEVERITY.values()), ""]

    checked = checked_line(doc) if "checked" in parts else ""
    if checked:
        lines += [checked, ""]

    threaded = [f for f in doc["findings"] if f["severity"] != "nit"]
    if threaded:
        lines += ["| ID | Severity | Finding | Where | Status |", "|---|---|---|---|---|"]
        for f in threaded:
            t = threads_by_id.get(f["id"])
            fid = f"[{f['id']}]({t['url']})" if t and t.get("url") else f["id"]
            where = f"`{f.get('file', '')}:{f.get('line', '')}`"
            if f["id"] in outside_ids:
                where += " (outside the diff, see below)"
            status = f"re-graded as {f['regraded_to']}" if f.get("regraded_to") else f.get("status", "open")
            lines.append(f"| {fid} | {SEVERITY[f['severity']][0]} | {cell(f.get('title', ''))} "
                         f"| {cell(where)} | {status} |")
        lines.append("")
    else:
        lines += ["No blockers, questions or majors.", ""]

    open_outside = [f for f in outside if outstanding(f)]
    if open_outside:
        lines.append("**Outside the diff.** These sit in files this PR does not change, or at lines the host "
                     "cannot anchor, so they have no thread:")
        lines += [f"- **{f['id']}** {f.get('title', '')}, `{f.get('file', '')}:{f.get('line', '')}`. "
                  f"{f['pr_comment']}" for f in open_outside]
        lines.append("")

    nits = [f for f in doc["findings"] if f["severity"] == "nit" and outstanding(f)]
    if nits:
        lines.append("**Nits** (optional, no thread to resolve):")
        lines += [f"- **{f['id']}** {f.get('title', '')}, `{f.get('file', '')}:{f.get('line', '')}`. "
                  f"{f['pr_comment']}" for f in nits]
        lines.append("")

    lines += carried_over_table(doc)

    good = doc.get("genuinely_good") or [] if "good" in parts else []
    if good:
        lines.append("**Good in this delta:**")
        lines += [f"- {g}" for g in good]
        lines.append("")

    if "footer" in parts:
        lines.append(SUMMARY_FOOTER)
    return "\n".join(lines).rstrip("\n")


def evidence_problems(f, base_dir=None):
    """Problems with one finding's evidence. `base_dir` (the findings.json folder) enables file checks."""
    fid, items = f.get("id", "?"), f.get("evidence")
    if items in (None, []):
        return []
    if not isinstance(items, list):
        return [f"{fid}: evidence must be a list"]
    if f.get("severity") == "nit":
        return [f"{fid}: evidence is for blockers, questions and majors only"]
    problems = []
    for n, item in enumerate(items, 1):
        where = f"{fid} evidence {n}"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be an object")
            continue
        kind = item.get("kind")
        if kind not in EVIDENCE_KINDS:
            problems.append(f"{where}: unknown kind {kind!r}")
        for field in ("caption", "method"):
            if not str(item.get(field) or "").strip():
                problems.append(f"{where}: {field} is required")
        path = item.get("path")
        if not path:
            if kind not in FILELESS_KINDS or not item.get("excerpt"):
                problems.append(f"{where}: path is required unless a unit_test or transcript has an excerpt")
            continue
        parts = str(path).replace("\\", "/").split("/")
        if os.path.isabs(path) or re.match(r"^[A-Za-z]:", path) or ".." in parts:
            problems.append(f"{where}: path {path!r} must be relative to findings.json, without '..'")
            continue
        if os.path.splitext(path)[1].lower() not in EVIDENCE_EXTS:
            problems.append(f"{where}: {path!r} is not an image, video or text file")
            continue
        if base_dir is None:
            continue
        full = os.path.join(base_dir, path)
        if not os.path.isfile(full):
            problems.append(f"{where}: {path} not found beside findings.json")
        elif os.path.getsize(full) > MAX_EVIDENCE_BYTES:
            problems.append(f"{where}: {path} is larger than {MAX_EVIDENCE_BYTES // (1024 * 1024)} MB")
    return problems


def regrade_problems(doc):
    """Problems with `regraded_to`. A wrong one would lift a blocker with nothing left to track its rest."""
    findings = doc.get("findings", [])
    by_id = {f.get("id"): f for f in findings}
    problems = []
    for f in findings:
        fid, successor, status = f.get("id", "?"), f.get("regraded_to"), f.get("status", "open")
        if successor is None:
            continue
        if not isinstance(successor, str) or successor not in by_id:
            problems.append(f"{fid}: regraded_to {successor!r} is not the ID of a finding in this file")
            continue
        if status in STATUSES - GATING:
            problems.append(f"{fid}: regraded_to needs the status open, partial or regressed, not {status!r}")
        if by_id[successor].get("status") == "retracted":
            problems.append(f"{fid}: regraded_to {successor} is retracted, so nothing tracks the rest of {fid}")
        seen, step, last = set(), successor, successor
        while isinstance(step, str) and step in by_id and step not in seen:
            seen.add(step)
            last, step = step, by_id[step].get("regraded_to")
        if fid in seen:
            problems.append(f"{fid}: regraded_to leads back to {fid}")
        elif (f.get("severity") == "blocker" and by_id[last].get("severity") == "question" and outstanding(by_id[last])
              and doc.get("verdict") != "request_changes"):
            problems.append(f"verdict {doc.get('verdict')!r} but question {last} carries the rest of blocker {fid} and is "
                            f"still {by_id[last].get('status', 'open')}. Set it to fixed once it is answered, or use request_changes")
    return problems


def validate(doc, base_dir=None):
    """Reject a document the poster cannot act on safely. Returns a list of problems."""
    problems = []
    for f in doc.get("findings", []):
        if f.get("severity") not in SEVERITY:
            problems.append(f"{f.get('id', '?')}: unknown severity {f.get('severity')!r}")
        if f.get("status", "open") not in STATUSES:
            problems.append(f"{f.get('id', '?')}: unknown status {f.get('status')!r}")
        problems += evidence_problems(f, base_dir)
    ids = [f.get("id") for f in doc.get("findings", [])]
    problems += [f"{fid}: used by {ids.count(fid)} findings. Every finding needs its own ID"
                 for fid in dict.fromkeys(ids) if ids.count(fid) > 1]
    problems += regrade_problems(doc)
    gating_blockers = [f["id"] for f in doc.get("findings", []) if f.get("severity") == "blocker" and outstanding(f)]
    if gating_blockers and doc.get("verdict") != "request_changes":
        problems.append(f"verdict {doc.get('verdict')!r} but blockers still gate: {', '.join(gating_blockers)}")
    for key in ("checked", "not_checked"):
        value = (doc.get("scope") or {}).get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            problems.append(f"scope.{key} must be a list of strings")
    return problems


def compute_vote(doc, by_marker, reject):
    """Return the neutral vote: approve, approve_with_suggestions, waiting_for_author or reject."""
    gating = False
    suggestions = False
    for f in doc["findings"]:
        status = f.get("status", "open")
        if not outstanding(f):
            continue
        if f["severity"] == "blocker":
            gating = True  # a human disposition on the thread never lifts a Blocker
        elif f["severity"] == "question":
            t = by_marker.get(f["id"])
            answered = status == "open" and t is not None and t.get("status") == HUMAN_RESOLVED
            gating = gating or not answered  # an unanswered Q gates, and only a person resolving its thread answers it
        else:
            suggestions = True
    if gating:
        return "reject" if reject else "waiting_for_author"
    return "approve_with_suggestions" if suggestions else "approve"


def attach_evidence(host, f, base_dir):
    """Upload a finding's evidence files where the host can. Returns {path: url} for the thread body."""
    attach = getattr(host, "attach", None)
    if attach is None or base_dir is None:
        return {}
    urls = {}
    for item in f.get("evidence") or []:
        path = item.get("path")
        if path and not item.get("url") and path not in urls:
            url = attach(base_dir, path)
            if url:
                urls[path] = url
    return urls


# ---------------------------------------------------------------------------------------------
# Anchoring: which files the PR changes, and where each new thread goes.
# ---------------------------------------------------------------------------------------------

# Azure DevOps VersionControlChangeType flags. A deleted file, or the old path of a rename, has no
# right-hand side to anchor on. The REST API sends the names, the MCP server sends the number.
CHANGE_DELETE, CHANGE_SOURCE_RENAME = 16, 1024
SITE_RE = re.compile(r"^(?P<path>[^\s:`]+):(?P<line>\d+)")


def norm_path(path):
    return str(path or "").strip().strip("`").lstrip("/")


def split_site(site):
    """`path:line`, `path:12-14` or `path:12 note` -> (path, 12). A site without a line gives (path, None)."""
    text = str(site or "").strip().strip("`")
    m = SITE_RE.match(text)
    return (norm_path(m.group("path")), int(m.group("line"))) if m else (norm_path(text), None)


def anchorable(change_type):
    if isinstance(change_type, int):
        return not change_type & (CHANGE_DELETE | CHANGE_SOURCE_RENAME)
    words = {w.strip().lower() for w in str(change_type or "").split(",")}
    return not words & {"delete", "sourcerename"}


def changed_paths(entries):
    """The right-hand paths of Azure DevOps change entries, or of plain path strings."""
    out = set()
    for e in entries or []:
        if isinstance(e, str):
            if e.strip():
                out.add(norm_path(e))
            continue
        if not isinstance(e, dict):
            continue
        item = e.get("item") or {}
        if item.get("isFolder") or not anchorable(e.get("changeType")):
            continue
        if item.get("path"):
            out.add(norm_path(item["path"]))
    return out


def change_entries(data):
    """The change entries in an iteration-changes response, an MCP `changedFilesSummary`, or a list."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        if "changeEntries" in data:
            return data["changeEntries"] or []
        if "changedFilesSummary" in data:
            return change_entries(data["changedFilesSummary"])
    return []


def load_changed_files(paths):
    """Read --changed-files: JSON as Azure DevOps or its MCP server returns it, or one path per line."""
    out = set()
    for path in paths:
        with open(path) as fh:
            text = fh.read()
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, (dict, list)):
            out |= changed_paths(change_entries(data))
        else:
            out |= {norm_path(line) for line in text.splitlines() if line.strip() and not line.startswith("#")}
    return out


def git_changed_files(doc, checkout):
    """Files changed from scope.merge_base to scope.source_head in the checkout, or None when git cannot say."""
    scope = doc.get("scope") or {}
    base, head = scope.get("merge_base"), scope.get("source_head")
    if not base or not head:
        return None
    try:
        out = subprocess.run(["git", "-C", checkout or ".", "diff", "--name-only", "-z", "--diff-filter=d",
                              base, head], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return {norm_path(p) for p in out.split("\0") if p}


def needs_thread(f, by_marker):
    return by_marker.get(f["id"]) is None and outstanding(f) and f["severity"] != "nit"


def plan_anchors(doc, by_marker, changed):
    """Map finding ID -> (path, line, moved_from) for each thread to create, or None to leave it out.

    With `changed` unknown every thread anchors at its causal site. Otherwise a finding on a file the
    PR does not change anchors at its first symptom site in a changed file, and with none it gets no
    thread and goes to the summary's "Outside the diff" list.
    """
    plan = {}
    for f in doc["findings"]:
        if not needs_thread(f, by_marker):
            continue
        path = norm_path(f.get("file")) or None
        if changed is None or path is None or path in changed:
            plan[f["id"]] = (path, f.get("line"), None)
            continue
        site = next((s for s in (split_site(s) for s in f.get("symptom_sites") or []) if s[0] in changed), None)
        plan[f["id"]] = (site[0], site[1], site_text(path, f.get("line"))) if site else None
    return plan


def site_text(path, line):
    """`path:line`, or the bare path when the finding has no line."""
    return f"{path}:{line}" if line not in (None, "") else str(path)


def describe_anchors(doc, plan):
    """One line per planned thread, for the dry run and the log of a live or emit run."""
    lines = []
    for f in doc["findings"]:
        if f["id"] not in plan:
            continue
        where = site_text(norm_path(f.get("file")), f.get("line"))
        anchor = plan[f["id"]]
        if anchor is None:
            lines.append(f"ANCHOR {f['id']}: {where} is not changed by this PR and no symptom site is. "
                         f"Moved to the summary under Outside the diff.")
        elif anchor[2]:
            lines.append(f"ANCHOR {f['id']}: {where} is not changed by this PR. Thread at symptom site "
                         f"{anchor[0]}:{anchor[1] or 1}.")
        else:
            lines.append(f"ANCHOR {f['id']}: thread at {anchor[0] or 'the PR, no file'}"
                         f"{':' + str(anchor[1] or 1) if anchor[0] else ''}.")
    return lines


def reconcile(host, doc, by_marker, base_dir=None, footers=True, threads_by_id=None, anchors=None):
    """Create, reply to, resolve or reactivate one thread per threaded finding. Idempotent.

    Returns (threads_by_id, outside): every finding's thread, existing or new, and the findings the
    host could not anchor at their line. Pass `threads_by_id` to have it filled as threads are made,
    so a caller still knows them when a later host call fails. `anchors` is plan_anchors' map: a
    finding it maps to None gets no thread and lands in `outside`. Evidence is uploaded only for a
    thread being created, so a re-run never uploads a file twice.
    """
    head = (doc.get("scope") or {}).get("source_head", "")[:12]
    threads_by_id = {} if threads_by_id is None else threads_by_id
    anchors = anchors or {}
    outside = []
    # Re-graded findings go last, so a run that fails partway never closes one before its successor's thread exists.
    # A successor that lives only in the summary is posted after this loop, and a re-run repairs a failure there.
    for f in sorted(doc["findings"], key=lambda f: bool(f.get("regraded_to"))):
        t = by_marker.get(f["id"])
        status, successor = f.get("status", "open"), f.get("regraded_to")
        tag = REPLY_FOOTER.format(id=f["id"]) if footers else ""
        if t is None:
            # Nits live in the summary only. Fixed, retracted or re-graded findings that never had a thread need none.
            if outstanding(f) and f["severity"] != "nit":
                anchor = anchors.get(f["id"], (f.get("file"), f.get("line"), None))
                if anchor is None:
                    outside.append(f)
                    continue
                path, line, moved_from = anchor
                body = finding_body(f, attach_evidence(host, f, base_dir), footers, moved_from)
                t = host.create_thread(body, path, line)
                if t is None:
                    outside.append(f)
                else:
                    threads_by_id[f["id"]] = t
            continue
        threads_by_id[f["id"]] = t
        tstatus = t.get("status")
        if successor:
            # A thread a person resolved gets no reply, because the reply would mark it as the poster's to reopen.
            regraded = f"Re-graded as {successor} at"
            closing = next((c for c in reversed(t["comments"]) if poster_reply(c, RESOLVING, RESOLVING_EXACT)), "")
            if tstatus == ACTIVE or tstatus == BOT_RESOLVED and not closing.lstrip().startswith(regraded):
                host.reply(t, f"{regraded} `{head}`. The rest of this finding is tracked there. {tag}".rstrip())
            if tstatus == ACTIVE:
                host.set_status(t, "closed")
            continue
        if tstatus == HUMAN_RESOLVED:
            if status in ("regressed", "partial") and not thread_mentions(t, f"Marked {status}"):
                host.reply(t, f"Marked {status} at `{head}`. Left as the reviewer disposed it. {tag}".rstrip())
            continue  # a human closed this conversation; never reopen it
        # Reopening sets the status first. A "Still open" reply on a thread that stayed closed reads as a person's answer.
        if status == "open" and tstatus == BOT_RESOLVED:
            host.set_status(t, "active")
            host.reply(t, f"Still open at `{head}`, re-verified against its criterion. {tag}".rstrip())
        elif status in ("regressed", "partial") and tstatus == BOT_RESOLVED:
            host.set_status(t, "active")
            host.reply(t, f"{status.capitalize()} at `{head}`. The fix no longer holds. {tag}".rstrip())
        elif status == "fixed" and tstatus == ACTIVE:
            host.reply(t, f"Verified fixed at `{head}` (criterion met). {tag}".rstrip())
            host.set_status(t, "resolved")
        elif status == "retracted" and tstatus == ACTIVE:
            host.reply(t, f"Retracted. This finding was wrong, see the review document for the correction. {tag}".rstrip())
            host.set_status(t, "closed")
    return threads_by_id, outside


# ---------------------------------------------------------------------------------------------
# HTTP and auth helpers.
# ---------------------------------------------------------------------------------------------

class HostError(Exception):
    def __init__(self, status, message):
        super().__init__(f"{status} {message}")
        self.status = status


class PostingRefused(Exception):
    """The PR is not the one this review covers, so nothing may be posted to it."""


class Http:
    """JSON over urllib. Dry-run prints writes unsent; GETs still run when a token is present."""

    def __init__(self, auth_header, dry_run, extra_headers=None):
        self.auth_header = auth_header
        self.dry_run = dry_run
        self.extra_headers = extra_headers or {}

    def call(self, method, url, body=None, content_type="application/json", read_only=False):
        # A GraphQL query is a POST that writes nothing, so it passes `read_only` to run in a dry-run.
        if self.dry_run and ((method != "GET" and not read_only) or not self.auth_header):
            print(f"DRY-RUN {method} {url}")
            if body is not None:
                print("  " + json.dumps(body, indent=2, ensure_ascii=False).replace("\n", "\n  "))
            return None
        headers = {"Content-Type": content_type, **self.extra_headers}
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, method=method, headers=headers, data=data)
        try:
            with urllib.request.urlopen(req) as resp:
                payload = resp.read()
                return json.loads(payload) if payload else {}
        except urllib.error.HTTPError as e:
            raise HostError(e.code, f"{method} {url}: {e.read().decode(errors='replace')[:500]}")

    def upload(self, url, data, content_type="application/octet-stream"):
        """POST raw bytes, such as an attachment. Dry-run prints the size instead of sending."""
        if self.dry_run:
            print(f"DRY-RUN POST {url}")
            print(f"  <{len(data)} bytes, {content_type}>")
            return None
        headers = {"Content-Type": content_type, **self.extra_headers}
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        req = urllib.request.Request(url, method="POST", headers=headers, data=data)
        try:
            with urllib.request.urlopen(req) as resp:
                payload = resp.read()
                return json.loads(payload) if payload else {}
        except urllib.error.HTTPError as e:
            raise HostError(e.code, f"POST {url}: {e.read().decode(errors='replace')[:500]}")


def is_jwt(token):
    return token.startswith("eyJ") and token.count(".") == 2


def read_token_file(path):
    with open(os.path.expanduser(path)) as fh:
        return fh.read().strip()


def first_env(*names):
    for n in names:
        v = os.environ.get(n)
        if v:
            return v
    return None


# ---------------------------------------------------------------------------------------------
# Azure DevOps adapter.
# ---------------------------------------------------------------------------------------------

class AzureDevOps:
    API = "7.1"
    OPEN_STATUSES = {"active", "pending"}
    HUMAN_STATUSES = {"wontFix", "byDesign"}
    STATUS_OUT = {"active": "active", "resolved": "fixed", "closed": "closed"}
    VOTE = {"approve": 10, "approve_with_suggestions": 5, "waiting_for_author": -5, "reject": -10}

    def __init__(self, org_url, project, repo, pr, token, dry_run):
        self.org_url = org_url.rstrip("/")
        self.project, self.repo, self.pr = project, repo, pr
        self.base = (f"{self.org_url}/{urllib.parse.quote(project)}/_apis/git/repositories/"
                     f"{urllib.parse.quote(repo)}/pullRequests/{pr}")
        if not token:
            auth = None
        elif is_jwt(token):
            auth = f"Bearer {token}"  # an Entra access token, such as one from `az account get-access-token`
        else:
            auth = "Basic " + base64.b64encode(f":{token}".encode()).decode()
        self.http = Http(auth, dry_run)
        self._attachments = None

    def attach(self, base_dir, path):
        """Upload one evidence file as a PR attachment and return its URL for `![...](url)`."""
        name = os.path.basename(path)
        if self._attachments is None:
            # Microsoft documents no behaviour for a duplicate name, so reuse an existing upload.
            data = self.http.call("GET", f"{self.base}/attachments?api-version={self.API}") or {}
            self._attachments = {a.get("displayName"): a.get("url") for a in data.get("value", [])}
        if self._attachments.get(name):
            return self._attachments[name]
        with open(os.path.join(base_dir, path), "rb") as fh:
            data = fh.read()
        raw = self.http.upload(f"{self.base}/attachments/{urllib.parse.quote(name)}?api-version={self.API}", data)
        url = (raw or {}).get("url") or (DRY_RUN_ATTACHMENT.format(name=name) if self.http.dry_run else None)
        if url:
            self._attachments[name] = url
        return url

    def thread_url(self, thread_id):
        return (f"{self.org_url}/{urllib.parse.quote(self.project)}/_git/{urllib.parse.quote(self.repo)}"
                f"/pullrequest/{self.pr}?discussionId={thread_id}")

    def _normalise(self, raw):
        bodies = [c.get("content") or "" for c in raw.get("comments", [])]
        status = raw.get("status") or "active"
        if status in self.OPEN_STATUSES:
            neutral = ACTIVE
        elif status in self.HUMAN_STATUSES:
            neutral = HUMAN_RESOLVED
        else:
            # `fixed` and `closed` are set by whoever resolves the thread, the poster or a person.
            neutral = BOT_RESOLVED if resolved_by_poster(bodies) else HUMAN_RESOLVED
        return {"id": raw["id"], "status": neutral, "comments": bodies,
                "url": self.thread_url(raw["id"]), "raw_status": status}

    def live_head(self):
        """The PR's latest source commit, or None when unread, as in a dry run without a token."""
        data = self.http.call("GET", f"{self.base}?api-version={self.API}") or {}
        return (data.get("lastMergeSourceCommit") or {}).get("commitId")

    def threads(self):
        data = self.http.call("GET", f"{self.base}/threads?api-version={self.API}") or {}
        return [self._normalise(t) for t in data.get("value", []) if not t.get("isDeleted")]

    # The documented page size cap for iteration changes. The response's nextSkip pages past it.
    CHANGES_PAGE = 2000

    def changed_files(self):
        """Paths the PR changes at its latest iteration, against the common commit. None when unread,
        as in a dry run without a token."""
        data = self.http.call("GET", f"{self.base}/iterations?api-version={self.API}")
        if data is None:
            return None
        # List endpoints wrap their items in `value`, but this one's reference shows only the array.
        items = data if isinstance(data, list) else data.get("value") or []
        ids = [i["id"] for i in items if isinstance(i, dict) and isinstance(i.get("id"), int)]
        if not ids:
            return None
        entries, skip = [], 0
        while True:
            page = self.http.call("GET", f"{self.base}/iterations/{max(ids)}/changes?$top={self.CHANGES_PAGE}"
                                         f"&$skip={skip}&$compareTo=0&api-version={self.API}") or {}
            entries += page.get("changeEntries") or []
            nxt = page.get("nextSkip") or 0
            if nxt <= skip:
                return changed_paths(entries)
            skip = nxt

    def create_thread(self, body, path=None, line=None, status="active"):
        payload = {"comments": [{"parentCommentId": 0, "content": body, "commentType": "text"}],
                   "status": status}
        if path:
            ln = max(int(line or 1), 1)
            payload["threadContext"] = {"filePath": "/" + path.lstrip("/"),
                                        "rightFileStart": {"line": ln, "offset": 1},
                                        "rightFileEnd": {"line": ln, "offset": 1}}
        raw = self.http.call("POST", f"{self.base}/threads?api-version={self.API}", payload)
        if not raw:
            return {"id": None, "status": ACTIVE, "comments": [body], "url": None}
        return self._normalise(raw)

    def reply(self, thread, body):
        self.http.call("POST", f"{self.base}/threads/{thread['id']}/comments?api-version={self.API}",
                       {"parentCommentId": 1, "content": body, "commentType": "text"})

    def set_status(self, thread, status):
        self.http.call("PATCH", f"{self.base}/threads/{thread['id']}?api-version={self.API}",
                       {"status": self.STATUS_OUT[status]})

    def upsert_summary(self, body, existing):
        if existing is None:
            return self.create_thread(body).get("id")
        # Edit the summary in place so the PR keeps one current summary.
        self.http.call("PATCH", f"{self.base}/threads/{existing['id']}/comments/1?api-version={self.API}",
                       {"content": body})
        return existing["id"]

    def vote(self, neutral):
        data = self.http.call("GET", f"{self.org_url}/_apis/connectionData?api-version={self.API}-preview") or {}
        rid = (data.get("authenticatedUser") or {}).get("id")
        if not rid:
            print(f"{'DRY-RUN' if self.http.dry_run else 'WARN'}: vote={neutral} not cast "
                  f"(reviewer identity not resolved)")
            return
        self.http.call("PUT", f"{self.base}/reviewers/{rid}?api-version={self.API}",
                       {"vote": self.VOTE[neutral], "id": rid})


# ---------------------------------------------------------------------------------------------
# GitHub adapter. REST for comments and reviews, GraphQL for listing and resolving threads,
# because REST cannot resolve a review thread.
# ---------------------------------------------------------------------------------------------

class GitHub:
    # Supported until 2028-03-10 per GitHub's REST API versions page.
    API_VERSION = "2022-11-28"
    EVENT = {"approve": "APPROVE", "approve_with_suggestions": "APPROVE",
             "waiting_for_author": "REQUEST_CHANGES", "reject": "REQUEST_CHANGES"}
    THREADS_QUERY = """
query($o:String!,$n:String!,$pr:Int!,$after:String){
  repository(owner:$o,name:$n){ pullRequest(number:$pr){
    reviewThreads(first:100, after:$after){
      pageInfo{hasNextPage endCursor}
      nodes{ id isResolved path line
        comments(first:100){ nodes{ databaseId body url } } } } } } }"""

    def __init__(self, owner, name, pr, token, head_sha, dry_run, api_url="https://api.github.com"):
        self.owner, self.name, self.pr = owner, name, int(pr)
        self.head_sha = head_sha
        self.api = api_url.rstrip("/")
        self.repo_api = f"{self.api}/repos/{owner}/{name}"
        self.http = Http(f"Bearer {token}" if token else None, dry_run,
                         {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": self.API_VERSION})

    @classmethod
    def from_args(cls, args, doc):
        repo = args.repo or first_env("GITHUB_REPOSITORY")
        pr = args.pr or cls._pr_from_actions()
        token = first_env("GITHUB_TOKEN", "GH_TOKEN")
        if not token and (args.token_file or first_env("GITHUB_TOKEN_FILE")):
            token = read_token_file(args.token_file or first_env("GITHUB_TOKEN_FILE"))
        if not token:
            token = cls._gh_cli_token()
        head = (doc.get("scope") or {}).get("source_head", "")
        missing = []
        if not repo or "/" not in repo:
            missing.append("repo (--repo owner/name or GITHUB_REPOSITORY)")
        if not pr:
            missing.append("pr (--pr or the Actions pull_request event)")
        if not head:
            missing.append("scope.source_head in findings.json")
        if not token:
            missing.append("token (GITHUB_TOKEN, GH_TOKEN, --token-file, or a signed-in `gh` CLI)")
        owner, _, name = (repo or "OWNER/REPO").partition("/")
        return cls(owner, name, pr or 0, token or "", head, args.dry_run,
                   first_env("GITHUB_API_URL") or "https://api.github.com"), missing

    @staticmethod
    def _pr_from_actions():
        path = first_env("GITHUB_EVENT_PATH")
        if path and os.path.exists(path):
            with open(path) as fh:
                number = (json.load(fh).get("pull_request") or {}).get("number")
            if number:
                return str(number)
        m = re.match(r"refs/pull/(\d+)/", first_env("GITHUB_REF") or "")
        return m.group(1) if m else None

    @staticmethod
    def _gh_cli_token():
        try:
            return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True,
                                  check=True).stdout.strip() or None
        except (OSError, subprocess.CalledProcessError):
            return None

    def attach(self, base_dir, path):
        # GitHub has no API that attaches a file to a PR comment, so the body names the file instead.
        return None

    def live_head(self):
        """The PR's latest source commit, or None when unread, as in a dry run without a token."""
        data = self.http.call("GET", f"{self.repo_api}/pulls/{self.pr}") or {}
        return (data.get("head") or {}).get("sha")

    def _graphql(self, query, variables, read_only):
        data = self.http.call("POST", f"{self.api}/graphql", {"query": query, "variables": variables},
                              read_only=read_only)
        if data and data.get("errors"):
            raise HostError(200, f"GraphQL: {data['errors']}")
        return (data or {}).get("data") or {}

    def _status(self, node, bodies):
        if not node.get("isResolved"):
            return ACTIVE
        return BOT_RESOLVED if resolved_by_poster(bodies) else HUMAN_RESOLVED

    def threads(self):
        out, after = [], None
        while True:
            data = self._graphql(self.THREADS_QUERY, {"o": self.owner, "n": self.name, "pr": self.pr,
                                                      "after": after}, read_only=True)
            conn = ((data.get("repository") or {}).get("pullRequest") or {}).get("reviewThreads") or {}
            for node in conn.get("nodes") or []:
                comments = (node.get("comments") or {}).get("nodes") or []
                bodies = [c.get("body") or "" for c in comments]
                out.append({"id": node["id"], "status": self._status(node, bodies), "comments": bodies,
                            "url": comments[0]["url"] if comments else None,
                            "first_comment": comments[0]["databaseId"] if comments else None})
            page = conn.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                return out
            after = page.get("endCursor")

    def create_thread(self, body, path=None, line=None, status="active"):
        payload = {"body": body, "commit_id": self.head_sha, "path": path.lstrip("/"),
                   "line": max(int(line or 1), 1), "side": "RIGHT"}
        try:
            raw = self.http.call("POST", f"{self.repo_api}/pulls/{self.pr}/comments", payload)
        except HostError as e:
            if e.status == 422:
                return None  # GitHub anchors review comments only on lines inside the diff
            raise
        if not raw:
            return {"id": None, "status": ACTIVE, "comments": [body], "url": None, "first_comment": None}
        # The GraphQL thread ID is not in the REST response. A later run finds the thread by its footer.
        return {"id": None, "status": ACTIVE, "comments": [body], "url": raw.get("html_url"),
                "first_comment": raw.get("id")}

    def reply(self, thread, body):
        self.http.call("POST", f"{self.repo_api}/pulls/{self.pr}/comments/{thread['first_comment']}/replies",
                       {"body": body})

    def set_status(self, thread, status):
        mutation = "unresolveReviewThread" if status == "active" else "resolveReviewThread"
        self._graphql(f"mutation($t:ID!){{{mutation}(input:{{threadId:$t}}){{thread{{id isResolved}}}}}}",
                      {"t": thread["id"]}, read_only=False)

    def _summary_comment(self, known_id=None):
        page = 1
        while True:
            batch = self.http.call("GET", f"{self.repo_api}/issues/{self.pr}/comments?per_page=100&page={page}")
            if not batch:
                return None
            for c in batch:
                if marker_of(c.get("body")) == SUMMARY_ID or (known_id and c.get("id") == known_id):
                    return c
            if len(batch) < 100:
                return None
            page += 1

    def upsert_summary(self, body, existing):
        # The summary is a PR conversation comment, not a review thread, so look it up here.
        current = self._summary_comment((existing or {}).get("id"))
        if current is None:
            raw = self.http.call("POST", f"{self.repo_api}/issues/{self.pr}/comments", {"body": body})
            return (raw or {}).get("id")
        self.http.call("PATCH", f"{self.repo_api}/issues/comments/{current['id']}", {"body": body})
        return current["id"]

    def vote(self, neutral):
        event = self.EVENT[neutral]
        body = f"pr-review vote: {neutral.replace('_', ' ')}. The review summary comment lists every finding."
        try:
            self.http.call("POST", f"{self.repo_api}/pulls/{self.pr}/reviews", {"event": event, "body": body})
        except HostError as e:
            if e.status not in (403, 422):
                raise
            # GitHub refuses approval or change requests on the author's own PR, and for an Actions
            # token unless the repository allows it. Leave a comment review instead.
            print(f"WARN: GitHub refused {event} ({e.status}); posting a comment review instead")
            self.http.call("POST", f"{self.repo_api}/pulls/{self.pr}/reviews", {"event": "COMMENT", "body": body})


# ---------------------------------------------------------------------------------------------
# Host selection, emit mode and the entry point.
# ---------------------------------------------------------------------------------------------

def origin_url():
    try:
        return subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def detect_host(requested, doc, environ=None, remote=None):
    """Resolve --host auto: findings.json scope.host, then the CI environment, then the origin URL."""
    if requested and requested != "auto":
        return requested
    environ = os.environ if environ is None else environ
    scope_host = (doc.get("scope") or {}).get("host")
    if scope_host in HOSTS:
        return scope_host
    if environ.get("SYSTEM_COLLECTIONURI") or environ.get("TF_BUILD"):
        return "azure"
    if environ.get("GITHUB_ACTIONS"):
        return "github"
    remote = origin_url() if remote is None else remote
    if "dev.azure.com" in remote or "visualstudio.com" in remote:
        return "azure"
    if "github.com" in remote:
        return "github"
    raise SystemExit("Cannot tell the PR host. Pass --host azure or --host github.")


class Recorder:
    """A host stand-in for --emit-threads: records the threads the live run would write."""

    def __init__(self, existing=()):
        self.existing = list(existing)
        self.actions = []

    def live_head(self):
        return None

    def threads(self):
        return self.existing

    def changed_files(self):
        # Emit mode reads nothing from the PR, so run() takes the files from --changed-files or git.
        return None

    def attach(self, base_dir, path):
        # MCP servers have no PR attachment tool, so record the file and let the body name it.
        self.actions.append({"action": "attach", "path": path})
        return None

    def create_thread(self, body, path=None, line=None, status="active"):
        self.actions.append({"action": "create_thread", "path": path, "line": line, "status": status, "body": body})
        return {"id": None, "status": ACTIVE, "comments": [body], "url": None}

    def reply(self, thread, body):
        self.actions.append({"action": "reply", "thread_id": thread.get("id"), "body": body})

    def set_status(self, thread, status):
        self.actions.append({"action": "set_status", "thread_id": thread.get("id"), "status": status})

    def upsert_summary(self, body, existing):
        self.actions.append({"action": "summary", "thread_id": existing and existing.get("id"), "body": body})

    def vote(self, neutral):
        self.actions.append({"action": "vote", "vote": neutral})


class LocalPathScrubber:
    """Wraps a host so every body it sends has absolute local paths replaced (--strip-local-paths)."""

    def __init__(self, host):
        self.host = host

    def __getattr__(self, name):
        return getattr(self.host, name)

    def create_thread(self, body, path=None, line=None, status="active"):
        return self.host.create_thread(strip_local_paths(body), path, line, status)

    def reply(self, thread, body):
        return self.host.reply(thread, strip_local_paths(body))

    def upsert_summary(self, body, existing):
        return self.host.upsert_summary(strip_local_paths(body), existing)


def thread_key(t):
    """The ID a thread is recorded under in `posted`: the thread ID, or GitHub's first comment ID."""
    return t.get("id") or t.get("first_comment")


def posted_ids(doc, host_name, pr):
    """The finding ID -> thread key map a live run recorded under `posted`, when it was for this host and PR."""
    posted = doc.get("posted") or {}
    if posted.get("host") != host_name or str(posted.get("pr")) != str(pr):
        return {}
    return posted.get("threads") or {}


def index_posted(threads, doc, host_name, pr):
    """Map finding ID -> thread for the threads `posted` recorded on this host and PR."""
    by_key = {}
    for t in threads:
        for key in (t.get("id"), t.get("first_comment")):
            if key is not None:
                by_key[key] = t
    return {fid: by_key[key] for fid, key in posted_ids(doc, host_name, pr).items() if key in by_key}


def build_host(name, args, doc):
    if name == "azure":
        token = first_env("SYSTEM_ACCESSTOKEN", "AZURE_DEVOPS_EXT_PAT")
        token_file = args.token_file or first_env("AZURE_DEVOPS_TOKEN_FILE")
        if not token and token_file:
            token = read_token_file(token_file)
        cfg = {"org-url": args.org_url or first_env("SYSTEM_COLLECTIONURI"),
               "project": args.project or first_env("SYSTEM_TEAMPROJECT"),
               "repo": args.repo or first_env("BUILD_REPOSITORY_NAME", "BUILD_REPOSITORY_ID"),
               "pr": args.pr or first_env("SYSTEM_PULLREQUEST_PULLREQUESTID")}
        missing = [k for k, v in cfg.items() if not v]
        if not token:
            missing.append("token (SYSTEM_ACCESSTOKEN, AZURE_DEVOPS_EXT_PAT, --token-file, or an Entra "
                           "token from `az account get-access-token` in AZURE_DEVOPS_EXT_PAT)")
        return AzureDevOps(cfg["org-url"] or "https://dev.azure.com/ORG/", cfg["project"] or "PROJECT",
                           cfg["repo"] or "REPO", cfg["pr"] or "0", token or "", args.dry_run), missing
    if name == "github":
        return GitHub.from_args(args, doc)
    raise SystemExit(f"Unknown host {name!r}")


HOSTS = {"azure", "github"}


def summary_parts(args):
    return tuple(p for p in SUMMARY_PARTS
                 if not getattr(args, "no_" + ("footers" if p == "footer" else p), False))


def posted_from(state):
    posted = {fid: thread_key(t) for fid, t in state.get("threads", {}).items() if thread_key(t) is not None}
    if state.get("summary") is not None:
        posted[SUMMARY_ID] = state["summary"]
    return posted


def changed_files_for(host, doc, args):
    """The files the PR changes, for a host that anchors only on them: the PR's own list first, then
    --changed-files, then `git diff` in the checkout. None when no source answers, or for GitHub,
    which refuses an out-of-diff line itself."""
    if not hasattr(host, "changed_files"):
        return None
    sources = [("PR iteration changes", host.changed_files)]
    if getattr(args, "changed_files", None):
        sources.append(("--changed-files", lambda: load_changed_files(args.changed_files)))
    sources.append(("git diff in the checkout", lambda: git_changed_files(doc, getattr(args, "checkout", "."))))
    for name, read in sources:
        changed = read()
        if changed:
            print(f"Changed files: {len(changed)} from {name}")
            return changed
        if changed is not None:
            # A PR always changes a file, so an empty list means the source was misread, such as MCP
            # output saved inside its text wrapper. Trusting it would move every thread to the summary.
            print(f"WARN: 0 changed files from {name}, so it is ignored.", file=sys.stderr)
    print("WARN: cannot tell which files the PR changes, so every thread anchors at its causal site. "
          "Pass --changed-files or run from the reviewed checkout.", file=sys.stderr)
    return None


def check_live_head(host, doc, pr, required):
    """Refuse a PR whose latest commit is not the reviewed one: the branch moved, or the PR number is wrong."""
    reviewed = (doc.get("scope") or {}).get("source_head") or ""
    live = host.live_head()
    if not live:
        if required:
            raise PostingRefused("The poster could not read the PR's latest commit, so it cannot compare it with the reviewed one")
        print("HEAD not checked: the PR's latest commit was not read. Compare it with scope.source_head before posting")
    elif len(reviewed) < 7:
        raise PostingRefused("scope.source_head in findings.json does not name the reviewed commit")
    elif not live.lower().startswith(reviewed.lower()):
        raise PostingRefused(f"PR {pr} is at `{live[:12]}`, but this review covers `{reviewed[:12]}`. Check the PR "
                             f"number. If it is right, the branch moved, so re-review it first")


def run(host, doc, args, base_dir=None, host_name=None, pr=None, state=None):
    """Post or reconcile everything. Returns (vote, posted), where posted maps finding ID -> thread key.

    Raises PostingRefused before the first write when the PR does not match the review. Emit mode and a dry run
    without a token cannot read the PR, so they only say that its commit was not checked.

    `state` collects the threads as they are made, so the caller can record them even when a later
    call, such as the vote, fails.
    """
    state = {} if state is None else state
    state.setdefault("threads", {})
    if getattr(args, "strip_local_paths", False):
        host = LocalPathScrubber(host)
    check_live_head(host, doc, pr, required=not (getattr(args, "dry_run", False) or getattr(args, "emit_threads", None)))
    threads = host.threads()
    by_marker = index_threads(threads)
    for fid, t in index_posted(threads, doc, host_name, pr).items():
        by_marker.setdefault(fid, t)
    reused = reused_ids(doc, by_marker)
    if reused:
        raise PostingRefused("A finding reuses the ID of a different one:\n  " + "\n  ".join(reused))
    footers = not getattr(args, "no_footers", False)
    anchors = {}
    if any(needs_thread(f, by_marker) for f in doc["findings"]):
        changed = changed_files_for(host, doc, args)
        anchors = plan_anchors(doc, by_marker, changed)
        if changed is not None:
            for line in describe_anchors(doc, anchors):
                print(line)
    threads_by_id, outside = reconcile(host, doc, by_marker, base_dir, footers, state["threads"], anchors)
    existing = by_marker.get(SUMMARY_ID)
    known = posted_ids(doc, host_name, pr).get(SUMMARY_ID)
    if existing is None and known is not None and host_name == "github":
        # GitHub keeps the summary as a PR conversation comment, outside the review threads. On
        # Azure DevOps a summary missing from the threads was deleted, so a new one is created.
        existing = {"id": known}
    state["summary"] = host.upsert_summary(summary_body(doc, threads_by_id, outside, summary_parts(args)), existing)
    vote = compute_vote(doc, by_marker, args.vote_reject)
    if not args.no_vote:
        host.vote(vote)
    return vote, posted_from(state)


def record_posted(path, doc, host_name, pr, posted):
    """Write the posted thread IDs back into findings.json, so a re-run finds them without footers."""
    if not posted:
        return
    # Merge into what earlier runs recorded, so a run that fails partway keeps the threads it never
    # reached. Without footers they are the only way a re-run finds those threads.
    threads = dict(posted_ids(doc, host_name, pr))
    threads.update(posted)
    doc["posted"] = {"host": host_name, "pr": str(pr), "threads": threads}
    # Write beside the file, then replace it, so a failed write never leaves findings.json half written.
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("findings", help="path to findings.json")
    p.add_argument("--host", choices=["auto", "azure", "github"], default="auto")
    p.add_argument("--org-url", help="Azure DevOps organisation URL")
    p.add_argument("--project", help="Azure DevOps project")
    p.add_argument("--repo", help="Azure DevOps repository name, or GitHub owner/name")
    p.add_argument("--pr", help="pull request number")
    p.add_argument("--token-file", help="file holding the token, read and never echoed")
    p.add_argument("--dry-run", action="store_true", help="print every write without sending it")
    p.add_argument("--emit-threads", metavar="FILE",
                   help="write the intended threads as JSON and send nothing, for posting by another client")
    p.add_argument("--changed-files", metavar="FILE", action="append",
                   help="the files the PR changes, as Azure DevOps or its MCP server returns them (JSON with "
                        "changeEntries) or one path per line. Repeat for each page. Used when the poster cannot "
                        "read the PR's iteration changes itself, as with --emit-threads")
    p.add_argument("--no-vote", action="store_true")
    p.add_argument("--vote-reject", action="store_true",
                   help="reject instead of waiting for author when gated (Azure DevOps -10 rather than -5)")
    p.add_argument("--fail-on-verdict", action="store_true",
                   help="exit 1 when the computed vote is negative (for pipeline gating)")
    p.add_argument("--checkout", default=".",
                   help="checkout of the reviewed repository, for the citation check (default: the current directory)")
    p.add_argument("--skip-citation-check", action="store_true",
                   help="post without checking cited files and lines, for a run with no checkout")
    p.add_argument("--no-scope", action="store_true", help="leave the scope statement out of the summary")
    p.add_argument("--no-checked", action="store_true", help="leave the Checked at line out of the summary")
    p.add_argument("--no-good", action="store_true", help="leave the Good in this delta list out of the summary")
    p.add_argument("--no-footers", action="store_true",
                   help="leave the _pr-review ..._ footers off. A re-run then finds its threads only by the "
                        "IDs a live run wrote back under `posted`")
    p.add_argument("--strip-local-paths", action="store_true",
                   help="replace absolute local paths in every body with <local>/name")
    p.add_argument("--allow-unsourced-excerpts", action="store_true",
                   help="warn instead of refusing when an excerpt names no excerpt_source, for a review "
                        "written before that field existed")
    p.add_argument("--skip-claim-check", action="store_true",
                   help="post without re-running the claims' commands. Saved-output claims and excerpts are "
                        "still checked")
    args = p.parse_args(argv)

    with open(args.findings) as fh:
        doc = json.load(fh)
    if doc.get("schema") != "pr-review/v1":
        raise SystemExit(f"Unsupported schema: {doc.get('schema')!r} (want pr-review/v1)")
    base_dir = os.path.dirname(os.path.abspath(args.findings))
    problems = validate(doc, base_dir)
    if problems:
        raise SystemExit("findings.json rejected:\n  " + "\n  ".join(problems))
    if not args.skip_citation_check:
        wrong = citation_problems(doc, args.checkout)
        if wrong:
            raise SystemExit("Citations rejected, nothing was posted:\n  " + "\n  ".join(wrong))
    errors, warnings = claim_problems(doc, args.checkout, base_dir,
                                      run_commands=not (args.skip_claim_check or args.skip_citation_check),
                                      findings_path=args.findings, allow_unsourced=args.allow_unsourced_excerpts)
    if errors:
        raise SystemExit("Claims or excerpts rejected, nothing was posted:\n  " + "\n  ".join(errors))
    if warnings:
        print(f"WARN: {plural(len(warnings), 'claim warning')} from check_claims.py:\n  "
              + "\n  ".join(warnings), file=sys.stderr)

    name = detect_host(args.host, doc)
    if args.emit_threads:
        recorder = Recorder()
        vote, _ = run(recorder, doc, args, base_dir)
        with open(args.emit_threads, "w") as fh:
            json.dump({"host": name, "actions": recorder.actions}, fh, indent=2, ensure_ascii=False)
        print(f"host={name} vote={vote} actions={len(recorder.actions)} written to {args.emit_threads}")
        return 0

    host, missing = build_host(name, args, doc)
    if missing and not args.dry_run:
        raise SystemExit(f"Missing for {name}: " + ", ".join(missing))
    pr = getattr(host, "pr", None)
    state = {}
    try:
        vote, _ = run(host, doc, args, base_dir, name, pr, state)
    except HostError as e:
        raise SystemExit(f"{name}: {e}")
    except PostingRefused as e:
        raise SystemExit(f"{name}: nothing was posted. {e}")
    finally:
        # Record what was posted even when a later call failed, so a re-run updates those threads.
        if not args.dry_run:
            record_posted(args.findings, doc, name, pr, posted_from(state))
    print(f"host={name} vote={vote} verdict={doc['verdict']} findings={len(doc['findings'])}")
    if args.fail_on_verdict and vote in ("waiting_for_author", "reject"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
