#!/usr/bin/env bash
# Creates ~/Pictures/beach.jpg and ~/Pictures/Trip for the demo. Never overwrites anything.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$ROOT/scripts/data-dir.sh"
PICTURES="$(xdg-user-dir PICTURES)"
mkdir -p "$PICTURES/Trip"
if [ -e "$PICTURES/beach.jpg" ]; then echo "$PICTURES/beach.jpg already exists, left alone."; exit 0; fi
"$DATA/.venvs/app/bin/python" - "$PICTURES/beach.jpg" <<'PY'
import sys
from PIL import Image, ImageDraw
p = Image.new("RGB", (1200, 800), "#7ec8f2")
d = ImageDraw.Draw(p)
d.rectangle((0, 430, 1200, 560), fill="#2f8fc4")
d.rectangle((0, 560, 1200, 800), fill="#f2d9a0")
d.ellipse((900, 80, 1060, 240), fill="#ffd93b")
p.save(sys.argv[1])
PY
echo "Created $PICTURES/beach.jpg and $PICTURES/Trip"
