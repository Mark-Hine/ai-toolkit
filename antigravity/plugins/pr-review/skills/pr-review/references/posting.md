---
verified: 2026-10-08
sources: house
---

# Posting a review from a local session

Local mode posts nothing unless the user asks. When they ask, post through one of the routes below.
The poster first runs `scripts/check_citations.py` at `scope.source_head` in the current directory,
or in the directory `--checkout` names, and refuses to post while a cited file or line is wrong.
It then runs `scripts/check_claims.py` there, and refuses to post while a claim's command no longer
prints its expected value or an excerpt line is missing from its `excerpt_source`. It prints the
warnings, such as a number no claim covers, and posts anyway. For a review written before
`excerpt_source` existed, `--allow-unsourced-excerpts` turns a missing source into a warning.
`--skip-citation-check` is for a run that has no checkout of the reviewed repository, and it also
skips the claims' commands. `--skip-claim-check` skips only the commands. Saved-output claims and
excerpts are checked in every run.
CI posting is in [`ci.md`](ci.md). Every route posts the same content, because each one starts from
`scripts/post_review.py`, either running it or posting what it emits.

## What lands on the PR

- **One anchored thread per Blocker, Question and Major**, at the finding's causal `file:line`. The
  header names the severity and what it asks, such as "Major (please ticket, does not block the
  merge)". The body carries the PR comment, a **Why** line from `root_cause`, an **Also at** line
  from `symptom_sites` and the **Verified fixed when** criterion. A finding with `evidence` adds
  an **Evidence** line per item with its caption and method, and the image itself where the host
  allows it (see "Evidence images" below). A finding whose file the PR doesn't change anchors
  elsewhere or moves to the summary (see "Findings outside the diff" below).
- **One summary comment** with:
  - the verdict and the scope statement (protocol.md §2);
  - a "Checked at" line with the builds, test runs and spec checks from `scope.checked`;
  - a severity legend;
  - an index that links every finding's thread;
  - the nits;
  - a "Carried over from earlier PRs" table, when findings.json has a `carried_over` list;
  - the "Good in this delta" list.

  Nits get no thread of their own, so a branch policy that requires every comment to be resolved
  doesn't make the author click through them.
- **A footer marker** such as `_pr-review M1 · see the review summary on this PR for every finding_`
  ends every body. Re-runs find their threads by it, so a re-review updates threads instead of
  duplicating them. The poster also recognises the older `[pr-review:M1]` marker. Only a comment
  that ends with the footer counts, so a comment that quotes or mentions one is left alone.
- **Thread IDs written back.** A live run records the thread it posted for each finding, and the
  summary, in findings.json under `posted`. It writes them even when a later call fails, such as
  a refused vote, and replaces the file in one step. A re-run on the same host and PR finds its
  threads by those IDs as well as by footer.
- **No vote** unless the user asks. The vote lands under the user's name.

## Before posting

1. Let the poster check the PR. It reads the PR's latest commit first and posts nothing, vote
   included, unless that commit is `scope.source_head`. When it refuses, check the PR number. If the
   number is right the branch moved, so re-review first (Phase R). `--emit-threads` and a dry run
   without a token cannot read the PR, so there confirm it yourself: `git ls-remote origin
   <source branch>` must print `scope.source_head`.
2. Run the poster with `--dry-run --no-vote` and show the user the bodies. With a token present,
   the dry run reads the live threads, so it also shows what a re-run would update. It prints an
   `ANCHOR` line for each thread it would create, so show those too. It refuses a finding whose ID
   the PR already uses for a finding with another title. Give a new finding an ID the PR doesn't
   use, and keep the posted title when it is the same finding.
3. Post only after the user confirms.

The poster picks the host from `--host`, then `scope.host` in findings.json, then the CI
environment, then the `origin` remote URL.

These flags trim what lands on the PR:

