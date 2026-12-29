# guard-kit

One PreToolUse hook, shared with the Codex and Antigravity layers of this repo, that runs before every `Bash`, `Monitor`, `Edit`, `Write` and `NotebookEdit` call. `android-kit`, `ios-kit` and `web-kit` depend on it, so installing either installs this plugin.

## What it blocks

| Area | Blocked |
| --- | --- |
| Pushes | Any push to `main`, `master`, `develop` or `release/*`, in any refspec form. Force, mirror and `+ref` pushes. Bare `git push`, remote-only pushes, `HEAD` or `@` as the destination, branch deletion (`--delete`, `-d`, `:branch`), `--all`, `--tags` with a refspec, `--prune`. A push needs exactly one remote and one literal feature refspec |
| Working tree | `git reset --hard`, `git clean -f*`, `git checkout .`, `git restore .` (staged-only restores are allowed) |
| `timeout` | The `timeout` wrapper in command position, including behind `sudo`, `env`, `time`, `xargs`, `nice`, `caffeinate`, `eval`, `sh -c` and command substitution. macOS has no `timeout` binary |
| Files | Secrets (`.env`, `.envrc`, `.env.*` except `.env.example` and friends, `secrets.properties`, `keystore.properties`, `local.properties`, `*Secrets*.swift|plist|xcconfig`), signing material (`.jks`, `.keystore`, `.p12`, `.p8`, `.pem`, `.key`, `.mobileprovision`, `.cer`, `.entitlements`, `ExportOptions.plist`), Firebase and network-security config, `app/libs/*.aar|jar`, `gradle-wrapper.jar`, `Podfile.lock`, `Package.resolved`, anything under `.git/` |
| CI definitions | `.github/workflows/*` and `azure-pipelines*.yml` prompt for confirmation instead of blocking, because they run with pipeline credentials |
| Agents | When the hook fires inside `android-researcher`, `android-verifier`, `ios-researcher`, `ios-verifier`, `web-researcher` or `web-verifier` (read from `agent_type` in the hook input), the command must be one of that agent's documented read-only or evidence commands, and edits are refused. Unquoted brackets are refused, because zsh can run a command inside them, and so is a brace or variable that could spell an option. A search is one `rg` or `grep` command, where `grep` takes ordinary search options only and a quoted pattern may contain `\|`. The web verifier may run the `test`, `lint` and type-check package scripts and `vitest`, `jest`, `eslint`, `tsc --noEmit` and Playwright tests and screenshots, without autofix or snapshot-update flags. Reviewer agents may not edit |

Nested shells (`sh -c`, `eval`, `$(...)`, backticks), `git -C`, quoted refs, redirects and commands split over lines are parsed. A command the guard cannot read, such as one with an open quote, is blocked only when it names a `git` or `timeout` command from the table.

It is not a sandbox. It does not parse scripts, aliases or computed commands, and it ignores literal heredoc bodies, including one piped into a shell. The Files row covers the edit tools only, so a shell command that writes a file, such as `echo KEY=1 > .env`, is not blocked.

## Failure mode

If `python3` is missing or the guard crashes, the call is blocked with a message, never allowed. A block is final. Do not work around it.

## Source and tests

The canonical module is `shared/hooks/guard.py`. `scripts/build/build.py` writes this copy. Unit tests are in `shared/tests/test_guard.py`, and `claude/tests/test-guards.sh` runs the real `hooks.json` command.
