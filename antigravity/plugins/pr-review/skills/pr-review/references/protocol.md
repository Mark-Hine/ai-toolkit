---
verified: 2026-12-29
sources: house
---

# Review protocol

The rules of engagement. Each one came out of a real review where it earned its place. The "why"
is recorded so the rule survives contact with a case it doesn't obviously fit.

§1 to §12 govern how a review is conducted. §13 to §16 are the grading rules that apply to every
platform pack. §17 to §20 extend the grading rules (root cause, verification criteria, citation
hygiene, debug variants). §21 to §24 govern the verification passes, retractions, severity
negotiation, and CI conduct. §25 governs optional evidence such as screenshots. Never renumber §1 to §16, because they are cross-referenced by number
from SKILL.md and every platform pack. New rules append.

## 1. Delta-only discipline

Review **only** `MERGE_BASE..SOURCE_HEAD`. Never paste baseline findings into a PR review. The
project's standing register already tracks them, where one exists, and repeating them in a PR reads
as blocking the vendor's merge on debt they didn't create. Pre-existing defects appear only when the delta **extends or
entrenches** them (say which), or via the register cross-reference table's verdicts.

The inverse also holds: every "this PR changed X" claim must be verified against the actual
merge-base tree (`git show MERGE_BASE:path`), not memory or the file's current look. Several
findings' whole weight rests on "the previous code did this correctly". If that half is wrong,
the finding collapses publicly.

## 2. The scope statement is not optional

