#!/usr/bin/env bash
# Confirms that both models run on this GPU. Does not touch your screen or mouse.
#   scripts/check-models.sh                     mouse model only
#   scripts/check-models.sh pt-BR voice.wav     also transcribes a recording
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$ROOT/scripts/data-dir.sh"
cd "$ROOT"
export HF_HOME="$DATA/models" HF_HUB_OFFLINE=1
export USE_HUB_KERNELS=NO   # stops transformers from fetching extra code
LOG="$(mktemp)"
trap 'rm -f "$LOG"' EXIT
run() { "$@" 2>"$LOG" || { cat "$LOG" >&2; exit 1; }; }
echo "== Mouse (Dexter)"
run "$DATA/.venvs/dexter-server/bin/python" scripts/check_dexter.py
if [ $# -ge 2 ]; then
  echo "== Speech (Nemotron)"
  run "$DATA/.venvs/speech/bin/python" scripts/check_speech.py "$@"
fi
