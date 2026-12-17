#!/usr/bin/env bash
# One-time setup of the Kokoro text-to-speech env behind `say:` steps. Safe to rerun.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ENV="${KOKORO_ENV:-$HOME/.kokoro-tts/.kokoro-env}"
if [ "$(uname)" = Darwin ]; then
  command -v brew >/dev/null || { echo "Homebrew is required"; exit 1; }
  command -v ffmpeg >/dev/null || brew install -q ffmpeg
  # the espeak data path bundled with the Python package is broken on macOS
  [ -f /opt/homebrew/lib/libespeak-ng.1.dylib ] || brew install -q espeak-ng
  command -v uv >/dev/null || brew install -q uv
fi
command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/"; exit 1; }
# kokoro has no wheels for Python 3.13+ yet
[ -x "$ENV/bin/python" ] || uv venv -q --python 3.12 "$ENV"
VIRTUAL_ENV="$ENV" uv pip install -q kokoro soundfile
# First run downloads the Kokoro model and a spaCy model; do it now.
VIRTUAL_ENV="$ENV" "$ENV/bin/python" "$HERE/kokoro_tts.py" af_heart "$ENV/check.wav" "Setup complete." \
  && echo "kokoro ready: $ENV"
