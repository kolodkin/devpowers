---
name: action-run
description: Trigger and monitor any GitHub Actions workflow through the `gh` CLI (`gh api`). Use when the user asks to run, trigger, or execute a GitHub Action (e.g. "/action-run pypi publish", "/action-run generate migration"). Needs an authenticated gh CLI.
---

# Action Run Skill

Trigger any GitHub Actions `workflow_dispatch` workflow by name, gather required inputs, monitor it to completion, and fix failures automatically — driven through the `gh` CLI (`gh api`).

## Invocation Format

```
/action-run <workflow description> [key=value] [flag] ... [branch=<name>]
```

Examples:
```
/action-run hello
/action-run hello name=Mark shout
/action-run pypi publish tag=v0.0.8 pre-release
/action-run pypi publish tag=v0.0.8 branch=main
/action-run generate migration message="add users table"
```

## Step 0 — Check `gh` access

Resolve `owner/repo` (Step 1) first, then probe the `gh` CLI:

```bash
gh api "repos/<owner>/<repo>/actions/runs?per_page=1" --jq .total_count
```

- **Probe prints a number** — proceed. Stick to `gh api` (REST): some sessions block GraphQL, which breaks porcelain like `gh run list`.
- **Probe fails** — `gh` is missing, not authenticated, or has no access to the repo. Tell the user to install `gh` and run `gh auth login` (or `export GH_TOKEN=<pat>`, which `gh` reads; in a Claude Code cloud session, attach the repo to the session), then re-invoke `/action-run`. Stop.

Triggering `workflow_dispatch` needs **Actions: write** (classic `workflow` scope / fine-grained `Actions: write`); without it the trigger fails with 403.

## Step 1 — Resolve repo and branch

```bash
git remote get-url origin
git rev-parse --abbrev-ref HEAD
```

Parse `owner/repo` from the remote URL. Accept `github.com[:/]<owner>/<repo>(.git)` and proxied `/git/<owner>/<repo>` forms. If parsing fails, surface the remote URL and stop — don't guess.

The default ref is the current branch. A `branch=<name>` argument overrides it — it controls which branch the workflow runs on, it is **not** a workflow input.

## Step 2 — Identify the workflow file

```bash
ls .github/workflows/
```

Match the user's description to a workflow file (fuzzy match by name/content). When ambiguous, ask the user to clarify. The actions tools accept the workflow file name (e.g. `hello.yaml`) as `workflow_id`.

## Step 3 — Discover required inputs

Read the matched workflow file (Read tool). Find the `on.workflow_dispatch.inputs` section. For each input:
- **required: true** — must be provided before running
- **required: false** / no `required` field — optional, has a default

## Step 4 — Gather missing inputs

Check which required inputs were **not** supplied in the invocation. Ask the user for any that are missing.

Inputs already provided become entries in the `inputs` object (send values as strings — GitHub coerces booleans/numbers):
- `tag=v0.0.8` → `"tag": "v0.0.8"`
- `pre-release` (bare flag) → `"pre-release": "true"`

## Step 5 — Check for an already-running workflow

Don't re-trigger if one is already in flight.

```bash
gh api "repos/<owner>/<repo>/actions/workflows/<workflow>/runs?per_page=20" \
  --jq '[.workflow_runs[] | select(.status != "completed")][0].id // empty'
```

## Step 6 — Trigger the workflow

```bash
gh api -X POST "repos/<owner>/<repo>/actions/workflows/<workflow>/dispatches" \
  -f ref=<branch> -f 'inputs[tag]=v0.0.8' -f 'inputs[pre-release]=true'
```

One `-f 'inputs[<name>]=<value>'` per input (`-f` keeps values as strings); none when the workflow takes no inputs. Success is an empty 204.

Errors:
- **403 / "Resource not accessible"** — the credential lacks `Actions: write` (see Step 0).
- **404 / 422** — bad `ref` (branch not pushed?) or an input that doesn't match the workflow's declared inputs. Re-check Steps 1 and 3.

Then resolve the new run id — it takes a few seconds to register, so retry a couple of times:

```bash
gh api "repos/<owner>/<repo>/actions/workflows/<workflow>/runs?branch=<branch>&event=workflow_dispatch&per_page=1" \
  --jq '.workflow_runs[0].id'
```

## Step 7 — Monitor the run to completion

Snapshot the run: `gh api "repos/<owner>/<repo>/actions/runs/<run_id>"`. If `status == "completed"`, skip to Step 8.

If it's still running, arm a `Monitor` that emits on status transitions and **end your turn**.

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
3. Re-run this skill with the same or corrected inputs.

Only ask the user for input when the fix genuinely requires a decision (e.g. choosing a new version number). Otherwise fix and retry autonomously. Do NOT loop polling on a failure — stop after reporting and let the user direct.

## Notes

- Every GitHub Actions operation — trigger, run lookup, status, logs — goes through `gh api`.
- The `Monitor` is session-bound. If the session ends before the run completes, re-run `/action-run` — Step 5 detects the active run and resumes monitoring.
