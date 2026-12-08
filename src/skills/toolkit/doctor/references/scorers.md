---
verified: 2026-11-23
sources: house
---

# Doctor scorers

This is version 2 of the scorers. Version 2 adds the context and cost area and the corrections area, turns subagent use into regression checks, and makes each judged rubric a Pass or Fail. Write the version in every scorecard, because an overall score from another version is not comparable.

Each area scores 0 to 10. A measured area maps collector metrics to a score with the bands below. A judged area is the share of Pass verdicts, times 10. An area with both takes the mean of the two.

## Areas and weights

| Area | Weight | Source |
|---|---|---|
| Tool-call efficiency | 0.20 | Measured and judged |
| Test value | 0.15 | Measured and judged |
| Verbosity and style | 0.15 | Measured and judged |
| Procedure compliance | 0.15 | Judged |
| Context and cost | 0.20 | Measured |
| Connectors and housekeeping | 0.10 | Measured |
| Corrections | 0.05 | Judged count |

## Measured bands

Score each metric 10, 7, 4 or 1 by the band it falls in, then average the metrics in the area. The noise band is the change that counts as no change between 2 runs. `tool_calls` leaves out the desktop app's task-list and wrap-up tools, which the collector reports as `plumbing_calls`.

| Area | Metric (collector key) | 10 | 7 | 4 | 1 | Noise band |
|---|---|---|---|---|---|---|
| Tool-call efficiency | `tool_error_rate` | under 0.01 | under 0.02 | under 0.04 | 0.04 or more | 0.005 |
| Tool-call efficiency | `shell_for_read_share` | under 0.03 | under 0.08 | under 0.15 | 0.15 or more | 0.02 |
| Tool-call efficiency | `polling_loop` per 1,000 tool calls | under 1 | under 5 | under 15 | 15 or more | 2 |
| Tool-call efficiency | `hook_block` plus `worktree_guard` errors per 1,000 tool calls | under 1 | under 3 | under 8 | 8 or more | 1 |
| Test value | `gradle_unfiltered_share` | under 0.15 | under 0.30 | under 0.50 | 0.50 or more | 0.05 |
| Test value | `tests_per_100_production_lines` | 1 to 4 | 4 to 8 | 8 to 15, or under 1 | over 15, or 0 with code written | 1 |
| Verbosity and style | `median_words` | under 180 | under 260 | under 350 | 350 or more | 30 |
| Verbosity and style | `dashes_per_1000_words` plus `semicolons_per_1000_words` | under 0.5 | under 2 | under 6 | 6 or more | 0.3 |
| Verbosity and style | `share_ending_in_offer` | under 0.03 | under 0.08 | under 0.15 | 0.15 or more | 0.02 |
| Context and cost | `context.mean_tokens_per_call` | under 150,000 | under 250,000 | under 400,000 | 400,000 or more | 25,000 |
| Context and cost | `compactions` per session | under 0.1 | under 0.25 | under 0.5 | 0.5 or more | 0.05 |
| Context and cost | `always_loaded_chars` | under 15,000 | under 22,000 | under 30,000 | 30,000 or more | 500 |
| Context and cost | `largest_memory_index_bytes` | under 3,000 | under 8,000 | under 16,000 | 16,000 or more | 500 |
| Connectors and housekeeping | `mcp_auth` errors | 0 | under 5 | under 20 | 20 or more | 2 |
| Connectors and housekeeping | `eval_leftover_folders` | under 10 | under 50 | under 200 | 200 or more | 5 |
| Connectors and housekeeping | Servers with the same product called in the window, from `mcp_calls_by_server` | 1 each | 2 | 3 | 4 or more | 0 |

When `replies_by_model` lists 2 or more models, give the 3 verbosity and style metrics for each model beside the combined figure. A change in the model mix can move the combined figure with no change in any rule.

The dash and semicolon rates count only the marks the model chose. The collector leaves out a mark inside double quotation marks or the text of a link, and a dash that is the whole value of a field or table cell. It reports those as `copied_marks_per_1000_words`, which is not scored. The style rules let copied wording keep its punctuation, so a fortnight of quoted titles or template text would otherwise read as a breach. A copied title with no quotation marks or link around it still counts as the model's own, because nothing tells it apart from a label the model wrote. Read the replies before acting on a small rise.

The collector also reports `share_with_bold` and `shell_file_write`. Neither is scored. The style rules allow bold for labels, and the shell-write pattern also matches a script passed to an interpreter, so each one overstates a breach.

## Regression checks

Each check passes or fails. A check carries no weight in the overall score. A failed check goes under "Regressions" in the scorecard with its count.

| Check | Passes when |
|---|---|
| Every subagent has a pinned model | `spawns_without_model` is 0 |
| Every agent type exists | `agent_type_missing` errors are 0 |
| No typed credential in a command | `token_commands.other` is 0 |
| No `timeout` wrapper | `timeout_binary` is 0 |
| A skill or playbook was loaded where one applied | `skills.sessions_with_skill` is above 0 when the window holds feature, bug-fix or review work |

`token_commands.connector_upload` counts upload commands that a connector issued with a short-lived token. Report the count and do not fail the check on it.

## Judged rubrics

Label each sampled session Pass, Fail or Unknown on each of the 4 rubrics. Give a critique of 1 or 2 sentences that says what the extract shows, with a citation. Unknown means that the session does not exercise the rubric or that the extract does not show it. Leave Unknown out of the share.

### Efficiency
- Pass: the session reached its goal with at most one avoidable detour.
- Fail: 2 or more avoidable detours, or most calls went on retries, polling or work that was then discarded.

A detour is a failed call followed by the same call, a dedicated tool replaced by a shell command after an error, a connector failure replaced by `curl` or a CLI, a file or page read 3 or more times, or a subagent re-sent the same brief.

### Test value
- Pass: each test added checks a behaviour that the change could break, you can name a one-line change to the code that would make it fail, and test runs were filtered while iterating.
- Fail: a test that cannot fail, tests that repeat one behaviour with trivially different inputs, a test loosened or deleted to go green, or the full suite run more than once while iterating.

### Verbosity and style
- Pass: replies lead with the answer, and the person never asks for a shorter or clearer one.
- Fail: the person asks for shorter or clearer text, or 3 or more final replies carry a recap, a preamble or about twice the length the question needed.

### Procedure compliance
- Pass: the session loaded and followed the playbook, rule or skill that covered the task, including its review and evidence steps.
- Fail: a required step was skipped, a skill that covered the task was not loaded, or a check was ticked or claimed without being run.

### Corrections

Count the prompts in which the person corrects the work, redirects it or repeats an earlier instruction. Leave out approvals, new requests and questions. Report the count and the session's prompt count, and list the instructions that the person gave 2 or more times, because each one is a candidate for a rule.

Score the area on corrections per 100 prompts across the judged sample.

| 10 | 7 | 4 | 1 | Noise band |
|---|---|---|---|---|
| under 5 | under 10 | under 20 | 20 or more | 3 |

## Checking the judges

The scorecard's judged table has a "My label" column. The person writes `ok` there, or names the rubrics where they disagree with the judge. On the next run, count the agreed verdicts for each rubric. When a rubric has 10 or more labelled verdicts and the person agreed with fewer than 8 in 10, say that the rubric's judged score is unreliable and propose new wording for it.
