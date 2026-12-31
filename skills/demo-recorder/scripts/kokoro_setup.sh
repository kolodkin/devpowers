#!/usr/bin/env bash
# One-time setup of the Kokoro text-to-speech env behind `say:` steps. Safe to rerun.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV="${KOKORO_ENV:-$HOME/.kokoro-tts/.kokoro-env}"
if [ "$(uname)" = Darwin ]; then
  command -v brew >/dev/null || { echo "Homebrew is required"; exit 1; }
  command -v ffmpeg >/dev/null || brew install -q ffmpeg
  # kokoro_tts.py loads this copy
  [ -f "$(brew --prefix)/lib/libespeak-ng.1.dylib" ] || brew install -q espeak-ng
  command -v uv >/dev/null || brew install -q uv
fi
command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/"; exit 1; }
# kokoro has no wheels for Python 3.13+ yet
[ -x "$ENV/bin/python" ] || uv venv -q --python 3.12 "$ENV"
export VIRTUAL_ENV="$ENV"
uv pip install -q kokoro soundfile
# downloads the Kokoro and spaCy models now, not in the first recording
"$ENV/bin/python" "$HERE/kokoro_tts.py" af_heart "$ENV/check.wav" "Setup complete."
touch "$ENV/ready" # last, so an interrupted setup runs again
echo "kokoro ready: $ENV"
