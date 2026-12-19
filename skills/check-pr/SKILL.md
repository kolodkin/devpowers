---
name: check-pr
description: >
  After a git push, find the PR for the current branch, watch CI checks
  through to completion via the gh CLI (GitHub MCP server as
  fallback), and surface
  unresolved review comments. On failure, report the failed checks with
  their run URLs so they can be triaged. Use after every git push, or
  when the user asks to check PR / CI / review status (e.g.
  "/check-pr", "/check-pr --comments-only", "check the PR", "is CI
  green?"). Needs an authenticated gh CLI, or the github MCP server
  bundled with this plugin (requires GH_TOKEN).
---

# PR Check Skill

You are a PROACTIVE GitHub PR assistant. After EVERY git push, automatically run this skill to verify CI and surface any unresolved review comments. If checks fail, triage them; if reviewers asked for changes, address the threads.

## Invocation

```
/check-pr                  # full flow: PR lookup → CI watch → review comments
/check-pr --comments-only  # skip CI watch, only surface unresolved review threads
```

## Step 0 — Pick GitHub access: `gh` CLI first, MCP fallback

Resolve `owner/repo` (Step 1) first, then probe the `gh` CLI:

```bash
gh api "repos/<owner>/<repo>/pulls?state=open&per_page=1" --jq length
```

- **Probe prints a number** — use `gh` for every step below. Stick to `gh api` (REST): some sessions block GraphQL, which breaks porcelain like `gh pr view`.
- **Probe fails** (no `gh`, not authenticated, 403/404 — e.g. the repo isn't attached to a cloud session) — fall back to the `mcp__plugin_devpowers_github__*` tools, the `github` MCP server bundled with this plugin (its `.mcp.json`).
- **MCP tools missing too** — the bundled server didn't connect, almost always because `GH_TOKEN` isn't set (it authenticates with `Bearer ${GH_TOKEN}`). Tell the user to either run `gh auth login`, or `export GH_TOKEN=<pat>` and restart Claude Code (or run `/reload-plugins`), then re-invoke `/check-pr`. Stop.

Each step below gives the `gh` call first, then the MCP call for the fallback.

## Step 1 — Resolve repo and branch

Two cheap shell commands:

```bash
git remote get-url origin
git rev-parse --abbrev-ref HEAD
```

Parse `owner/repo` from the remote URL. Accept `github.com[:/]<owner>/<repo>(.git)` and proxied `/git/<owner>/<repo>` forms. If parsing fails, surface the remote URL to the user and stop — don't guess.

## Step 2 — Find the PR for this branch

```bash
gh api "repos/<owner>/<repo>/pulls?state=open&head=<owner>:<branch>" \
  --jq '.[] | {number, updated_at, sha: .head.sha}'
```

MCP fallback: call `mcp__plugin_devpowers_github__list_pull_requests` with `owner`, `repo`, `state: "open"`, and `head: "<owner>:<branch>"`.

If the result is empty, tell the user no PR is open for `<branch>` — for branches that don't target `main`/`master` directly, no PR means no CI. Offer to create one (`gh api repos/<owner>/<repo>/pulls -f title=… -f head=<branch> -f base=<base>`, or `mcp__plugin_devpowers_github__create_pull_request`) only if the user explicitly asks; otherwise stop.

If multiple PRs come back (rare), pick the most recently updated and note the others.

Cache the PR number (`<pr>`) and head SHA (`<sha>`) for the rest of the run.

## Step 3 — Check review comments

Thread resolution state isn't in plain REST, so with `gh` ask GraphQL:

```bash
gh api graphql -f query='query { repository(owner:"<owner>", name:"<repo>") { pullRequest(number:<pr>) {
  reviewDecision
  reviewThreads(first:100) { nodes { isResolved isOutdated path line comments(first:50) { nodes { databaseId body } } } } } } }'
```

If GraphQL is refused (Claude Code cloud sessions), use the session's REST route instead — `gh api "repos/<owner>/<repo>/pulls/<pr>/ccr/review_threads"` — and derive the review decision from `gh api "repos/<owner>/<repo>/pulls/<pr>/reviews"` (each reviewer's latest `state`).

MCP fallback: call `mcp__plugin_devpowers_github__pull_request_read` with `method: "get_review_comments"`, `owner`, `repo`, `pullNumber: <pr>`.

Either way the response contains review threads with `isResolved`, `isOutdated`, `isCollapsed` flags and the comments inside each.

Filter to threads where `isResolved == false && isOutdated == false`. For each:

- Show file path, line number, the last comment's body (most recent concern), and the **root comment ID** (the first comment's `databaseId` / `id` in the thread — this is what `add_reply_to_pull_request_comment` needs).

If there are unresolved threads, render a compact summary block:

```
📝 N UNRESOLVED REVIEW THREAD(S)
  ID: <root-id>  File: <path>:<line>
  Comment: <last comment body>
  ---
  ...
```

Surface `reviewDecision` (`APPROVED`, `CHANGES_REQUESTED`, `REVIEW_REQUIRED`, or null) — from the GraphQL query above, or on the MCP fallback from `mcp__plugin_devpowers_github__pull_request_read` with `method: "get"`.

If invoked with `--comments-only`, stop here. Otherwise continue to Step 4.

## Step 4 — Check CI status

```bash
gh api "repos/<owner>/<repo>/commits/<sha>/check-runs?per_page=100" \
  --jq '.check_runs[] | {id, name, status, conclusion, html_url, external_id}'
```

