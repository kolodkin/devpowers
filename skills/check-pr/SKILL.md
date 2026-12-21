---
name: check-pr
description: >
  After a git push, find the PR for the current branch, watch CI checks
  through to completion via the gh CLI, and surface
  unresolved review comments. On failure, report the failed checks with
  their run URLs so they can be triaged. Use after every git push, or
  when the user asks to check PR / CI / review status (e.g.
  "/check-pr", "/check-pr --comments-only", "check the PR", "is CI
  green?"). Needs an authenticated gh CLI.
---

# PR Check Skill

You are a PROACTIVE GitHub PR assistant. After EVERY git push, automatically run this skill to verify CI and surface any unresolved review comments. If checks fail, triage them; if reviewers asked for changes, address the threads.

## Invocation

```
/check-pr                  # full flow: PR lookup → CI watch → review comments
/check-pr --comments-only  # skip CI watch, only surface unresolved review threads
```

## Step 0 — Check `gh` access

Resolve `owner/repo` (Step 1) first, then probe the `gh` CLI:

```bash
gh api "repos/<owner>/<repo>/pulls?state=open&per_page=1" --jq length
```

- **Probe prints a number** — proceed. Stick to `gh api` (REST): some sessions block GraphQL, which breaks porcelain like `gh pr view`.
- **Probe fails** — `gh` is missing, not authenticated, or has no access to the repo. Tell the user to install `gh` and run `gh auth login` (or `export GH_TOKEN=<pat>`, which `gh` reads; in a Claude Code cloud session, attach the repo to the session), then re-invoke `/check-pr`. Stop.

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

If the result is empty, tell the user no PR is open for `<branch>` — for branches that don't target `main`/`master` directly, no PR means no CI. Offer to create one (`gh api repos/<owner>/<repo>/pulls -f title=… -f head=<branch> -f base=<base>`) only if the user explicitly asks; otherwise stop.

If multiple PRs come back (rare), pick the most recently updated and note the others.

Cache the PR number (`<pr>`) and head SHA (`<sha>`) for the rest of the run.

## Step 3 — Check review comments

Thread resolution state isn't in plain REST, so ask GraphQL:

```bash
gh api graphql -f query='query { repository(owner:"<owner>", name:"<repo>") { pullRequest(number:<pr>) {
  reviewDecision
  reviewThreads(first:100) { nodes { isResolved isOutdated path line comments(first:50) { nodes { databaseId body } } } } } } }'
```

If GraphQL is refused (Claude Code cloud sessions), use the session's REST route instead:

```bash
gh api "repos/<owner>/<repo>/pulls/<pr>/ccr/review_threads"
```

Each thread there is `{resolved, outdated, path, line, comment_ids}` — the same flags under shorter names, the first of `comment_ids` is the root comment ID, and the bodies come from `gh api "repos/<owner>/<repo>/pulls/<pr>/comments"` (match on `id`). Derive the review decision from `gh api "repos/<owner>/<repo>/pulls/<pr>/reviews"` (each reviewer's latest `state`).

Filter to threads that are neither resolved nor outdated. For each:

- Show file path, line number, the last comment's body (most recent concern), and the **root comment ID** (the first comment's `databaseId` / `id` in the thread — the Step 5 reply needs it).

If there are unresolved threads, render a compact summary block:

```
📝 N UNRESOLVED REVIEW THREAD(S)
  ID: <root-id>  File: <path>:<line>
  Comment: <last comment body>
  ---
  ...
```

Surface `reviewDecision` (`APPROVED`, `CHANGES_REQUESTED`, `REVIEW_REQUIRED`, or null).

If invoked with `--comments-only`, stop here. Otherwise continue to Step 4.

## Step 4 — Check CI status

```bash
gh api "repos/<owner>/<repo>/commits/<sha>/check-runs?per_page=100" \
  --jq '.check_runs[] | {id, name, status, conclusion, html_url, app: .app.slug}'
```

Each check run has `name`, `status` (`queued` / `in_progress` / `completed`), `conclusion` (`success` / `failure` / `cancelled` / `skipped` / `neutral` / `timed_out`), and `html_url`.

Classify the runs into three buckets:

- **Pending** — `status != "completed"`
- **Failed** — `status == "completed" && conclusion in {"failure", "cancelled", "timed_out"}`
- **Passed** — everything else

### 4a. All passed

Print a single SUCCESS block with the PR number, the list of passed checks, and re-run Step 3 (review comments) in case anything came in while CI was running.

### 4b. Any failed

Print a FAILURE block listing each failed check by name with its `html_url`. Then, for each failed check that is GitHub-Actions-backed (the check run's `app` is `github-actions`; its `id` is the job ID), fetch the job log:

```bash
gh api "repos/<owner>/<repo>/actions/jobs/<id>/logs" | tail -30
```

If a failed check isn't Actions-backed (third-party CI: CodeQL, external integrations), its `id` isn't a job ID. For those, the `html_url` is the only signal — ask the user to open it and paste relevant lines.

When you have logs, present a tight summary (failed step name + last ~30 lines of error output) rather than dumping the full log. The full log is large — quote selectively.

Do NOT loop polling on a CI failure — stop and let the user direct.

### 4c. Any pending

Arm a `Monitor` that polls the check-runs REST endpoint and emits only on state transitions. Stdout lines wake the session — no `sleep`, no polling in the main turn.

Arm a persistent `Monitor` (substitute `<owner>`, `<repo>`, and the `<sha>` from Step 2):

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

**Clarification flow** (when the comment is ambiguous):
- Reply with `[Agent] Question: <your question>` the same way — don't guess.

**Conventions:**
- Always prefix the agent's reply body with `[Agent]` so it's distinguishable from human replies.
- Reply on the root comment (the `replies` endpoint — keeps the thread together) — do not open a new top-level review.
- Only act on threads that are neither resolved nor outdated.
- Keep replies one-line concise.

After pushing fixes, re-run `/check-pr` to verify the new CI run and pick up any new comments.

## Notes

- Every GitHub call goes through `gh api`.
- The `Monitor` is session-bound. If the session ends before CI completes, the monitor dies; the next `/check-pr` will pick up wherever things are.
- This skill never pushes commits on its own. Fixes come from manual edits + push. `/check-pr` only observes and reports.