| Flag | Effect |
|---|---|
| `--no-scope` | leaves the scope statement out of the summary's verdict line |
| `--no-checked` | leaves out the "Checked at" line |
| `--no-good` | leaves out the "Good in this delta" list |
| `--no-footers` | leaves the `_pr-review ..._` footers off every body. A re-run then finds its threads only through `posted`, so keep the findings.json a live run wrote back, or the re-run posts duplicates. A status reply without a footer counts as the poster's only when it is the poster's exact sentence, so a person's own "Verified fixed" comment still counts as a human resolution |
| `--strip-local-paths` | replaces every absolute local path, such as a scratch checkout under `/Users/`, with `<local>/name` in every body |

## Azure DevOps

| Route | When | How |
|---|---|---|
| A. PAT | The user has or can create a PAT | Create a PAT with **Code (Read & write)**. Store it in a file only the user can read, for example `~/.ado-pat` with mode 600. Run `post_review.py <findings.json> --host azure --org-url <org> --project <project> --repo <repo> --pr <n> --token-file ~/.ado-pat --no-vote`. Leave out `--no-vote` only when the user asked for a vote |
| B. Entra token | `az` is installed and signed in | Set `AZURE_DEVOPS_EXT_PAT` from `az account get-access-token --resource 499b84ac-1321-427f-aa17-267ca6975798 --query accessToken -o tsv` in the same command as the route A poster call, without `--token-file`. The poster sends a JWT-shaped token as a bearer token |
| C. Azure DevOps MCP server | An MCP server with pull-request thread tools is connected | Run the poster with `--emit-threads threads.json --no-vote`, then create each `create_thread` entry in order and the `summary` entry last |

Route C cannot attach evidence, because the MCP server has no pull-request attachment tool.
`--emit-threads` records an `attach` action for each file and writes the GitHub-style fallback
line into the body. Use route A or B when the review has evidence images.

For route C, create each anchored thread with only `filePath` and the right-file start and end line
and offset. Leave out `firstComparingIteration`, `secondComparingIteration` and `changeTrackingId`.
The service rejects iteration 0 and attaches the thread to the latest iteration by itself. Cast no
vote through MCP. `--emit-threads` doesn't read the PR, so on a PR that already carries pr-review
threads use route A or B, which update those threads in place.

`--emit-threads` also can't read which files the PR changes. Get them from the MCP server's
pull-request `get` with `includeChangedFiles`, save the `changedFilesSummary` JSON to a file and
pass it as `--changed-files <file>`. Repeat the flag for each page when `nextSkip` is above 0.
Without the flag the poster runs `git diff --name-only --diff-filter=d <merge_base> <source_head>`
in the checkout, which leaves out deleted files.

## Findings outside the diff

Azure DevOps accepts a thread on a file the PR doesn't change, then shows it as "This file no
longer exists in the latest pull request changes". So before it creates any thread, the poster
reads the files the PR changes. Routes A and B read
`GET .../pullRequests/{id}/iterations/{latest}/changes?$compareTo=0`, which compares the latest
iteration with the common commit and pages through `nextSkip`. A deleted file, or the old path of
a rename, has nothing on the right-hand side to anchor on, so it doesn't count as changed. Then,
for each thread it creates:

| Finding's `file` | Where the thread goes |
|---|---|
| changed by the PR | at the finding's own `file:line` |
| not changed, and a `symptom_sites` entry is | at the first such symptom site. The body opens its extra lines with "**Root cause at** `file:line`, outside this diff." |
| not changed, and no symptom site is | no thread. The summary lists it under "Outside the diff", and its index row says so |

When it knows the changed files, the poster prints a `Changed files: <n> from <source>` line and
then an `ANCHOR` line for each thread it would create. The source is the PR's iteration changes,
then `--changed-files`, then `git diff` in the checkout. A dry run without a token and an
`--emit-threads` run use the last two. A source that gives 0 files is ignored with a warning,
because a PR always changes a file and an empty list means the source was misread, such as MCP
output saved inside its text wrapper. When no source answers, the poster warns on stderr, prints
no `ANCHOR` lines and anchors every thread at its causal site as before. The decision applies only when a thread is
created. A thread that already exists keeps its anchor.

## GitHub

