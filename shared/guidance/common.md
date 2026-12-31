---
verified: 2026-12-29
sources: house
---

# Shared personal defaults

## Git

- Follow the repository's documented Git contribution, branch naming and commit message conventions. When these are absent, use the defaults below.
- Use Conventional Commits with the ticket as scope when available, such as `fix(PROJ-123): handle expired sessions`. Use a lowercase imperative subject of at most 72 characters. Add a short body only when needed to explain what changed and why. Keep the body to at most 3 short lines, with no file list and no restating of the diff.
- Keep each commit to one logical change. Stage only the intended files or hunks, inspect the staged diff and exclude unrelated changes, secrets and unintended generated files. Run checks appropriate to the change before committing and report any failed or unavailable checks.
- Name branches `<type>/<TICKET>-<slug>`, where `<type>` is the Conventional Commits type of the main change (`feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `build`, `ci`), for example `feat/MBS-123-barcode-validation`. Without a ticket use `<type>/<slug>`. Branch from the default branch.
- Before committing, check the current branch. If it is `develop`, `main`, `master`, `release/*` or another branch protected by the project, create and switch to a suitably named feature or task branch before committing. Never commit directly to `main` or `master`.
- Find the default branch in this order. The project instructions file, then `git symbolic-ref --short refs/remotes/origin/HEAD` with `origin/` removed, then `machine.md`. Otherwise ask.
- Push with an explicit remote and branch, as in `git push origin <branch>:<branch>`. The guard hook rejects a bare `git push`.
- Commit and push only when asked. Never push directly to a protected branch. Do not amend commits, rewrite history or force-push without explicit authorization.
- Do not add AI attribution, a generated-by footer or a Co-Authored-By trailer.

## Work

- Before changing multiple files or dependency versions, state a concise implementation plan. Proceed with work already authorized by the user. Use plan mode when the user wants a planning-only session. Small clear fixes need no separate plan.
- Keep diffs focused. Avoid unrelated refactors, renames and reformatting.
- Edit ticket, wiki and pull request text in place, and state only the current decision. Add a comment or a history note only when asked.
- Before saying that something is missing, or asking for it, search the git history, the README, linked tickets and the sibling platform's repository. Before giving me the cause of a defect or incident that the code alone does not prove, search the tickets for the symptom too.
- Keep large payloads out of the main thread. Read a wiki page, a design file or a set of screenshots through a subagent, or save it to a file and search the file.
- Put files you produce for me that the project does not track, such as reviews, evidence, screenshots, drafts and notes, in `.local/<work>/` at the root of the main checkout, never loose in the project root or in `.local/` itself. If `git check-ignore -q .local/x` fails there, first add `.local/` to `info/exclude` in the directory that `git rev-parse --git-common-dir` prints. Outside a git repository, skip that check. Use the main checkout even from a linked worktree, because removing a worktree deletes its ignored files. Project deliverables such as `docs/` and `assessment/` keep their own place, throwaway files go in the scratchpad, and a location that I, the project or a skill names wins.
- Name `<work>` after the feature, stream, investigation or topic in plain lowercase words, such as `checkout` or `push-notifications`. Put the ticket key on the end when one ticket is the whole job, as in `login-speed-PROJ-123`. List `.local/` first and reuse the work folder that already matches. Inside a work folder, use `evidence/`, `drafts/` and `notes/` once it holds more than about 5 files. Start the name of a test run, report or other dated record with `<YYYY-MM-DD>-`, whether it is a file or a folder. A work folder has no date.
- The top of `.local/` also holds 4 folders that are not work folders. `pr-reviews/` and `design/` each hold one `<YYYY-MM-DD>-<subject>/` folder per review or piece of design work, because skills write there. `_agent/` holds agent state such as the orchestrator ledger. `_test-data/` holds test logins and other test-only data that I add myself. Read a value from it by name, never print it and never write a credential there. A top-level `evidence/` or `notes/` folder is from an older layout, so add nothing to it and move it only when asked.
- Model domain choices and related state explicitly when doing so protects an invariant. Keep text conversion at external boundaries and preserve public compatibility during refactors. Use existing verification tools and focused regression checks.
- Decide routine matters and state useful assumptions. Ask about unresolved scope, destructive work, secrets, signing or network-security changes when existing authorization does not cover the action.
- Never type, echo or paste a long-lived credential into a command, a file or a reply. Read it from the environment, and test that it is set with `[ -n "$VAR" ]`. When a connector hands back an upload command that carries a short-lived token, run it once as given and never reuse or print the token.
- Support build, test and rendering claims with the command and observed result. Cite code as `file:line`. Mark skipped or unavailable checks Unverified and explain failures.
- A hook block is final for that invocation. Do not change tools, encode a command or disable a guard to bypass it.

## Subagents

- Give every subagent a self-contained brief. Include a 1-sentence goal and reason, known facts (`file:line`, error text, branch or SHA, and build or test commands), the exact files or question it owns with explicit exclusions, forbidden actions (no commit, push, merge, branch change, PR, deployment, external message send or data deletion unless requested), the done check and evidence required, a report cap (under 300 words, result first), and the writing style to use.
- State the tool limits in the brief so the subagent does not find them by trial and error. The guard hooks block `timeout`, protected-branch pushes and secret-file edits. The only `sleep` a verifier may run is a plain `sleep <seconds>`, and a researcher may not run `sleep` at all. The subagent reads files with Read and searches with its own search tool, `grep` or `rg`. It runs long commands in the background and runs filtered tests only. A researcher, reviewer or verifier specialist runs one plain command per call, with no chaining, redirection or substitution. An agent isolated in a worktree does the same and uses no `cd`, shell variables or heredocs, because the harness refuses a command it cannot verify stays inside the worktree.
- When 2 or more subagents run in parallel, tell any writer agent that other agents are active and it must touch only the files it owns, or isolate each writer in its own worktree or workspace.
- Verify every subagent return against its brief and cited `file:line` before reporting it to the user or starting dependent work. When a research-tier agent returns thin or wrong work, escalate to the review tier rather than retrying the same prompt on the research tier.

