#!/usr/bin/env bash
# Ensure a local k3s cluster is running for __PURPOSE__. Reuses one already up;
# otherwise downloads k3s (and Helm) into .cache/k3s/ once and starts it.
# kubectl and helm land in .cache/k3s/; the kubeconfig is .cache/k3s/kubeconfig.yaml.
#
# Native k3s only: k3s inside Docker fails (nested runc). Keep it opt-in in
# run.sh: a test chart's NodePorts can clash with local database ports.
#
# Usage:
#   claudeai/setup_k3s.sh          # ensure the cluster is up
#   claudeai/setup_k3s.sh stop     # stop it and its pods
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$ROOT/claudeai/_guard.sh"
DIR="$ROOT/.cache/k3s"
PIDFILE="$DIR/k3s.pid"
LOG="$ROOT/.cache/k3s.log"
export KUBECONFIG="$DIR/kubeconfig.yaml"

log() { printf '\033[35m[k3s]\033[0m %s\n' "$*"; }
die() { printf '\033[31m[k3s] error:\033[0m %s\n' "$*" >&2; exit 1; }
up() { "$DIR/kubectl" get --raw=/readyz >/dev/null 2>&1; }
killtree() { for p in "$@"; do killtree $(pgrep -P "$p"); kill -9 "$p" 2>/dev/null || true; done; }

if [ "${1:-}" = "stop" ]; then
  if [ -s "$PIDFILE" ] && kill "$(cat "$PIDFILE")" 2>/dev/null; then log "stopped"; else log "nothing to stop"; fi
  rm -f "$PIDFILE"
  # Pods outlive the server in their containerd shims.
  killtree $(pgrep -f "containerd-shim.* -address /run/k3s/containerd/" || true)
  exit 0
fi

if up; then log "already up"; exit 0; fi

mkdir -p "$DIR/data/agent/etc/containerd/config-v3.toml.d"
if [ ! -x "$DIR/k3s" ]; then
  # EDIT: pin K3S_VERSION to CI's; default is the stable channel.
  version="${K3S_VERSION:-$(curl -fs -o /dev/null -w '%{redirect_url}' https://update.k3s.io/v1-release/channels/stable | sed 's#.*/##')}"
  curl -fL --progress-bar -o "$DIR/k3s.tmp" "https://github.com/k3s-io/k3s/releases/download/${version/+/%2B}/k3s"
  chmod +x "$DIR/k3s.tmp" && mv "$DIR/k3s.tmp" "$DIR/k3s"
  ln -sf k3s "$DIR/kubectl"
  log "installed $("$DIR/k3s" --version | head -1)"
fi
# EDIT: Helm pinned to CI's; delete if the tests do not use Helm.
if [ ! -x "$DIR/helm" ]; then
  curl -fsSL "https://get.helm.sh/helm-${HELM_VERSION:-__HELM_VERSION__}-linux-amd64.tar.gz" \
    | tar -xzO linux-amd64/helm >"$DIR/helm.tmp"
  chmod +x "$DIR/helm.tmp" && mv "$DIR/helm.tmp" "$DIR/helm"
  log "installed helm $("$DIR/helm" version --short)"
fi

# The sandbox refuses a negative oom_score_adj, which runc sets on every pod;
# this caps it at the server's own.
printf "version = 3\n[plugins.'io.containerd.cri.v1.runtime']\n  restrict_oom_score_adj = true\n" \
  >"$DIR/data/agent/etc/containerd/config-v3.toml.d/oom.toml"
# Docker Hub rate-limits the session's shared egress IP (429): mirror.gcr.io
# first, Docker Hub as containerd's fallback. EDIT: add CI's local registries.
cat >"$DIR/registries.yaml" <<'YAML'
mirrors:
  docker.io:
    endpoint:
      - "https://mirror.gcr.io"
YAML

# The apiserver reaches the kubelet on the node IP; through the session proxy
# kubectl logs/exec fail with EOF. fail-cgroupv1=false: the container has cgroup v1.
# EDIT: CI's extra server flags (e.g. --service-node-port-range).
np="${NO_PROXY:-},$(hostname -I | xargs | tr ' ' ',')"
log "starting"
NO_PROXY="$np" no_proxy="$np" setsid "$DIR/k3s" server --disable=traefik \
  --data-dir="$DIR/data" --private-registry="$DIR/registries.yaml" \
  --write-kubeconfig="$KUBECONFIG" --write-kubeconfig-mode=600 \
  --kubelet-arg=fail-cgroupv1=false </dev/null >"$LOG" 2>&1 &
echo $! >"$PIDFILE"

for _ in $(seq 1 120); do up && "$DIR/kubectl" -n kube-system get deploy/coredns >/dev/null 2>&1 && break; sleep 1; done
"$DIR/kubectl" wait --for=condition=Ready node --all --timeout=120s >/dev/null \
  && "$DIR/kubectl" -n kube-system rollout status deploy/coredns --timeout=180s >/dev/null \
  || die "not ready (see $LOG)"
log "up (KUBECONFIG=$KUBECONFIG)"