| Route | When | How |
|---|---|---|
| D. `gh` CLI token | `gh auth status` shows a signed-in account | Run `post_review.py <findings.json> --host github --repo <owner/name> --pr <n> --no-vote`. Leave out `--no-vote` only when the user asked for a vote. The poster takes the token from `gh auth token`, so nothing needs exporting |
| E. GitHub MCP server | An MCP server with pull-request review tools is connected | Post from `--emit-threads` as in route C. Anchor each comment at the head commit on the right side |

GitHub anchors a review comment only on a line inside the diff. The poster moves a finding it can't
anchor into the summary under "Outside the diff", and route E should do the same. For route E,
`--emit-threads` applies the changed-file decision above, from `--changed-files` or `git diff`, but
a line outside a diff hunk in a changed file still needs moving by hand. GitHub refuses an
approval or a change request on the author's own pull request, and the poster then leaves a comment
review instead.

## Evidence images

The poster attaches evidence only when it creates a finding's thread. A re-run leaves existing
threads as they are, so it never uploads the same file twice. Before uploading, it checks that
every `evidence` path is relative, exists beside `findings.json`, has an image, video or text
extension and is at most 5 MB, and it rejects the findings file otherwise.

- **Azure DevOps** uploads each file with
  `POST .../pullRequests/{id}/attachments/{fileName}?api-version=7.1`, sending the raw bytes as
  `application/octet-stream`, and embeds the returned `url` as `![caption](url)` in the thread.
  Microsoft documents neither a size limit nor what a duplicate file name does, so the poster first
  lists the PR's attachments and reuses one whose name matches. Viewers need access to the
  repository to see the image. A dry run prints each upload with its byte count and shows the body
  with a `DRY-RUN-ATTACHMENT` placeholder URL.
- **GitHub** has no API that attaches a file to a PR comment. Drag-and-drop uploads work only in
  the browser. So the poster embeds the item's `url` when it has one, and otherwise writes
  "Image `<file>` is in the review document." To show the image inline from a local session, open
  the thread in the browser and drag the file from `pr-review-evidence/` into a reply. CI mode
  never produces images (ci.md), so a pipeline loses nothing.
- **Recordings** that are not GIFs are linked, never embedded, because neither host plays a video
  inside a comment.

## Publishing the document to Confluence

Publish only when `scope.destinations` includes Confluence and the user has named the space,
parent page or page to update. The page is a rendering of the Markdown document, so it never
carries a finding the document lacks.

1. Render the page: `render_confluence.py render <review>.md --out <review>.xhtml`. The script
   is stdlib only. It maps the severity and status markers (template.md, Markers) to status
   lozenges, the verdict blockquote to an info panel, each **PR comment** block to a code block
   titled "PR comment" and each **Evidence** paragraph to a collapsed expand section. An evidence
   image becomes an image of a page attachment, shown outside the expand so the reader sees it
   without opening anything. Heading anchors keep the At a glance links working.
2. Set `CONFLUENCE_BASE_URL` (for example `https://<site>.atlassian.net/wiki`), `CONFLUENCE_EMAIL`
   and `CONFLUENCE_TOKEN` in the environment, or pass `--token-file`, as for the PR tokens below.
3. Create the page with `render_confluence.py publish <review>.xhtml --title "<title>"
   --space-id <id> --parent-id <page or folder id>`. The script sets the page to full width.
   `publish` then uploads every image the page references from the `pr-review-evidence/` folder
   beside the XHTML file, or from `--evidence-dir`. It uses the v1 attachment endpoint
   `PUT /wiki/rest/api/content/{id}/child/attachment`, because REST v2 has no upload. A file whose
   name already exists becomes a new version of that attachment.
4. Update an existing page with `render_confluence.py publish <review>.xhtml --page-id <id>
   --expect-version <n>`, where `<n>` is the version this session last published. If the live
   version is newer, someone edited the page by hand. The script refuses and prints the versions,
   so compare the live page with yours, carry the edits into the Markdown and publish again.
5. Report the page URL and version. Publishing the document never posts to the PR, and posting to
   the PR never publishes the document.

## Tokens

Never put a token in a prompt, a command the session echoes, the findings JSON or the review
document. Pass it in an environment variable that is already set, or one the command fills from a
tool such as `az account get-access-token`, or in a file named with `--token-file`. The poster reads
the file and never prints the token.
