#!/usr/bin/env bash
# Installs the software that runs the local models. No sudo needed.
# Everything stays in this project: .venvs/ (Python packages) and vendor/ (Dexter).
# Package downloads are cached in ~/.cache/uv. Safe to run again.
#
# Two separate environments, because Dexter pins transformers 5.3.0
# and the speech model needs 5.13 or newer.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEXTER_COMMIT=4ae1320
# Dexter supports only Python 3.13. Without it on the system, uv downloads one into .venvs/python.
PY="$(command -v python3.13 || true)"
BOOT="${PY:-$(command -v python3 || true)}"
[ -n "$BOOT" ] || { echo "Error: Python 3 is needed to start (sudo apt install python3)." >&2; exit 1; }
export UV_PYTHON_INSTALL_DIR="$ROOT/.venvs/python"

cd "$ROOT"

# The environments hold this folder's path inside them. After the project moves they are made again
# (quickly: the downloads stay in ~/.cache/uv). Older installs have no .venvs/.root: read it from a script.
was="$(cat .venvs/.root 2>/dev/null || { head -1 .venvs/app/bin/pytest 2>/dev/null | sed -n 's|^#!\(.*\)/\.venvs/app/bin/python$|\1|p'; } || true)"
if [ -n "$was" ] && [ "$was" != "$ROOT" ]; then
  echo "== The project moved from $was: making its environments again"
  rm -rf .venvs/app .venvs/speech .venvs/dexter-server .venvs/tools .venvs/python
fi
mkdir -p .venvs vendor

# Without an NVIDIA card speech runs on the processor, and the mouse model (seconds per look there) is left out.
NVIDIA=0
[ -e /proc/driver/nvidia/version ] && NVIDIA=1

echo "== uv (package installer)"
if [ ! -x .venvs/tools/bin/uv ]; then
  rm -rf .venvs/tools
  "$BOOT" -m venv .venvs/tools 2>/dev/null || {
    echo "Error: Python cannot make environments here. Install its venv module: sudo apt install python3-venv" >&2; exit 1; }
  .venvs/tools/bin/pip install -q uv
fi
UV="$ROOT/.venvs/tools/bin/uv"

if [ -z "$PY" ]; then
  echo "== Python 3.13 (into .venvs/python: this system has $("$BOOT" --version 2>&1))"
  "$UV" python install -q 3.13
  PY="$("$UV" python find --managed-python 3.13)"
fi

if [ "$NVIDIA" = 1 ]; then
  echo "== Dexter source"
  [ -d vendor/dexter/.git ] || git clone -q https://github.com/Steelman-Labs/dexter vendor/dexter
  git -C vendor/dexter checkout -q "$DEXTER_COMMIT"

  echo "== Dexter server (mouse model)"
  (cd vendor/dexter/src/server && UV_PROJECT_ENVIRONMENT="$ROOT/.venvs/dexter-server" "$UV" sync --no-dev --python "$PY")
else
  echo "== No NVIDIA card: skipping the mouse model. Clicks go by the names on the screen."
fi

echo "== Dexter client (screen capture and input)"
[ -x .venvs/app/bin/python ] || "$UV" venv -q --python "$PY" .venvs/app
"$UV" pip install -q --python .venvs/app/bin/python -r "$ROOT/scripts/app-requirements.txt"

echo "== Speech model"
[ -x .venvs/speech/bin/python ] || "$UV" venv -q --python "$PY" .venvs/speech
if [ "$NVIDIA" = 0 ]; then   # the processor-only build is a few GB smaller
  "$UV" pip install -q --python .venvs/speech/bin/python --index-url https://download.pytorch.org/whl/cpu torch
fi
"$UV" pip install -q --python .venvs/speech/bin/python \
  "transformers>=5.13,<6" torch accelerate librosa soundfile numpy

echo "$ROOT" > .venvs/.root
echo "Setup finished."
