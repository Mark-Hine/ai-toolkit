---
verified: 2026-12-29
sources: house
---

# Canonical output: `findings.json` (schema `pr-review/v1`)

The machine-readable review. Everything downstream reads this file: the markdown document is
rendered from it (template.md), the poster consumes it (`scripts/post_review.py`,
`references/ci.md`), and the next re-review walks it to know what to re-verify. The document and
the JSON must stay in parity. Every finding ID in one appears in the other.

Write it next to the document: `pr-review-<source>-to-<target>-YYYY-MM-DD.json` (promotion) or
`pr-review-<branch-or-PR#>-YYYY-MM-DD.json` (feature). Local runs: the review folder under
`.local/pr-reviews/` (protocol.md §12). CI runs: the artifact staging directory.

## Shape

```json
{
  "schema": "pr-review/v1",
  "mode": "promotion",
  "run": "initial",
  "generated": "2026-08-30",
  "verdict": "request_changes",
  "scope": {
    "source": "sit",
    "target": "uat",
    "merge_base": "13da212b…",
    "source_head": "8e3be28a…",
    "commits": 297,
    "files": 271,
    "churn_note": "~78% formatter sweep, verified with git diff -w",
    "host": "azure",
    "destinations": ["azure", "confluence"],
    "inferences": ["platform=android (settings.gradle.kts)", "ticket_key=ABC (211 hits)", "host=azure (origin URL)"]
  },
  "standards_basis": "<the pack's standards-basis paragraph, verbatim>",
  "manifest": {
    "result": "pass_with_queries",
    "checks": [
      {"name": "merge_base", "result": "pass", "note": "target HEAD is the merge-base"},
      {"name": "release_list", "result": "pass", "note": ""},
      {"name": "dependencies", "result": "query", "note": "lib X 1.2 to 2.0 across two lockfiles. Intended?"},
      {"name": "tickets", "result": "pass", "note": "68/80 refs traceable"}
    ]
  },
  "findings": [
    {
      "id": "B1",
      "severity": "blocker",
      "title": "Failed delete reported as success",
      "file": "feature/payments/DeleteViewModel.kt",
      "line": 96,
      "symptom_sites": ["feature/payments/DeleteScreen.kt:210"],
      "root_cause": "repository result discarded at the call site; merge-base handled Failure",
      "merge_base_behaviour": "when(result) routed Failure to the error state",
      "standard": "ARCH-RECS",
      "finding": "<full engineer-facing evidence, the Evidence paragraph verbatim>",
      "pr_comment": "<the author-facing ask, the PR comment block verbatim>",
      "verify_fixed_when": "when(result) handles Failure at the call site and a failed delete renders the error state. Check file:line at the new head",
      "status": "open",
      "verification": {"adversarial": "confirmed", "lead_verified": true},
      "debug_only": false,
      "twin": null,
      "evidence": [
        {
          "kind": "device_harness",
          "path": "pr-review-evidence/78455-b1-delete-failure-shows-success.png",
          "caption": "Left: a failed delete shows the success screen. Right: the same failure at the merge-base shows the error state",
          "method": "Real screen and view model on an API 36 emulator, repository mocked to return Failure",
          "sha": "8e3be28a41c0",
          "device": "Pixel 9 Pro emulator, API 36"
        }
      ]
    }
  ],
  "claims": [
    {
      "text": "10 of the 31 non-merge commits carry no key",
      "command": "manifest_stats.py 13da212b 8e3be28a --ticket-key ABC",
      "expected": ["non-merge commits: 31", "unticketed non-merge commits: 10"]
    },
    {
      "text": "2 tests ran",
      "source": "pr-review-evidence/78455-junit.xml",
      "expected": "tests=\"2\""
    }
  ],
  "genuinely_good": ["<verified improvement, one line each>"],
  "register_crossref": [
    {"register_id": "SEC-02", "verdict": "unchanged", "evidence": "file:line or finding ID"}
  ]
}
```

## Field contract

Top level:

