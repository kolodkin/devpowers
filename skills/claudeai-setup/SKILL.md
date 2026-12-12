---
name: claudeai-setup
description: Use when a project needs its backing services (databases, object stores, queues, daemons) runnable inside the Claude Code web (cloud) container instead of CI's Docker services - e.g. "/claudeai-setup", "set up claudeai-run", "add redis to claudeai", "make the CI services run in the cloud session", or tests fail there because a service CI provides is missing.
---

# claudeai-setup

Scaffolds a project's `claudeai/` scripts and its project-level `claudeai-run`
skill, so a cloud session can start the services CI gets from Docker.

## Arguments

```
/claudeai-setup [service ...]
```

- **service** (optional, repeatable) — services to set up. Omitted: derive
  them from the project's CI (step 1).

## What it produces

| File                                   | From template                     | Role                                                        |
|----------------------------------------|-----------------------------------|-------------------------------------------------------------|
| `claudeai/_guard.sh`                   | `templates/_guard.sh` (as is)     | Refuses to run outside the web container                    |
| `claudeai/setup_<svc>.sh`              | `templates/setup_service.sh`      | One per service: reuse, install, start, `stop`              |
| `claudeai/run.sh`                      | `templates/run.sh`                | Only entry point: start `--<svc>`, `stop` in reverse        |
| `claudeai/env.sh`                      | `templates/env.sh`                | Exports endpoints of the services that answer               |
| `claudeai/setup_k3s.sh`                | `templates/setup_k3s.sh`          | Only if tests need Kubernetes                               |
| `claudeai/<suite>.sh`                  | `templates/suite.sh`              | One per CI suite with its own workflow (e.g. k8s e2e)       |
| `.claude/skills/claudeai-run/SKILL.md` | `templates/claudeai-run.SKILL.md` | Tells future sessions how to start and use them             |

Keep this shape. There is no `claudeai/setup.sh`: `run.sh` installs whatever
is missing, so first-time setup and per-session restart are one command. Each
template marks its project-specific parts with `# EDIT:` and
`__PLACEHOLDER__`; change those and leave the rest.

## 1. Find the services

- If `claudeai/` already exists, read it and only add or fix what is asked.
  Never regenerate working scripts.
- Services named by the user win. Otherwise read the CI the tests run under:
  `services:` blocks and composite actions in `.github/workflows/`, and any
  `docker-compose*.y*ml` the workflows use.
- Per service, record: image and **version**, port, credentials, databases or
  buckets created, and the env vars the tests read to reach it.
- No CI, or it is unclear which services the tests need: ask the user, one
  question.

## 2. Pick an install method per service

The web container runs as root. `dockerd` is installed but not running, and
privileged containers work, but Docker Hub returns 429 on the shared egress
IP and containers do not trust the session proxy CA (section 4). So for a
plain service, in order of preference:

1. Already installed — check with `command -v` and e.g.
   `ls /usr/lib/postgresql/*/bin`.
2. A standalone binary or tarball from the vendor, into `.cache/<svc>/`.
3. `apt-get install` (run `apt-get update` first: a fresh container has an
   empty package list).
4. Build from source, only when nothing is published.

Fetch the download URL once before writing it into a script. A blocked host
is the environment's network policy: tell the user which host to allow, do
not work around it.

## 3. Write the scripts

Copy the templates into `claudeai/`, fill them in, `chmod +x` all but
`_guard.sh` and `env.sh` (both sourced). Per service, match CI: same version, port, credentials.

- **Server refuses to run as root** (Postgres, MySQL): run it as its system
  user with `runuser -u <user> --`, and `chown` its data dir and log.
- **Server forks or daemonizes**: the pid recorded by the template is then
  the launcher's. Disable forking, or use the server's own pid file and stop
  command.
- **Port clashes between services**: move one and say so in a comment.
- **Post-start steps for one service** (create a database or bucket, reset
  per-run state such as an empty repo): the slot at the end of that service's
  script, idempotent. It runs on every `run.sh`, also when the server was
  already up.
- **Steps that need several services** (schema migrations): the slot in
  `run.sh`, after the start loop, run only when all of them were selected.
- **Tests need connection env vars**: `claudeai/env.sh` exports each endpoint
  only while its service answers and unsets it otherwise, so tests fall back
  instead of hitting a dead port after a partial start. Credentials and paths
  a `setup_<svc>.sh` needs before its service is up stay unconditional.
  `run.sh` sources it after the start loop, before multi-service steps, never
  at the top.
- **No "start all"**: services serve different test groups. Every service is
  a `run.sh` flag with its port and purpose; no flags prints that table and
  exits 2. `stop` with no flags still stops all.

Add `.cache/` to `.gitignore`.

## 4. Docker, Kubernetes and CI suites

Only when the tests need them.

- **dockerd**: start by hand, `setsid dockerd --registry-mirror=https://mirror.gcr.io &`.
  The first start after a container restart can time out on its containerd:
  retry once, waiting up to 60s each time (`templates/suite.sh`).
- **Docker Hub 429**: mirror.gcr.io first everywhere. dockerd
  `--registry-mirror`; buildkitd.toml `[registry."docker.io"] mirrors = ["mirror.gcr.io"]`;
  k3s `registries.yaml` mirrors `docker.io` to `https://mirror.gcr.io`.
- **Session proxy CA**: build containers (`docker build`, buildkitd) do not
  trust `/root/.ccr/ca-bundle.crt`, so pip, Maven etc. inside them fail TLS.
  Mount it into long-lived containers you run:
  `-v /root/.ccr/ca-bundle.crt:/etc/ssl/certs/ca-certificates.crt:ro`. For a
  Dockerfile you can't edit, download the wheels on the host into the local
  package index the build points at.
- **Kubernetes**: `templates/setup_k3s.sh`, native k3s. k3s in Docker fails
  (nested runc). It carries three fixes: a containerd drop-in with
  `restrict_oom_score_adj = true` (the sandbox refuses a negative
  `oom_score_adj`), `--kubelet-arg=fail-cgroupv1=false` (cgroup v1), and the
  node IP in `NO_PROXY` (else `kubectl logs/exec` fail with EOF). Keep it
  opt-in: a chart's NodePorts can clash with local database ports.
- **A CI suite with its own workflow** (k8s e2e, browser e2e): one
  `claudeai/<suite>.sh` from `templates/suite.sh` that mirrors the workflow's
  steps and env, is idempotent, has `stop`, and lists in its header where it
  differs from CI.

## 5. Verify

```bash
claudeai/run.sh                      # prints the service table, exits 2
claudeai/run.sh --<svc> --<svc2>     # installs, ends with "[run] up: <svc> <svc2>"
claudeai/run.sh stop                 # stops all
claudeai/run.sh --<svc>              # restarts from the installed state, no downloads
claudeai/run.sh --<svc>              # second run: "already up"
(. claudeai/env.sh; env | grep <VAR>)   # only the running service's endpoint
```

Then run one test that needs the services, the way CI runs it. Report any
step that did not pass with its `.cache/<svc>.log` output; do not write the
project skill for services that never came up.

## 6. Write the project skill

Fill `templates/claudeai-run.SKILL.md` into
`.claude/skills/claudeai-run/SKILL.md`: one numbered line per service with
its flag, port, credentials and the tests it serves, the exact test command
from step 5, and one line per `claudeai/<suite>.sh`.
