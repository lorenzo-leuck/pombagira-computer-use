#!/usr/bin/env bash
# Turns on the desktop bridge for this user. No sudo.
# GNOME looks for extensions only when a session starts. The .deb puts ours in the system, so an account that logs in
# after that has it at once. Otherwise it starts at the next login, and until then the app offers a stand-in, so nobody
# has to log out (src/pombagira/standin.py).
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
  MARK="${XDG_CONFIG_HOME:-$HOME/.config}/pombagira/stand-in"     # the app put the stand-in there, or only turned it on
  if [ -f "$MARK" ]; then
    [ "$(cat "$MARK")" = off ] && undo=disable || undo=uninstall
    gnome-extensions $undo window-control@carlo9890.github.io || true
    rm -f "$MARK"
  fi
  echo "Removed. Log out and back in to finish."
  exit 0
fi
# GNOME refuses an extension made for other versions, quietly: say it here instead.
shell="$(gnome-shell --version 2>/dev/null | grep -oE '[0-9]+' | head -1 || true)"
if [ -n "$shell" ] && ! grep -q "\"$shell\"" "$ROOT/gnome-extension/$UUID/metadata.json"; then
  echo "Warning: this is GNOME $shell, and the extension is made for $(grep -o '"shell-version": \[[^]]*\]' \
    "$ROOT/gnome-extension/$UUID/metadata.json" | grep -oE '[0-9]+' | paste -sd, -). GNOME will not load it." >&2
fi
version() { grep -o '"version": *[0-9]*' "$1/metadata.json" 2>/dev/null | grep -o '[0-9]*$' || echo 0; }
SYSTEM=""
IFS=: read -ra folders <<<"${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
for folder in "${folders[@]}"; do
  if [ -f "$folder/gnome-shell/extensions/$UUID/extension.js" ]; then
    SYSTEM="$folder/gnome-shell/extensions/$UUID"
    break
  fi
done
if [ -n "$SYSTEM" ] && [ "$(version "$SYSTEM")" -ge "$(version "$ROOT/gnome-extension/$UUID")" ]; then
  # GNOME prefers the user's copy. An older one would hide the package's updates; one of the same version stays,
  # because GNOME may be using it right now.
  if [ "$(version "$DEST")" -lt "$(version "$SYSTEM")" ]; then
    rm -rf "$DEST"
    DEST="$SYSTEM"
  fi
else
  mkdir -p "$DEST"
  cp "$ROOT/gnome-extension/$UUID/"{extension.js,metadata.json,stylesheet.css} "$DEST/"
fi
set_enabled on
drop_old_shortcut
"$ROOT/scripts/install-app.sh" >/dev/null   # Super+I starts the app's "play" action
echo "Installed in $DEST"
echo "Super+I now belongs to the extension: it starts and stops Pombagira."
echo "If GNOME has not seen the extension yet, it starts at your next login. Until then, open Pombagira:"
echo "it offers a way that needs no log out."