| Field | Values / notes |
|---|---|
| `schema` | `pr-review/v1`, literal. Bump only with a deliberate migration note. |
| `mode` | `promotion` \| `feature` |
| `run` | `initial` \| `re-review` |
| `verdict` | `approve` \| `approve_with_comments` \| `request_changes`, by the same rule as the document: any blocker or unanswered question that is `open`, `regressed` or `partial` ⇒ `request_changes`. A finding with `regraded_to` does not count, because its successor does |
| `scope` | the pinned range and counts. `inferences` lists every Phase-0 inference (mandatory in CI mode, protocol.md §24) |
| `scope.host` | optional, `azure` or `github`: where the PR lives. The poster uses it when `--host` is not given |
| `scope.destinations` | optional list of where the review goes: the PR host plus `file` or `confluence` for the document. Phase 0 records it and Phase 7 reads it. The poster ignores it |
| `scope.checked` | optional list of short strings, one per build, test run or spec check that ran at `source_head`, each with its result, such as `"529 unit tests passed in :app"`. The poster shows them in the summary as "Checked at" |
| `scope.not_checked` | optional list of the checks that could not run, each with the reason. The poster shows them after the checks that ran |
| `standards_basis` | the loaded pack's block, so the JSON is self-describing when the doc isn't at hand |
| `manifest` | promotion mode only. Omit in feature mode |
| `register_crossref` | only when a register exists. Omit otherwise |
| `genuinely_good` | verified improvements, one line each. Posted in the PR summary under "Good in this delta" |
| `carried_over` | optional list of majors an earlier PR's review left open, each `{id, thread, status, title, evidence}` under the earlier review's ID and thread number, with `evidence` at this head. Posted as the summary's "Carried over from earlier PRs" table, and its `evidence` citations are checked like a finding's |
| `posted` | written by the poster after a live run, and after a run that failed partway: `{host, pr, threads}`, where `threads` maps each finding ID and `summary` to the thread or comment it posted. Leave it in place, because a re-run uses it to find its threads |
| `claims` | the command behind every count, commit SHA and description of a commit's change in the prose (protocol.md §6). See "Per claim" below. `scripts/check_claims.py` re-runs them, and the poster posts nothing while one fails |

Per finding:

| Field | Values / notes |
|---|---|
| `id` | `B1…`/`Q1…`/`M1…`/`N1…`, unique in the file, **stable forever** and never renumbered across re-reviews (protocol.md §10). The poster refuses an ID the PR already uses for a finding with another title |
| `severity` | `blocker` \| `question` \| `major` \| `nit` |
| `file`, `line` | the **causal site**, source-side at the pinned SHA (protocol.md §17) |
| `symptom_sites` | other `file:line` manifestations, or an empty array when none. Posted as the thread's **Also at** line |
| `root_cause` | one sentence naming the mechanism at the causal site. It is posted on the PR as the thread's **Why** line, so write it for the author |
| `merge_base_behaviour` | the verified "the target branch had X" half (protocol.md §1), or an empty string when the finding isn't comparative |
| `standard` | a registry key from the loaded pack (`ARCH-RECS`, `MASVS`, …) |
| `finding`, `pr_comment` | the Evidence paragraph and the PR comment block, verbatim. The JSON carries them so renderers never re-write them |
| `verify_fixed_when` | the fix-verification contract (protocol.md §18), required for B/Q/M and optional for N |
| `status` | `open` \| `fixed` \| `regressed` \| `partial` \| `retracted`, updated by re-reviews, with `file:line` evidence in `finding` history |
| `regraded_to` | optional ID of the finding that now carries what remains of this one, such as `"M9"` on a blocker whose residue is a major. Omit it, or set it to `null`, for every other finding. Keep `status` at `open`, `partial` or `regressed`, whichever the code at the new head shows, and never use `fixed`, because the poster would then tell the author that the criterion was met. The successor is a new finding in this file with its own ID, severity, status and criterion, and it alone counts for the verdict and the vote. When you first re-grade a finding, never name a question that is already on the PR, because a person may have resolved its thread and the poster would take that as the answer. The poster lists this finding as "re-graded as M9" (a nit leaves the list), closes its open thread with a reply that names the successor, and leaves a thread a person resolved alone. It rejects a successor that is not in the file, is `retracted` or leads back to this finding, and an approving verdict while the rest of a blocker is a question that is not `fixed`. Remove the field when the finding itself becomes `fixed` or `retracted` |
| `verification` | `adversarial`: `confirmed`/`weakened`/`inline` (no fan-out ran). `lead_verified`: bool, which must be `true` for every published B/Q/M (protocol.md §6) |
| `debug_only` | `true` only with the confining guard quoted in `finding` (protocol.md §20). Such items are N at most |
| `twin` | paired-repo marker (`"<repo>: B2"`) or `null` |
| `evidence` | optional array of proof the author can check in seconds, for B, Q and M findings only (protocol.md §25, `references/evidence.md`). Omit it, or leave it empty, when nothing was collected |

Per evidence item:

