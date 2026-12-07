---
name: doctor
description: "Scores recent Claude Code sessions and the global setup for wasted tool calls, test value, verbosity, procedure compliance, context and cost, then writes a dated scorecard with the change since the last run and proposed diffs. Run it from the ai-toolkit checkout every fortnight or after a change to the rules. Never runs on its own."
argument-hint: "[days, default 14]"
disable-model-invocation: true
---

# Toolkit doctor: $ARGUMENTS

Measure how the last fortnight of sessions went, score it, compare it with the last scorecard and propose fixes. Apply nothing. The scorecard and its proposed diffs are the deliverable.

Transcripts and every report stay on this machine, under `~/.claude/health/`. Never upload a transcript or an excerpt of one, and never write a scorecard, a data file or the backlog into the repository, because this repository is public and the reports describe real work sessions.

## Preconditions
1. The working directory is the ai-toolkit checkout (`.claude-plugin/marketplace.json` has `"name": "ai-toolkit"`).
2. Take today's date from `date -u +%F`, never from memory. The window is the argument in days, or 14 when none is given.
3. Run one plain command per call, with no `cd`, chaining, pipes or redirection. A plain command can match a permission rule, so a scheduled run does not stop to ask.

## Procedure
1. **Collect.** Run `python3 tools/doctor.py --days <window> --out ~/.claude/health/data/<date>.json`. When a file for that date exists, add a `-run<n>` suffix to the data file and the scorecard so that neither overwrites the earlier run. If `sessions` is 0, report that there is nothing to score and stop.
2. **Compare.** Read the newest earlier file in `~/.claude/health/data/`. When its `schema_version` differs from this run's, the 2 files do not count the same things. Recount that window with `python3 tools/doctor.py --days <its window> --until <its date> --out ~/.claude/health/data/<its date>-recount.json` and compare against the recount. For every metric in `references/scorers.md`, compute the change. A metric that moved more than its noise band in the wrong direction is a regression.
3. **Sample.** Pick up to 12 sessions from `session_list`: the 4 with the most tool errors, the 4 with the most tool calls and the 4 whose IDs sort first among the rest. For each one, run `python3 tools/doctor.py --digest <file> --out <scratch>/digests/<session>`, where `<scratch>` is this session's scratchpad or temporary directory. A digest holds transcript text, so it stays out of `~/.claude/health/`.
4. **Judge.** Send the digests to `sonnet` subagents, 4 sessions each, with the "Judged rubrics" section of `references/scorers.md`. Each judge reads `prompts.md` and `timeline.md` in full. It opens raw events with `python3 tools/doctor.py --show <file> --line <n> --count <k>` only where a verdict depends on them. It returns one row per session: Pass, Fail or Unknown on each rubric with a critique of 1 or 2 sentences and a citation, plus the count of correcting prompts. It edits nothing and quotes no more than 1 short line per citation. Re-open every citation behind a Fail before it enters the scorecard, and change the verdict to Unknown when the citation does not show the claim. When the last scorecard has entries in its "My label" column, count how many verdicts the person agreed with for each rubric.
5. **Score.** Compute each area score and run each regression check with the formulas in `references/scorers.md`. The overall score is the weighted mean of the areas. When the last scorecard used another scorers version, restate its scores under this version from its data file and mark the judged halves "not comparable".
6. **Find causes.** For each regression, each failed check and each area below 6, rule out 3 causes before naming a rule. A new entry in `claude_code_versions` may have changed a default, so read its changelog entry. `replies_by_model` may show that the model mix changed. `concentration` may show that one session holds half or more of a count, and then you give the rate with and without that session. Then name the rule, skill, hook, memory or setting that most likely caused the change, with the path. Say "cause unknown" when the evidence does not point at one.
7. **Write.** Copy `references/scorecard-template.md` to `~/.claude/health/<date>.md` and fill it. Start with "Decisions due": every line still open under "Open decisions" in `~/.claude/health/backlog.md`, and every change an earlier scorecard proposed that is neither applied nor declined, each with its age in days. Then give the scorecard table with the change since the last run, the top 3 findings and a "Proposed changes" section with one unified diff per source file under `src/`, `shared/` or the home settings. Move anything minor to the backlog, and strike through a backlog line that the numbers show is fixed. Do not apply any diff. Under "Rules for the next audit", list the `file:line` of each rule that this run shows is routinely broken or has no measured effect, with the metric that shows it. The audit skill reads that list and reviews those rules against their sources.
8. **Report.** Give the overall score, the decisions due, the 3 findings, the regressions and the scorecard path. Ask which proposed changes to apply.

## Rules of the doctor
- Count with the collector. A number that the collector or a quoted command did not produce is Unverified.
- A proposed change must trace to a regression, a failed check or a judged Fail in this run. General good practice is not a reason.
- One fortnight is a small sample, and 12 judged sessions show direction only. Call a change a trend only when 2 runs in a row move the same way.
- When an experiment is running, such as a hook turned off, name it in the scorecard and compare only the metrics it could move, split by model.
- The reports name real projects and sessions. Keep them out of the repository, pull requests and any external service. A proposed diff that goes into a pull request carries the rule change and its metric, never a session ID or a project name.
