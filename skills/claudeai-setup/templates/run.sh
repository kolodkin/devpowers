#!/usr/bin/env bash
# Start (or stop) the local backing services. Each claudeai/setup_<svc>.sh is
# idempotent: it reuses a server already listening, installs into .cache/ when
# the binary is missing, then starts it. Processes do not survive a container
# suspend/resume, so run this at the start of each session.
#
# Every service is opt-in: services serve different test groups, so start only
# what the task needs. No flags prints the service table.
#
# Usage:
#   claudeai/run.sh --<svc> ...        # start these, in dependency order
#   claudeai/run.sh stop [--<svc> ...] # stop all, or only these, in reverse order
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$ROOT/claudeai/_guard.sh"

# EDIT: one entry per claudeai/setup_<svc>.sh, dependencies first, with the
# port and the tests it serves (shown by the usage table).
SERVICES=(__SVC__)
declare -A PORT=([__SVC__]=__PORT__)
declare -A PURPOSE=([__SVC__]="__PURPOSE__")

log() { printf '\033[32m[run]\033[0m %s\n' "$*"; }
usage() {
  {
    echo "usage: $0 --<svc> ...  |  $0 stop [--<svc> ...]"
    printf '  %-16s %-6s %s\n' flag port "for"
    for svc in "${SERVICES[@]}"; do
      printf '  %-16s %-6s %s\n' "--${svc//_/-}" "${PORT[$svc]}" "${PURPOSE[$svc]}"
    done
  } >&2
  exit 2
}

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
# Start needs a pick; stop without one stops all.
[ "$action" = stop ] || ((${#picked[@]})) || usage
# Flags pick services; SERVICES keeps its dependency order whatever the flag order.
if ((${#picked[@]})); then
  all=("${SERVICES[@]}") SERVICES=()
  for svc in "${all[@]}"; do [[ " ${picked[*]} " == *" $svc "* ]] && SERVICES+=("$svc"); done
fi

if [ "$action" = stop ]; then
  for ((i = ${#SERVICES[@]} - 1; i >= 0; i--)); do
    "$ROOT/claudeai/setup_${SERVICES[i]}.sh" stop || true   # keep stopping the rest
  done
  log "stopped: ${SERVICES[*]}"
  exit 0
fi

for svc in "${SERVICES[@]}"; do
  "$ROOT/claudeai/setup_$svc.sh"
done
log "up: ${SERVICES[*]}"

# EDIT: steps that need several services up (e.g. schema migrations), run only
# when all of them are in SERVICES. Source env.sh here, after the start loop:
# it exports only the endpoints that answer now. Delete if there are none.
# [[ " ${SERVICES[*]} " == *" db_a "* && " ${SERVICES[*]} " == *" db_b "* ]] || exit 0
# . "$ROOT/claudeai/env.sh"
# __MIGRATE_CMD__