| Field | Values / notes |
|---|---|
| `kind` | `unit_test` \| `render` \| `device_harness` \| `device_live` \| `recording` \| `transcript`, the ladder rung that produced it |
| `path` | the file, relative to the directory that holds `findings.json`, such as `pr-review-evidence/78455-m1-lookup-vs-manual.png`. Never absolute and never containing `..`. Required for every kind except `unit_test` and `transcript`, which may carry only an `excerpt`. Images are PNG, JPEG, GIF or WebP, and every file is at most 5 MB |
| `caption` | one sentence saying what the reader sees, defect first, then the control when the image is a pair |
| `method` | how it was made and what was stubbed, such as "Real screen and view model on an API 36 emulator, repository mocked". Never call a harness or a render a live reproduction |
| `sha` | the commit the evidence was built from: `scope.source_head`, or the new head in a re-review |
| `device` | the emulator, simulator, browser or JVM it ran on, or `null` for a unit test or transcript |
| `excerpt_source` | required with `excerpt`: the saved output file the excerpt was copied from, relative to the directory that holds `findings.json`, such as `pr-review-evidence/78455-m1-junit.xml`. The file must sit inside that directory, symlinks included, and must not be `findings.json` itself or the review document (`pr-review-*.md`). Every non-blank excerpt line, trimmed, must equal a whole trimmed line of this file. Colour codes and a CI log's timestamp prefix are ignored. In an XML report, a file named `.xml` or one that starts with `<`, it may instead equal a line of an attribute value or of the text between 2 tags, with entities decoded, because a JUnit report escapes the failure message and its line breaks. In any other file only a whole line counts. A line of only `…` marks a gap. Redact the saved file first when the excerpt needs redacting. The poster's `--allow-unsourced-excerpts` turns a missing `excerpt_source` into a warning, for a review written before the field existed |
| `excerpt` | optional text of at most 20 lines: the failing assertion, or a redacted request and response, copied verbatim from a saved output file such as the JUnit XML or a log. Trim only whole lines and mark each gap with `…`. Never paraphrase or summarise inside an excerpt, because it renders as a code block and reads as raw output. When a tool cuts the output off, save the full output to a file and read that file before writing the excerpt or any count taken from it |
| `url` | optional link to a copy already hosted elsewhere, such as a Confluence attachment. The poster embeds it in place of uploading `path`, and on GitHub it is the only way an image shows inline |

Per claim:

| Field | Values / notes |
|---|---|
| `text` | the fragment of the prose the claim backs, quoted verbatim from a finding field, a manifest note, `scope.churn_note`, a `carried_over` row's `evidence` or a `genuinely_good` line. A number or SHA in the prose counts as covered only when it sits inside a claim's `text` and the claim's expected output holds it, or its `command` names that SHA. A SHA made only of digits is covered either way, and so is a count of 7 or more digits written without separators |
| `command` | a pipeline of read-only programs, run in the reviewed checkout: `git` (read-only subcommands), `grep`, `wc`, `sort`, `uniq`, `head`, `tail`, `cut`, `tr`, `cat`, `jq` and this skill's `manifest_stats.py`. Name each program, never a path to one, and it must resolve on `PATH` outside the checkout. `manifest_stats.py` is the exception. It may be written with a path or after `python3`, and the skill's own copy runs. Each takes only the options `SPECS`, `GIT_SHORT`, `GIT_LONG` and `GIT_LONG_VALUED` in `check_claims.py` list, plus the numeric forms such as `-5`, `-U0` and `-M90%`. Write each out in full, and give a long git option its value with `=`, because an abbreviated long option or a combined short flag that hides a refused one is refused. A `jq` filter may not load modules. File arguments, git paths included, must resolve inside the checkout and outside its `.git` folder, symlinks included. No redirection, `;`, `&&` or substitution. A stage that fails fails the claim, except `grep` or `git grep` finding no match. It runs without a shell, with a scrubbed environment, a `PATH` that holds no folder of the checkout, a 120-second limit for the whole pipeline and a 16 MB limit on its output |
| `source` | in place of `command`: a saved output file, relative to `findings.json` and inside its directory, for output too slow to re-run, such as a Gradle test report. Never `findings.json` itself |
| `expected` | one string or a list of strings, each of which must appear in the output. A string that starts or ends with a digit must not run into the rest of a longer number or word, so `10` does not match `110`, `10.5`, `1,10` or `ab10f`. In the output of `manifest_stats.py` each string must also start its line, so `commits: 1` does not match the `unticketed non-merge commits: 1` line. Quote the label from its first word |

The `evidence`, `claims` and `regraded_to` fields are additive, so the schema stays `pr-review/v1`. A file without `evidence` is valid, and
an older poster ignores the field and posts the thread without the image. An older poster also
ignores `regraded_to`, so it still counts the re-graded blocker and refuses an approving verdict.

## Rules

- **Parity**: doc ↔ JSON, both directions, checked at Phase 6.
- **Retraction** (protocol.md §22): keep the entry, set `status: "retracted"`, prepend
  `RETRACTED: <why>` to `finding`. A surviving sub-claim becomes a new entry with a new ID.
- **Re-review**: update statuses in place (evidence at the new head), append new findings, update
  `scope` to the new range, set `run: "re-review"`. Never rewrite history. The JSON is the
  record the poster reconciles PR threads against.
- The JSON never contains credentials, tokens, or absolute local paths. Evidence files and
  excerpts carry test data only.