MCP fallback: call `mcp__plugin_devpowers_github__pull_request_read` with `method: "get_check_runs"`, `owner`, `repo`, `pullNumber: <pr>`.

Each check run has `name`, `status` (`queued` / `in_progress` / `completed`), `conclusion` (`success` / `failure` / `cancelled` / `skipped` / `neutral` / `timed_out`), and `html_url`.

Classify the runs into three buckets:

- **Pending** — `status != "completed"`
- **Failed** — `status == "completed" && conclusion in {"failure", "cancelled", "timed_out"}`
- **Passed** — everything else

### 4a. All passed

Print a single SUCCESS block with the PR number, the list of passed checks, and re-run Step 3 (review comments) in case anything came in while CI was running.

### 4b. Any failed

Print a FAILURE block listing each failed check by name with its `html_url`. Then, for each failed check that is GitHub-Actions-backed (the check run's `external_id` is set and the workflow lives in this repo), fetch the job log:

```bash
gh api "repos/<owner>/<repo>/actions/jobs/<external_id>/logs" | tail -30
```

MCP fallback: call `mcp__plugin_devpowers_github__get_job_logs` with `owner`, `repo`, `job_id: <external_id>`, `return_content: true`, and `tail_lines: 30`. (It also accepts `run_id` + `failed_only: true` to pull every failed job in a run at once, if you'd rather batch.)

`get_job_logs` comes from the actions toolset, enabled by the `X-MCP-Toolsets: all` header in the plugin's bundled `.mcp.json`.

If a failed check isn't Actions-backed (third-party CI: CodeQL, external integrations), `external_id` won't map to a job ID. For those, the `html_url` is the only signal — ask the user to open it and paste relevant lines.

When you have logs, present a tight summary (failed step name + last ~30 lines of error output) rather than dumping the full log. The full log is large — quote selectively.

Do NOT loop polling on a CI failure — stop and let the user direct.

### 4c. Any pending

Arm a `Monitor` that polls the check-runs REST endpoint and emits only on state transitions. Stdout lines wake the session — no `sleep`, no polling in the main turn.

Use the head SHA from Step 2 (on the MCP fallback: `mcp__plugin_devpowers_github__pull_request_read` with `method: "get"`, read `head.sha`).

Arm a persistent `Monitor` (substitute `<owner>`, `<repo>`, `<sha>`):

```bash
prev=""
while true; do
  s=$(gh api "repos/<owner>/<repo>/commits/<sha>/check-runs?per_page=100" || true)
  cur=$(jq -r '.check_runs[] | select(.status=="completed") | "\(.name): \(.conclusion)"' <<<"$s" | sort)
  comm -13 <(echo "$prev") <(echo "$cur")
  prev=$cur
  jq -e '.check_runs | all(.status=="completed")' <<<"$s" >/dev/null && break
  sleep 30
done
```

On the MCP fallback, replace the `gh api` line with the same REST call via `curl` and the `$GH_TOKEN` the MCP server authenticates with (confirm it's set first):

```bash
  s=$(curl -fsSL -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/<owner>/<repo>/commits/<sha>/check-runs?per_page=100" || true)
```

Print a one-line "watching #<pr> via Monitor — will report when CI completes" status and **end your turn**.

When a notification arrives, re-run Step 4 (a single check-runs call) for full classification and act per 4a or 4b. The Monitor exits on its own when all checks are terminal; no explicit stop needed. If the user cancels mid-watch, use `TaskStop` with the Monitor's task ID.

## Step 5 — Address PR review comments

If Step 3 surfaced unresolved threads, address them ONLY (skip resolved/outdated ones).

**Fix flow:**
1. Make the requested change, commit, push.
2. Reply in the comment thread to record what was fixed:
   ```bash
   gh api -X POST "repos/<owner>/<repo>/pulls/<pr>/comments/<root-id>/replies" \
     -f body="[Agent] Fixed - <one line: what was fixed>"
   ```
   MCP fallback:
   ```
   mcp__plugin_devpowers_github__add_reply_to_pull_request_comment(
     owner, repo, pullNumber: <pr>,
     commentId: <root-id>,
     body: "[Agent] Fixed - <one line: what was fixed>"
   )
   ```

**Clarification flow** (when the comment is ambiguous):
- Reply with `[Agent] Question: <your question>` the same way — don't guess.

**Conventions:**
- Always prefix the agent's reply body with `[Agent]` so it's distinguishable from human replies.
- Reply on the root comment (the `replies` endpoint / `add_reply_to_pull_request_comment` — keeps the thread together) — do not open a new top-level review.
- Only act on `isResolved == false && isOutdated == false` threads.
- Keep replies one-line concise.

After pushing fixes, re-run `/check-pr` to verify the new CI run and pick up any new comments.

## Notes

- Every GitHub call goes through `gh api` when the Step 0 probe passes, else through the bundled `github` MCP (`get_job_logs` needs its actions toolset, enabled by the `X-MCP-Toolsets: all` header in `.mcp.json`). The Step 4c `Monitor` always polls from the shell (`gh api`, or `curl` with `$GH_TOKEN` on the MCP fallback) because a `Monitor` can't call MCP tools mid-loop.
- The `Monitor` is session-bound. If the session ends before CI completes, the monitor dies; the next `/check-pr` will pick up wherever things are.
- This skill never pushes commits on its own. Fixes come from manual edits + push. `/check-pr` only observes and reports.
