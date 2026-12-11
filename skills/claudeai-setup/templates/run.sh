#!/usr/bin/env bash
# Start (or stop) the local backing services. Each claudeai/setup_<svc>.sh is
# idempotent: it reuses a server already listening, installs into .cache/ when
# the binary is missing, then starts it. Processes do not survive a container
# suspend/resume, so run this at the start of each session.
#
# Usage:
#   claudeai/run.sh                   # start all, in dependency order
#   claudeai/run.sh --<svc> ...       # start only these (same order)
#   claudeai/run.sh stop [--<svc> ...] # stop all, or only these, in reverse order
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$ROOT/claudeai/_guard.sh"

# EDIT: one entry per claudeai/setup_<svc>.sh, dependencies first.
SERVICES=(__SERVICES__)

log() { printf '\033[32m[run]\033[0m %s\n' "$*"; }
usage() { echo "usage: $0 [start|stop] [--<svc> ...]; svc: ${SERVICES[*]//_/-}" >&2; exit 2; }

action=start picked=()
for arg in "$@"; do
  case "$arg" in
    start|stop) action="$arg" ;;
    --?*) svc="${arg#--}"; svc="${svc//-/_}"
          [[ " ${SERVICES[*]} " == *" $svc "* ]] || usage
          picked+=("$svc") ;;
    *) usage ;;
  esac
done
# Flags pick services; SERVICES keeps its dependency order whatever the flag order.
if ((${#picked[@]})); then
  all=("${SERVICES[@]}") SERVICES=()
  for svc in "${all[@]}"; do [[ " ${picked[*]} " == *" $svc "* ]] && SERVICES+=("$svc"); done
fi

case "$action" in
  stop)
    for ((i = ${#SERVICES[@]} - 1; i >= 0; i--)); do
      "$ROOT/claudeai/setup_${SERVICES[i]}.sh" stop || true   # keep stopping the rest
    done
    log "stopped: ${SERVICES[*]}"
    exit 0
    ;;
esac

for svc in "${SERVICES[@]}"; do
  "$ROOT/claudeai/setup_$svc.sh"
done

# EDIT: steps that need several services up (e.g. schema migrations), run only
# when all of them are in SERVICES. Delete if there are none.

log "up: ${SERVICES[*]}"