Every review, and every subsequent approval comment, carries the scope statement (template.md "Scope
of this approval"). It is the legal/commercial boundary: approval of a promotion delta must never be
construable as sign-off of the target baseline, acceptance for production, or closure of register
findings. If someone asks to "just approve it", the approval text still names the commit range and
the three exclusions.

## 3. Severity vocabulary

- **B (Blocker)**: fix before merge. Reserved for verified defects in money movement, legal/
  compliance surfaces, security/privacy exposure, destructive UX, or CI integrity (a pipeline that
  cannot fail is a blocker even though no app code is wrong, because it certifies everything else).
- **Q (Question)**: answer before merge. Wire-contract changes needing backend readiness
  confirmation, compliance/product sign-offs, intent checks ("bugfix or accidental flip?"). A Q is
  a gate: unanswered Qs hold approval just as Bs do.
- **M (Major)**: please ticket. Real defects or architecture erosion that shouldn't block the
  merge but must not evaporate. Every M's PR comment names the concrete fix so the ticket writes
  itself.
- **N (Minor/nit)**: hygiene, drive-by observations, process notes.

Escalation is evidence-driven: a suspicion is a Q, a verified mechanism is a B/M. Severity never
rises because the tone is harsh. It rises because the failure is proven.

## 4. Grading posture (default: harsh, standards-cited)

- **Cite the standard per finding**, using the vocabulary of the platform pack you loaded
  (`platforms/android.md`, `platforms/ios.md`, `platforms/spring-boot.md`,
  `platforms/react-nextjs.md`, or `platforms/generic.md`). Where the source grades
  its own advice, as Android's SR/R does, quote that grading rather than inventing one.
- **Where the only authority is community consensus, cap severity.** Some ecosystems publish
  doctrine and some don't. iOS architecture is the standard example. When you can't point at an
  authority, prefer "inconsistent with itself" framing. The same PR, or the same file, already
  does it right elsewhere, so point there. The cap does not apply to security-standard items or to
  verified defects: a bug is a bug regardless of who documented the pattern.
- **Where official guidance exists but the ecosystem has visibly not converged on it, cite it and
  cap severity.** The inverse of the case above, and the signals are concrete: mature,
  actively-maintained libraries shipping the opposite as a first-class API, an unresolved upstream
  issue where the platform declined to settle the question, or the vendor's own text hedging. The
  hedging can be a "strongly recommended" defined as *unless it clashes fundamentally with your approach*, a
  guidance-not-rules disclaimer, or a documented mitigation rejected only for tooling reasons. Grade
  the specific failure modes the guidance describes, not the pattern's existence, and prefer
  "inconsistent with itself" framing. Departing from an exemplar is not a defect.
- **Respect the pack's pragmatism guardrails** (§15). Harsh means rigorous, not dogmatic. Flagging
  absent architectural ceremony as a defect discredits the real findings around it.
- The best finding shape names the correct pattern **already in the same PR** and asks the new
  code to match it. It is unanswerable.

## 5. PR comments are written concisely for senior developers

Each finding's PR comment is one to three sentences: the specific ask first ("Restore the
`when(result)` handling on delete and update…"), then the consequence **only when it is not obvious
from the Evidence paragraph**, stated in product terms (money, a legal record, customer data) rather
than architectural jargon ("as shipped, a failed delete shows success while the debit keeps
running"). Do not walk the failure step-by-step, explain platform concepts, or restate evidence the
Evidence paragraph already carries. The reader is a senior developer, and the Evidence paragraph
holds the mechanism for anyone who wants it. The comment must still work when pasted alone into the
PR. Where a design decision needs explaining rather than correcting, asking the author two or three
direct questions in the comment is legitimate and often the fastest route to a fix. Sarcasm never
is.

## 6. Personal verification (the no-blind-trust rule)

Subagent findings are leads, not findings. Before publishing, the lead reviewer personally
re-verifies **every B, Q, and M**: open the file at the pinned SHA, confirm the line numbers, the
mechanism, and the merge-base half of the claim. This has caught real fabrications. An agent has
cited a file that does not exist in the tree. One grep refuted it and the finding was demoted.
N-level items may ship on agent evidence, but their file:line must at least resolve.

The rule covers mechanical facts too, at every severity. Every count, line number and quoted test
output comes from a command whose full output the lead read, and never from an agent's summary,
an estimate or a line counted by eye. A promotion review once shipped 5 such errors, and a peer
found each in minutes: ticket keys counted from commit subjects when two lived only in a merge
commit's body, a merge count that silently left out the release merges, a file count that folded a
modified file in with added ones, a line range counted off an unnumbered slice, and a test excerpt
paraphrased from output the tool had cut off. None changed a verdict, but each was cheap to
rebut and cost credibility on the findings that were right. A later promotion review repeated the
pattern: a commit described by the wrong change, 11 unticketed commits where there were 10, 15 files
"archived unchanged" where 14 were R100 and one was R099, 36 and 5 baseline entries where a loop
hid 38 and 6, and a bare `:242` in a sentence that named 2 files.

The tooling makes the rule mechanical, and the poster refuses to post while any of it reports an
error:

- `scripts/manifest_stats.py MERGE_BASE SOURCE_HEAD --ticket-key KEY` prints every figure a
  promotion manifest asserts, under fixed labels.
- Every count, commit SHA and description of a commit's change in the prose carries a claim in
  findings.json: the quoted text, the command and the output it expects (references/output.md).
  `scripts/check_claims.py` re-runs each command and fails a claim whose output lacks its expected
  value. It warns about a number or SHA that no claim covers, and about a claim that counts lines
  where the records may sit in a loop.
- Every evidence excerpt names its saved output in `excerpt_source`, and `check_claims.py` fails a
  non-blank excerpt line that is not a whole line of that file, apart from gap lines and XML report
  values (output.md).
- `scripts/check_citations.py` checks each cited file and line at the pinned SHA. It fails a bare
  `:N` in a sentence that names more than one file, and warns when a cited line holds none of the
  identifiers the sentence quotes.

## 7. Churn honesty

When the delta is dominated by mechanical churn (formatting sweeps, regenerated localization
files), raw diff presence proves nothing. Establish the churn share up front, because a delta can be
overwhelmingly a formatter sweep plus regenerated files, with only a handful of real net-new lines
hiding in it. State it in the scope section, and verify every "delta-added" claim with a
whitespace-insensitive diff
(`git diff -w`) or a merge-base grep. A "new" line that merely moved is a retracted finding
waiting to happen.

## 8. Ref quirks and pinning

- Pin `SOURCE_HEAD` at Phase 0. All published line numbers are source-side at that SHA. If the head
  moves mid-review, decide: re-pin and re-verify, or deliver the document against the old pin and
  note it. The poster refuses to post it to the PR.
- **When a ref name doesn't resolve**, don't guess and don't silently review a different range.
  Ref-name conflicts (a tag and a branch sharing a name, a stale remote-tracking entry) do happen
  in real clones. Resolve the endpoint from the raw SHA instead (`git ls-remote` or
  `git rev-parse`), and record the workaround in the review's scope section so the reader
  can reproduce your range exactly.
- **Quote refs in shell commands.** Write `git show "${SHA}:${path}"` with braces, because zsh
  reads `$S:a`, `$S:h` and `$S:t` as path modifiers and silently shows the wrong object. Count
  matches with `git grep -c <pattern> <sha> -- '<glob>'` instead of looping over `git ls-tree`
  output, which splits paths that contain spaces.

## 9. Mode detection

Promotion mode when **both** endpoints are environment branches, using the set detected for this
repo at Phase 0 rather than an assumed vocabulary. Candidates worth recognising: `dev`, `develop`,
`sit`, `qa`, `test`, `uat`, `stage`/`staging`, `preprod`, `prod`/`production`, `main`/`master`, and
`release/*`. Many teams suffix these by region, brand, or tenant (`dev-eu`, `uatAcme`). Treat a
suffixed branch as its base environment. Promotion mode enables the manifest section and the full
scoping statement. Everything else, such as feature branches, a trunk→environment merge or PR-by-number, is
feature mode: same findings machinery, simple scope line, no manifest section.

When detection is ambiguous, say what you inferred and ask before asserting promotion mode, because the
scoping statement it produces is a commercial artefact and shouldn't appear by accident.

## 10. Re-review mode

Triggered when a prior review deliverable exists for this PR and the head moved. Order of work:

1. **Blockers first.** Re-verify every prior B at the new head before reading anything new,
   because "all blockers open" is the single most important sentence of a re-review.
2. **Then every other open finding.** Re-verify each open Q and M against its `verify_fixed_when`
   criterion (§18). Every status, whether `fixed`, `open`, `regressed` or `partial`, cites
   `file:line` evidence at the new head. A status without evidence is a claim, not a verification.
3. Review only the added range (`OLD_HEAD..NEW_HEAD`) for new findings. Verify claimed fixes in
   the added range actually fix (and don't regress a neighbouring path).
4. **Ask which framing** before writing: an **addendum** (the Re-review section of template.md,
   prior IDs stable, new findings take next free IDs) or a **fresh rewrite** (whole document
   regenerated at the new head, no re-review language, requested when the review's audience
   shouldn't see the history). Both have been wanted at different times. Don't guess. In CI mode
   (§24) don't ask. Default to the addendum plus thread updates.
5. Never renumber existing finding IDs, because they may already be quoted in PR comments and tickets.
   Keep a posted finding's title too, because the poster compares it before it updates the thread. A
   new finding takes the next free number, also in a fresh review of a PR that has comments already.

## 11. Register cross-reference discipline

Where the project keeps a standing quality/assessment register, a CSV or table of known findings
typically produced by an audit or assessment, it is the cross-reference key, not a source of
review findings. If the repo has no such register, skip the section and say so. Don't invent one.
Verdict vocabulary: **Worsens** / **Partially addressed** /
**Unchanged** / **Exposure widened** / **Mixed**, each with an evidence pointer. Only findings
the delta touches get rows. The table's framing sentence ("all other register findings remain
open and unaffected") is part of the scope boundary, so keep it.

## 12. Output hygiene

- Deliverables: `findings.json` (the canonical output, see `references/output.md`) and the
  markdown document rendered from it, side by side. Names: `pr-review-<source>-to-<target>-YYYY-MM-DD.{json,md}`
  (promotion) or `pr-review-<branch-or-PR#>-YYYY-MM-DD.{json,md}` (feature). CI runs write
  them to the artifact staging directory.
- **Local runs write to one folder per review**, `.local/pr-reviews/<YYYY-MM-DD>-pr-<number>-<slug>/`,
  `<YYYY-MM-DD>-<branch>/` when there is no PR number, or `<YYYY-MM-DD>-<source>-to-<target>/` for a
  promotion. The slug is 2 to 5 words on what the PR does. Replace the slashes in a branch name with
  hyphens, in the folder name and in the file names. The JSON, the document,
  `pr-review-evidence/` and every other file about the review go in it. The document gets pasted into
  the PR, not committed.
  - Use the main checkout's `.local/`, even from a linked worktree, because removing a worktree
    deletes its ignored files. When `git rev-parse --path-format=absolute --git-common-dir` ends
    in `/.git`, the main checkout is its parent. Otherwise, as in a submodule or a bare clone, use
    `git rev-parse --show-toplevel`.
  - Run `git check-ignore -q .local/x` there first. If git does not ignore the folder, add `.local/`
    to `info/exclude` in that common directory, not to the project's `.gitignore`.
  - A re-review writes to the folder of the review it follows. When that review sits at the repo
    root, stay there, so its evidence paths still resolve.
  - A location the user or the project instructions name wins over this one.
- **Local mode:** nothing is posted to the PR or sent anywhere unless the user asks. When they
  ask, post through a route in `references/posting.md`, dry-run first, and cast no vote unless
  the user asks for one.
- **CI mode (§24):** the pipeline posts `findings.json` via the shipped poster
  (`scripts/post_review.py`, for Azure DevOps or GitHub). That posting is authorized by the
  pipeline's own configuration, not by this skill deciding to.
- If the working tree carries modifications you didn't make, say so and review against
  `origin/<source>`, never the tree.

## 13. Volatile facts are looked up, never recalled

Platform facts move faster than any document that describes them: API deprecations, store
submission gates and their effective dates, "the current recommended library" for storage or
crypto, whether a given attestation service still exists. The platform packs deliberately point at
this rule instead of asserting such facts, because a confidently wrong deprecation claim in a
review is worse than no claim, because it burns the credibility of the findings around it.

So: before a finding depends on one of these, look it up and cite what you found with its date. If
you can't verify it in the moment, downgrade the claim to a question for the author rather than
stating it.

This rule covers volatile facts only. The standards the packs grade against are anchored instead:
[`source-anchors.md`](source-anchors.md) pins each cited key to the sentence it rests on, confirmed
against the live page by a maintenance tool. Do not fetch a standards page to grade a finding. When
a citation is disputed, quote its anchor, and treat a source marked `none (offline)` as unconfirmed.

## 14. `Unverified` is a valid grade, and "method, not vibes"

Static reading cannot settle everything. A claim that would need a device trace, a profiler run, a
screen-reader pass, or a load test to confirm is labelled **Unverified**, together with the exact
run that would confirm it. That is a useful review output: it hands the team a reproducible next
step instead of an argument.

The corollary is that performance and rendering claims need an artefact, not an intuition. "This
will cause extra recomposition / re-renders / allocations" is unverified unless you can point at
compiler metrics, a profiler capture, or a quoted parameter that provably breaks the mechanism.
Reviewers who assert performance from reading alone are usually wrong, and are always
unfalsifiable.

## 15. Pragmatism guardrails

Harshness has to be aimed at defects, not at architectural taste, or the vendor learns to discount
the whole document. Two framings keep it aimed:

- **Flag the absence of discipline, not the absence of ceremony.** Missing layering, no clear owner
  for a piece of state, and no seam where tests need one are findings. A missing use-case
  layer, no repository interface per data source, or the team's choice among competing patterns is
  not, when the codebase applies its choice consistently.
- **Flag inconsistency within this codebase.** Where a paradigm debate is unresolved in
  the wider community, the reviewable question is whether this repo contradicts itself. One
  feature doing it two ways is a finding. The repo differing from your preference is not.

Each platform pack names the specific ceremonies not to flag for that ecosystem.

## 16. Main-safety belongs to the data layer

Whichever type performs blocking work owns moving it off the critical thread, so callers don't have
to know. Presentation-layer code should be able to call any data-layer function without arranging
its own thread hop. A hop appearing in a view model or controller is a signal that main-safety
leaked upward. Grade it as a style issue rather than a bug unless it demonstrably blocks the UI
thread. Each pack expresses this in its own idiom (dispatchers and `withContext`, actors and
`async`, executors and thread pools).

## 17. Root cause, not symptom

A finding is anchored at the **causal site**, the line where the mechanism lives, with other
manifestations listed as symptom sites inside the same finding, not raised as separate findings.
The test: *if the PR comment's exact ask is done, does the defect class die, or just this
instance?* If only the instance dies, the finding is aimed at a symptom and needs re-anchoring.
The PR comment always asks for the root-cause fix. Symptom-level patches are what the finding
exists to prevent.

Why it earned its place: a drafted ticket was once built on an unreachable "runtime switch"
symptom and had to be rewritten from scratch. A register finding blamed a manager class when the
mechanism was actually dozens of top-level values frozen at class-load. The wrong causal claim
changed both the fix and the effort estimate. Both the adversarial pass (§21) and the lead's
personal verification (§6) explicitly challenge the causal claim, not just the evidence.

## 18. Verification criteria are part of the finding

Every B, Q, and M ships a `verify_fixed_when` criterion. It is the observable that proves the defect's
absence, stated when the finding is verified (you just proved the defect exists, so state what would
prove it gone). It must be mechanical wherever possible: a command to run, a `file:line`
expectation, or a named test that must pass. "The code is cleaner" is not a criterion. For a Q,
the criterion is the answer or evidence that closes it (e.g. "backend confirms the v2 endpoint is
deployed to the target environment"). For an N it is optional.

The criterion is a contract three parties share: the assignee knows when they are done, the
re-review (§10) checks each open finding against it with `file:line` evidence at the new head, and
the CI poster carries it into the PR thread verbatim so the conversation happens against the same
test. Where a criterion cannot be checked statically, it states the exact run that would check it.
The rule is the same discipline §14 applies to claims, extended to fixes.

## 19. SHA ancestry before citation

Never cite a commit, branch tip, or "fixed in `<sha>`" without confirming the SHA is still
reachable from the ref you're publishing against: `git merge-base --is-ancestor <sha> <ref>`.
Histories get amended and rebased, and a dead reference fails silently. The reader clicks
through to nothing, or worse, to a different tree than the one reviewed. Branch names and SHAs
are re-derived at use time, never recalled from earlier in the session or from notes. This rule
exists because recalled SHAs have gone orphaned mid-review more than once.

`python3 scripts/check_ancestry.py --ref <ref> --file <review.md>` runs this check for every backticked
SHA in a review document, or pass the SHAs as arguments. It exits 1 when any SHA is off-branch
(reachable only from another ref), orphaned (reachable from no ref) or missing.

## 20. Debug-variant exclusion

A defect confined to debug builds, and **verifiably** absent from every release variant, is not
flagged at B/Q/M. Quote the guard that confines it (the build-type or flavor conditional, the
debug-only source set, the release config that strips it). At most it becomes an N noting the
verification. The verification is mandatory: "probably debug-only" is not an exclusion, it is an
unverified claim, and an unverified claim about a security-sensitive surface is a Q for the
author.

## 21. The adversarial pass

Between fan-out and the lead's personal verification, adversarial agents try to **refute** every
lead, as a second opinion whose job is to disagree. Each agent checks, per lead: the cited file and
line exist at the pinned SHA, the merge-base half of the claim is true (`git show
MERGE_BASE:path`), the finding is anchored at the root cause rather than a symptom (§17), and it
isn't debug-only (§20). Where a runnable command settles the question, such as a compile, a test or
a grep, the agent runs the command rather than reading harder. Verdicts: **CONFIRMED** / **REFUTED** (with the
counter-evidence) / **WEAKENED** (survives but at lower severity or narrower scope).

Two rules keep the pass honest:

- **Batch and assert completeness.** Leads go to agents in batches (about eight per agent), and
  every agent's final line asserts "N of N verified". A batch that cannot make that assertion is
  re-dispatched. A truncated pass that silently verified a fraction of its leads has happened,
  and it is worse than no pass because it launders the unverified remainder.
- **Refutations are recorded, not deleted.** A REFUTED lead is dropped from the findings table,
  but the refutation (claim + counter-evidence) is kept in the run's notes, because a refutation is
  review output, and the lens that produced the lead may produce its siblings.

## 22. Retractions are visible

When a published finding turns out to be wrong, it is retracted in place. The ID is kept, the
status becomes `retracted`, and a correction note says what was wrong and why. Never a silent
edit or deletion: anyone who read the earlier version must be able to see what changed. If part
of the retracted finding survives (a real sub-defect inside a wrong framing), the surviving claim
gets its **own new ID** rather than living inside the retraction, because a confirmed defect must not be
buried in a retracted one.

## 23. Severity is negotiable with the human

In local mode, echo the grades with the findings summary, because severity is the reviewer's proposal,
not a verdict. The human may re-grade (up or down), and the register records the final call. Where a
grade is arguable, say so in one line ("this is the severity call I'd defend but
concede is arguable") rather than presenting it as settled. In CI mode the echo is skipped.
Re-grades arrive as configuration or as an instruction to the next run, never as a mid-run
conversation.

## 24. CI conduct

When the review runs headless in a pipeline (CI mode, detected at Phase 0), there is no one to
ask, so every ask in the phases resolves to its safe default:

- Ambiguous promotion detection ⇒ **feature mode**. The full scoping statement is a commercial
  artefact and must never appear by accident (§9). A pipeline that wants promotion mode states it
  in configuration.
- Re-review framing ⇒ **addendum** plus thread updates (§10).
- Severity echo-back ⇒ skipped (§23).
- Missing register, ticket key, or paired repo ⇒ skip those sections silently.
- A wrong inference costs a review run, not a conversation, so CI mode also **records every
  inference it made** in the JSON's scope block, where the pipeline log makes it auditable.

Posting: CI mode is the one context where output leaves the machine without the user asking.
`findings.json` is posted to the PR by the shipped adapter under the pipeline's own credentials and
configuration (`references/ci.md`). The skill itself still never posts. The pipeline does.

## 25. Evidence is optional and states its method

A Blocker, Question or Major whose defect shows on screen may ship with a screenshot, a render or a
short recording that the author can check in seconds. A backend defect may ship with a failing test
or a redacted request and response transcript. Evidence shows a defect that §6 already verified.
It never stands in for that verification, and a finding without evidence loses nothing. The
method, ladder, budget and storage rules are in [`evidence.md`](evidence.md).

Four rules keep it honest:

- **Visible defects only.** Each B, Q and M draft says whether a screenshot helps, and says why
  not when the defect has nothing visible. Nits never get evidence.
- **The caption names the method.** A harness or a render is never presented as a live
  reproduction. The caption says what was real and what was stubbed, such as "real screen and view
  model on an API 36 emulator, repository mocked".
- **A budget, then `Unverified`.** When the per-finding budget runs out, the finding ships without
  evidence. Any part of its claim that only a render could settle is graded Unverified with the run
  that would confirm it (§14).
- **Test data and a scratch worktree.** No customer data, card numbers or tokens appear in any
  image or transcript, and a secure-window flag is never removed to capture a screen. Harness code
  lives in a scratch worktree, is never committed to the reviewed repo, and is removed with any
  installed test build when the evidence is captured.

Why it earned its place: a screenshot of the defect beside its control settled a disputed "done"
ticket in one exchange, after `file:line` references had not. Device journeys through the live app
needed a new test account, a one-time code and backend data that triggered the defect, so the
harness rungs exist to show the real screen without them.
