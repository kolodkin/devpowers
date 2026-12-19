---
name: action-check
description: Check the latest GitHub Actions workflow run result through the `gh` CLI (`gh api`). Use when the user asks to check, inspect, or view the status of a workflow run (e.g. "/action-check pypi publish", "/action-check test"). Needs an authenticated gh CLI.
---

# Action Check Skill

Check the latest run of a GitHub Actions workflow, monitor it if still in progress, report the result, and fix failures automatically — driven through the `gh` CLI (`gh api`).

## Invocation Format

```
/action-check <workflow description>
```

Examples:
```
/action-check hello
/action-check pypi publish
/action-check generate migration
```

## Step 0 — Check `gh` access

Resolve `owner/repo` (Step 1) first, then probe the `gh` CLI:

```bash
gh api "repos/<owner>/<repo>/actions/runs?per_page=1" --jq .total_count
```

- **Probe prints a number** — proceed. Stick to `gh api` (REST): some sessions block GraphQL, which breaks porcelain like `gh run list`.
- **Probe fails** — `gh` is missing, not authenticated, or has no access to the repo. Tell the user to install `gh` and run `gh auth login` (or `export GH_TOKEN=<pat>`, which `gh` reads; in a Claude Code cloud session, attach the repo to the session), then re-invoke `/action-check`. Stop.

Reading runs only needs **Actions: read** (classic `repo` scope / fine-grained `Actions: read`).

## Step 1 — Resolve repo

```bash
git remote get-url origin
```

Parse `owner/repo` from the remote URL. Accept `github.com[:/]<owner>/<repo>(.git)` and proxied `/git/<owner>/<repo>` forms. If parsing fails, surface the remote URL and stop — don't guess.

## Step 2 — Identify the workflow file

```bash
ls .github/workflows/
```

Match the user's description to a workflow file (fuzzy match by name/content). When ambiguous, ask the user to clarify. The actions tools accept the workflow file name (e.g. `hello.yaml`) as the workflow id.

## Step 3 — Find the latest run

```bash
gh api "repos/<owner>/<repo>/actions/workflows/<workflow>/runs?per_page=1" \
  --jq '.workflow_runs[0] | {id, status, conclusion, run_number, head_branch, display_title, html_url}'
```

Otherwise cache the run `id`, `status`, and `conclusion`, and surface the run number, head branch, title, and URL.

## Step 4 — Monitor if in progress

If `status != "completed"`, arm a `Monitor` that emits on status transitions and **end your turn**.

```bash
prev=""
while true; do
  s=$(gh api "repos/<owner>/<repo>/actions/runs/<run_id>" || true)
  cur=$(jq -r '"\(.status) \(.conclusion // "-")"' <<<"$s")
  [ "$cur" != "$prev" ] && echo "$cur"
  prev=$cur
  jq -e '.status=="completed"' <<<"$s" >/dev/null && break
  sleep 20
done
```

Present a tight summary (failed step name + the key error lines), not the full dump.

Then:
1. Fix the root cause (failing tests, bad inputs, version conflicts).
2. Commit and push fixes if needed.
3. Use `/action-run` to trigger a new run.

Only ask the user for input when the fix genuinely requires a decision. Otherwise fix and retry autonomously. Do NOT loop polling on a failure — stop after reporting and let the user direct.

## Notes

- Every GitHub Actions read — run lookup, status, logs — goes through `gh api`.
- This skill only observes and reports — it never triggers runs. Use `/action-run` to start one.
