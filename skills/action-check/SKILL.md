---
name: action-check
description: Check the latest GitHub Actions workflow run result through the `gh` CLI, falling back to the GitHub MCP server's actions toolset when `gh` has no access. Use when the user asks to check, inspect, or view the status of a workflow run (e.g. "/action-check pypi publish", "/action-check test"). Needs an authenticated gh CLI, or the github MCP server bundled with this plugin (requires GH_TOKEN).
---

# Action Check Skill

Check the latest run of a GitHub Actions workflow, monitor it if still in progress, report the result, and fix failures automatically — driven through the `gh` CLI (`gh api`), falling back to the GitHub MCP server's **actions** toolset (`mcp__plugin_devpowers_github__actions_*`, `mcp__plugin_devpowers_github__get_job_logs`) when `gh` has no access to the repo.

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

## Step 0 — Pick GitHub access: `gh` CLI first, MCP fallback

Resolve `owner/repo` (Step 1) first, then probe the `gh` CLI:

```bash
gh api "repos/<owner>/<repo>/actions/runs?per_page=1" --jq .total_count
```

- **Probe prints a number** — use `gh` for every step below. Stick to `gh api` (REST): some sessions block GraphQL, which breaks porcelain like `gh run list`.
- **Probe fails** (no `gh`, not authenticated, 403/404 — e.g. the repo isn't attached to a cloud session) — fall back to the **actions** toolset of the `github` MCP server bundled with this plugin (`.mcp.json` loads it as `mcp__plugin_devpowers_github__*`; the `X-MCP-Toolsets: all` header turns the actions tools on).
- **MCP tools missing too** — the bundled server didn't connect, almost always because `GH_TOKEN` isn't set (it authenticates with `Bearer ${GH_TOKEN}`). Tell the user to either run `gh auth login`, or `export GH_TOKEN=<pat>` and restart Claude Code (or run `/reload-plugins`), then re-invoke `/action-check`. Stop.

Reading runs only needs **Actions: read** (classic `repo` scope / fine-grained `Actions: read`).

**MCP tool shape:** the hosted server groups Actions operations into method-based tools — `mcp__plugin_devpowers_github__actions_list` (methods `list_workflows`, `list_workflow_runs`, `list_workflow_jobs`), `mcp__plugin_devpowers_github__actions_get` (`get_workflow_run`), and the standalone `mcp__plugin_devpowers_github__get_job_logs`. Server versions may rename these or shift methods; map the intent below to whatever `github` actions tools your session actually exposes, and read each tool's registered schema for exact filter/pagination parameters.

Each step below gives the `gh` call first, then the MCP call for the fallback.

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

MCP fallback: call `mcp__plugin_devpowers_github__actions_list` with method `list_workflow_runs`, `owner`, `repo`, `resource_id: "<workflow>"` (the file name), newest first (per-page 1 via the tool's pagination params). If no runs come back, tell the user no runs exist for `<workflow>` and stop.

Otherwise cache the run `id`, `status`, and `conclusion`, and surface the run number, head branch, title, and URL.

## Step 4 — Monitor if in progress

If `status != "completed"`, arm a `Monitor` that emits on status transitions and **end your turn**. A `Monitor` runs a shell command and can't invoke MCP tools mid-loop, so it polls the REST run endpoint from the shell.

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

On the MCP fallback, replace the `gh api` line with the same REST call via `curl` and the `$GH_TOKEN` the MCP server authenticates with (confirm it's set first):

```bash
  s=$(curl -fsSL -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/<owner>/<repo>/actions/runs/<run_id>" || true)
```

The emitted line carries `status` and `conclusion`, covering the success **and** failure terminal states. Print a one-line "watching run #<run_id> via Monitor — will report when it completes" status and end your turn. When the notification arrives, re-read the run — `gh api "repos/<owner>/<repo>/actions/runs/<run_id>"` (MCP: `mcp__plugin_devpowers_github__actions_get` method `get_workflow_run`, `resource_id: "<run_id>"`) — for the final `conclusion` and act per Step 5. If the user cancels mid-watch, use `TaskStop` with the Monitor's task ID.

If `status == "completed"` already, go straight to Step 5.

## Step 5 — Report result and handle failures

**On `conclusion == "success"`** — report the run URL (`https://github.com/<owner>/<repo>/actions/runs/<run_id>`) and stop.

**On failure** (`failure` / `cancelled` / `timed_out`) — fetch the failed job logs.

With `gh`:

```bash
for j in $(gh api "repos/<owner>/<repo>/actions/runs/<run_id>/jobs" --jq '.jobs[] | select(.conclusion | IN("failure","cancelled","timed_out")) | .id'); do
  gh api "repos/<owner>/<repo>/actions/jobs/$j/logs" | tail -50
done
```

MCP fallback: call `mcp__plugin_devpowers_github__get_job_logs` with:
- `owner`, `repo`
- `run_id: <run_id>`
- `failed_only: true`
- `return_content: true`
- `tail_lines: 50` (adjust as needed)

Present a tight summary (failed step name + the key error lines), not the full dump.

Then:
1. Fix the root cause (failing tests, bad inputs, version conflicts).
2. Commit and push fixes if needed.
3. Use `/action-run` to trigger a new run.

Only ask the user for input when the fix genuinely requires a decision. Otherwise fix and retry autonomously. Do NOT loop polling on a failure — stop after reporting and let the user direct.

## Notes

- Every GitHub Actions read — run lookup, status, logs — goes through `gh api` when the Step 0 probe passes, else through the MCP actions toolset. The Step 4 `Monitor` always polls from the shell (`gh api`, or `curl` with `$GH_TOKEN` on the MCP fallback) because a `Monitor` can't call MCP tools mid-loop.
- This skill only observes and reports — it never triggers runs. Use `/action-run` to start one.
