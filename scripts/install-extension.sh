#!/usr/bin/env bash
# Installs the desktop bridge for this user. No sudo. Log out and back in once afterwards.
#   scripts/install-extension.sh            install or update
#   scripts/install-extension.sh --remove   uninstall
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UUID=bridge@pombagira.local
DEST="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$UUID"

# Adds or removes only our entry in GNOME's list, and leaves the others alone.
set_enabled() {
  /usr/bin/python3 - "$UUID" "$1" <<'PY'
import sys
from gi.repository import Gio
uuid, on = sys.argv[1], sys.argv[2] == "on"
settings = Gio.Settings.new("org.gnome.shell")
for key, wanted in (("enabled-extensions", on), ("disabled-extensions", False)):
    now = settings.get_strv(key)
    new = [u for u in now if u != uuid] + ([uuid] if wanted else [])
    if new != now:
        settings.set_strv(key, new)
Gio.Settings.sync()
PY
}

# Version 2 used a GNOME custom shortcut for Super+I. The extension now holds the key itself, so it
# knows a start came from the person. Remove only our own old shortcut, and leave the others alone.
drop_old_shortcut() {
  /usr/bin/python3 - <<'PY'
from gi.repository import Gio
base = "org.gnome.settings-daemon.plugins.media-keys"
media = Gio.Settings.new(base)
paths = media.get_strv("custom-keybindings")
keep = []
for path in paths:
    one = Gio.Settings.new_with_path(base + ".custom-keybinding", path)
    if "pomba" in one.get_string("command") and "--play" in one.get_string("command"):
        print(f"Removed the old shortcut {one.get_string('binding')} -> {one.get_string('command')}")
        for key in ("name", "command", "binding"):
            one.reset(key)
    else:
        keep.append(path)
if keep != paths:
    media.set_strv("custom-keybindings", keep)
Gio.Settings.sync()
PY
}

if [ "${1:-}" = --remove ]; then
  set_enabled off
  rm -rf "$DEST"
  echo "Removed. Log out and back in to finish."
  exit 0
fi
mkdir -p "$DEST"
cp "$ROOT/gnome-extension/$UUID/"{extension.js,metadata.json,stylesheet.css} "$DEST/"
set_enabled on
drop_old_shortcut
"$ROOT/scripts/install-app.sh" >/dev/null   # Super+I starts the app's "play" action
echo "Installed in $DEST"
echo "Super+I now belongs to the extension: it starts and stops Pombagira."
echo "Now save your work, log out and log back in. Then try:"
echo "  $ROOT/scripts/pomba talk"
