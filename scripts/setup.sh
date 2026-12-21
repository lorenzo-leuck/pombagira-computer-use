#!/usr/bin/env bash
# Installs the software that runs the local models. No sudo needed.
# Everything goes into the data folder: .venvs/ (Python packages) and vendor/ (Dexter). In a clone that is the
# project itself; where the project cannot be written, as in /opt, it is ~/.local/share/pombagira (data-dir.sh).
# Package downloads are cached in ~/.cache/uv. Safe to run again.
# The window reads the "== name: text" lines and uv's own to show the progress (src/pombagira/progress.py).
#
# Two separate environments, because Dexter pins transformers 5.3.0
# and the speech model needs 5.13 or newer.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$ROOT/scripts/data-dir.sh"
DEXTER_COMMIT=4ae1320
# Dexter supports only Python 3.13. Without it on the system, uv downloads one into .venvs/python.
PY="$(command -v python3.13 || true)"
BOOT="${PY:-$(command -v python3 || true)}"
[ -n "$BOOT" ] || { echo "Error: Python 3 is needed to start (sudo apt install python3)." >&2; exit 1; }
export UV_PYTHON_INSTALL_DIR="$DATA/.venvs/python"

mkdir -p "$DATA"
cd "$DATA"

# The environments hold the data folder's path inside them. After the project moves they are made again
# (quickly: the downloads stay in ~/.cache/uv). Older installs have no .venvs/.root: read it from a script.
was="$(cat .venvs/.root 2>/dev/null || { head -1 .venvs/app/bin/pytest 2>/dev/null | sed -n 's|^#!\(.*\)/\.venvs/app/bin/python$|\1|p'; } || true)"
if [ -n "$was" ] && [ "$was" != "$DATA" ]; then
  echo "== The project moved from $was: making its environments again"
  rm -rf .venvs/app .venvs/speech .venvs/dexter-server .venvs/tools .venvs/python
fi
mkdir -p .venvs vendor

# Without an NVIDIA card speech runs on the processor, and the mouse model (seconds per look there) is left out.
NVIDIA=0
[ -e /proc/driver/nvidia/version ] && NVIDIA=1

plan="uv"
[ -n "$PY" ] || plan+=" python"
[ "$NVIDIA" = 0 ] || plan+=" dexter dexter-server"
echo "== plan: $plan app speech"
touch .venvs/.installing      # gone only at the end: a stopped installation must not look finished

echo "== uv: package installer"
if [ ! -x .venvs/tools/bin/uv ]; then
  rm -rf .venvs/tools
  "$BOOT" -m venv .venvs/tools 2>/dev/null || {
    echo "Error: Python cannot make environments here. Install its venv module: sudo apt install python3-venv" >&2; exit 1; }
  .venvs/tools/bin/pip install -q uv
fi
UV="$DATA/.venvs/tools/bin/uv"

if [ -z "$PY" ]; then
  echo "== python: Python 3.13 (into .venvs/python: this system has $("$BOOT" --version 2>&1))"
  "$UV" python install 3.13
  PY="$("$UV" python find --managed-python 3.13)"
fi

if [ "$NVIDIA" = 1 ]; then
  echo "== dexter: Dexter source"
  if ! git -C vendor/dexter checkout -q "$DEXTER_COMMIT" 2>/dev/null; then      # not here, or cut off halfway
    rm -rf vendor/dexter.new
    git clone -q https://github.com/Steelman-Labs/dexter vendor/dexter.new
    git -C vendor/dexter.new checkout -q "$DEXTER_COMMIT"
    [ ! -e vendor/dexter ] || mv vendor/dexter "vendor/dexter.old-$(date +%s)"      # may hold somebody's changes
    mv vendor/dexter.new vendor/dexter
  fi

  echo "== dexter-server: packages for the mouse model"
  (cd vendor/dexter/src/server && UV_PROJECT_ENVIRONMENT="$DATA/.venvs/dexter-server" "$UV" sync --no-dev --python "$PY")
else
  echo "No NVIDIA card: skipping the mouse model. Clicks go by the names on the screen."
fi

echo "== app: packages for screen capture and input"
[ -x .venvs/app/bin/python ] || "$UV" venv -q --clear --python "$PY" .venvs/app
"$UV" pip install --python .venvs/app/bin/python -r "$ROOT/scripts/app-requirements.txt"

echo "== speech: packages for the speech model"
[ -x .venvs/speech/bin/python ] || "$UV" venv -q --clear --python "$PY" .venvs/speech
if [ "$NVIDIA" = 0 ]; then   # the processor-only build is a few GB smaller
  "$UV" pip install --python .venvs/speech/bin/python --index-url https://download.pytorch.org/whl/cpu torch
fi
"$UV" pip install --python .venvs/speech/bin/python \
  "transformers>=5.13,<6" torch accelerate librosa soundfile numpy

echo "$DATA" > .venvs/.root
rm -f .venvs/.installing
echo "Setup finished."
