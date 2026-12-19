#!/usr/bin/env bash
# Adds Pombagira to the apps list and to the dock, for this user. No sudo.
#   scripts/install-app.sh            install or update
#   scripts/install-app.sh --remove   take the icon away again
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ID=io.github.abc_codes.Pombagira
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
DESKTOP="$DATA/applications/$ID.desktop"
ICONS="$DATA/icons/hicolor"
OLD_ICON="$ICONS/scalable/apps/$ID.svg"     # the emoji icon of earlier versions

# Adds or removes only our entry in the dock, and leaves the others alone.
dock() {
  /usr/bin/python3 - "$ID.desktop" "$1" <<'PY'
import sys
from gi.repository import Gio
app, on = sys.argv[1], sys.argv[2] == "on"
settings = Gio.Settings.new("org.gnome.shell")
now = settings.get_strv("favorite-apps")
new = now if on and app in now else [a for a in now if a != app] + ([app] if on else [])
if new != now:
    settings.set_strv("favorite-apps", new)
Gio.Settings.sync()
PY
}

if [ "${1:-}" = --remove ]; then
  dock off
  rm -f "$DESKTOP" "$OLD_ICON" "$ICONS"/*/apps/"$ID.png"
  echo "Removed the icon. Your settings stay in ~/.config/pombagira."
  exit 0
fi
mkdir -p "$(dirname "$DESKTOP")"
rm -f "$OLD_ICON"
for icon in "$ROOT"/data/icons/hicolor/*/apps/"$ID.png"; do
  size="$(basename "$(dirname "$(dirname "$icon")")")"
  mkdir -p "$ICONS/$size/apps"
  cp "$icon" "$ICONS/$size/apps/"
done
cat >"$DESKTOP" <<APP
[Desktop Entry]
Type=Application
Name=Pombagira
GenericName=Voice assistant
GenericName[pt]=Assistente de voz
Comment=Control your computer by talking
Comment[pt]=Controle o computador falando
Exec="$ROOT/scripts/pomba"
Icon=$ID
Terminal=false
Categories=Utility;Accessibility;
Keywords=voice;assistant;speech;voz;assistente;fala;
StartupNotify=true
StartupWMClass=$ID
Actions=play;

# Super+I. GNOME Shell starts this itself (the Pombagira extension holds the key), so the
# extension knows the person pressed it and lets this start control the desktop.
[Desktop Action play]
Name=Start or stop listening
Name[pt]=Começar ou parar de ouvir
Exec="$ROOT/scripts/pomba" --play
APP
update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true
touch "$ICONS" 2>/dev/null || true
gtk-update-icon-cache -q -t "$ICONS" 2>/dev/null || true
dock on
echo "Pombagira is in your apps list and dock."
