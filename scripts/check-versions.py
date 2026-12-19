"""The GNOME extension's version must agree in its three places, or the app asks for a log out that never helps.

    python3 scripts/check-versions.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "gnome-extension" / "bridge@pombagira.local"

found = {
    "metadata.json": json.loads((EXTENSION / "metadata.json").read_text())["version"],
    "extension.js": int(re.search(r"^const VERSION = (\d+);", (EXTENSION / "extension.js").read_text(), re.M)[1]),
    "src/pombagira/bridge.py": int(re.search(r"^VERSION = (\d+)", (ROOT / "src/pombagira/bridge.py").read_text(), re.M)[1]),
}
if len(set(found.values())) != 1:
    sys.exit("The extension's version differs: " + ", ".join(f"{k} {v}" for k, v in found.items()))
print(f"Extension version {found['metadata.json']} everywhere.")
