---
verified: 2026-11-13
sources: inline
---

# Spec-driven feature work

Follow this path when the task names a spec folder that holds `requirements.md`, `design.md` and `tasks.md`, such as "implement T3 from `docs/specs/<feature>/tasks.md`". The spec is the source of truth. It replaces the feature playbook's intake, discovery and plan steps, and it changes how the tests, review, commit and report steps run. The playbook's other steps run as written.

When the repo has a spec README, usually `docs/specs/README.md`, read it first. Its conventions win over this file.

## Sessions

- Run one task group, or one round of review feedback, in each session. A conversation re-reads its whole history on every model call, so each task kept in it adds to the cost of every later call and to what a compaction can lose.
- End the session by writing a handoff to the notes file the repo names, or to `tasks.md` under the task group when it names none. Give the branch, what is done with its evidence, what is open, each decision made with who made it, and the next step.
- Start the next session from that handoff and the 3 spec documents. Do not carry the old conversation forward.

## Intake

- Read `requirements.md`, `design.md` and `tasks.md` in full. Then read the named task group, its "Done when" checks, the criteria and design sections it lists, and its rows in the traceability table.
- Quote the criterion IDs the task group delivers, such as R3.1 to R3.8. They are the acceptance criteria. Do not fetch criteria from Jira, because in a spec repo the ticket carries none.
- Take the branch name, the base branch, the pull request target and the commit format from `tasks.md` when it names them. Otherwise use the playbook's branch convention.
- Stop and ask when the task group depends on unfinished work, or when a criterion it lists carries `[NEEDS CLARIFICATION]`. Never settle an open question in code.

## Discovery and plan

Skip the playbook's discovery and plan steps, and do not ask for plan approval. `design.md` already names the files, the decisions and the patterns to follow, and `tasks.md` orders the work.

- Read each file the design cites before editing it, and check that its `file:line` references still match. When the code has moved, follow the code and record the drift for the spec change below.
- Search the codebase only for something the design leaves out, and only for that thing.
- When a criterion says "as today", or changes a rule that the app already has, read what the current code does on this platform and on the sibling platform before building. Record a difference that predates the work in the spec, and keep this platform's rule unless the spec says to align.
- When the task changes UI, still capture the touched screens and label them `before`, as the discovery step asks.

## Tests first

- Write the tests the task group lists before the code. Run them, watch them fail for the expected reason, and quote the failing summary.
- Name each test after the behaviour, and put the criterion ID in the test name or in a comment beside it, as `tasks.md` asks.
- For each test, name the one-line change to the code that would make it fail. A test that stays green when 2 values are swapped or a branch is removed proves nothing, so fix the test before relying on it.
- Write the code until the tests pass. Then run every "Done when" check the task group lists and quote each command and its result.

## UI tasks

- Before reporting a UI task as done, compare each touched screen with the design frame the task names and with the closest existing screen, at the default font size and at 200%. List each difference. Fix it, or record it as accepted with who accepted it.
- Use the styles, colours and components the app already has. Add a new one only when the spec names it.

## Keep the spec current

- Tick a box only when its check ran on this branch. Record the evidence where the spec README says, usually the pull request description: the build, the device and what was observed. A box ticked by a decision and not by a check says who decided and why. Leave a box unticked when its check did not run, and say why.
- When a decision changes behaviour, change `requirements.md` first, then `design.md`, `tasks.md` and the ticket, in the same pull request. `requirements.md` is the master that QA and the other platform read, so a rule that lives only in the design or the code is a defect.
- When the code proves a requirement, the design or a task wrong, change the spec in the same branch and report the change. Keep criterion IDs stable, and strike through a removed criterion instead of renumbering. A branch never leaves the code and the spec disagreeing.

## Review

Run one review for each task group, on the final diff, after the "Done when" checks have passed. Review again only when the code changes after that review.

Brief the kit's reviewer agent with the criterion IDs the task group delivers and the paths of the 3 spec documents, as well as the diff range. Ask it to grade each criterion as met or missing, to check that any spec change matches the code, and to check that each ticked box has recorded evidence. Then confirm and fix findings as the playbook's review step says.

## Commit, pull request and Jira

- Use the commit format and the pull request target from `tasks.md`.
- List the criteria the pull request delivers in its description, such as "Delivers R3.1 to R3.8", with the "Done when" results, and name any spec change.
- Leave spec links and criterion IDs out of Jira comments and fields, unless the repo's spec README says otherwise.

## Report

Add these to the playbook's report:

- each criterion delivered, with the test or check that proves it
- the boxes ticked, and any left open with the reason
- each spec change and the code that proved the spec wrong
- the handoff written for the next session
