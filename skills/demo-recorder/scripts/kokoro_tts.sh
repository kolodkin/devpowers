#!/usr/bin/env bash
# kokoro_tts.sh <voice> <out.wav> "<text>"            one line
# kokoro_tts.sh <voice> <narration.json> <out.wav>    whole timed script
# kokoro_tts.sh <voice> --lines <lines.json> <dir>    each text of a JSON array, as <dir>/0.wav, 1.wav, …
# Speed via KOKORO_SPEED (default 1.08).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV="${KOKORO_ENV:-$HOME/.kokoro-tts/.kokoro-env}"
[ -f "$ENV/ready" ] || bash "$HERE/kokoro_setup.sh"
export VIRTUAL_ENV="$ENV"
[ "${2##*.}" != json ] || set -- "$1" --script "$2" "$3"
"$ENV/bin/python" "$HERE/kokoro_tts.py" "$@" 2>&1 | grep -vE 'Warning|warn|dropout|weight_norm|Defaulting'
