#!/usr/bin/env bash
# kokoro_tts.sh <voice> <narration.json> <out.wav>   whole timed script
# kokoro_tts.sh <voice> <out.wav> "<text>"           one line
# Speed via KOKORO_SPEED (default 1.08).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV="${KOKORO_ENV:-$HOME/.kokoro-tts/.kokoro-env}"
[ -x "$ENV/bin/python" ] || bash "$HERE/kokoro_setup.sh"
export VIRTUAL_ENV="$ENV"
if [ "${2##*.}" = "json" ]; then
  "$ENV/bin/python" "$HERE/kokoro_tts.py" "$1" --script "$2" "$3" 2>&1 | grep -vE 'Warning|warn|dropout|weight_norm|Defaulting'
else
  "$ENV/bin/python" "$HERE/kokoro_tts.py" "$1" "$2" "$3" 2>&1 | grep -vE 'Warning|warn|dropout|weight_norm|Defaulting'
fi
