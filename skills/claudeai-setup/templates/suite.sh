#!/usr/bin/env bash
# Run the __SUITE__ suite the way __CI_WORKFLOW__ does, in one command. Same
# steps and env as the workflow; each step reuses what is already up, so a
# rerun is cheap. `stop` tears down what it started.
#
# Session differences from CI (EDIT: keep this list true):
#   - docker.io pulls go to mirror.gcr.io first: Docker Hub rate-limits the
#     session's shared egress IP (429).
#   - Build containers do not trust the session proxy CA, so pip/Maven inside
#     `docker build` fail TLS. __HOW_THIS_SCRIPT_WORKS_AROUND_IT__
#
# Usage:
#   claudeai/__SUITE__.sh [test args]   # test args replace the default selection
#   claudeai/__SUITE__.sh stop
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$ROOT/claudeai/_guard.sh"
CACHE="$ROOT/.cache"
DIR="$CACHE/__SUITE__"
log() { printf '\033[36m[__SUITE__]\033[0m %s\n' "$*"; }
die() { printf '\033[31m[__SUITE__] error:\033[0m %s\n' "$*" >&2; exit 1; }

if [ "${1:-}" = "stop" ]; then
  # EDIT: stop what the steps below start, in reverse.
  "$ROOT/claudeai/run.sh" stop --__SVC__
  [ -s /var/run/docker.pid ] && kill "$(cat /var/run/docker.pid)" 2>/dev/null || true
  exit 0
fi

mkdir -p "$DIR"
"$ROOT/claudeai/run.sh" --__SVC__

# dockerd is installed but not running; privileged containers work. The first
# start after a container restart can time out on its containerd: retry once.
start_dockerd() {
  setsid dockerd --registry-mirror=https://mirror.gcr.io </dev/null >"$CACHE/dockerd.log" 2>&1 &
  for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && return 0; sleep 1; done
  return 1
}
docker info >/dev/null 2>&1 || start_dockerd || start_dockerd || die "dockerd not ready (see $CACHE/dockerd.log)"

# EDIT: the workflow's steps, each idempotent. A long-lived container you run
# gets the session CA mounted, e.g. buildkitd:
#   docker run -d --name buildkitd --privileged --network host \
#     -v /root/.ccr/ca-bundle.crt:/etc/ssl/certs/ca-certificates.crt:ro \
#     -v "$DIR/buildkit:/etc/buildkit" moby/buildkit:__VERSION__
# with $DIR/buildkit/buildkitd.toml:
#   [registry."docker.io"]
#     mirrors = ["mirror.gcr.io"]

# EDIT: the workflow's env and test command; default selection when no args.
args=("$@")
((${#args[@]})) || args=(__DEFAULT_ARGS__)
exec __TEST_COMMAND__ "${args[@]}"
