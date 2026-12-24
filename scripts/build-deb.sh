#!/usr/bin/env bash
# Builds a .deb of Pombagira: the app goes to /opt/pombagira, with its icon in the apps list. No sudo to build.
#   scripts/build-deb.sh [VERSION]     writes dist/pombagira_VERSION_amd64.deb (VERSION defaults to 0.1.0)
#
# The package is the light part: the window, the scripts and the data, plus the system packages they need (apt
# installs those). The heavy part comes on first use, for each user, into ~/.local/share/pombagira: the window
# offers to install the Python environments (scripts/setup.sh) and the GNOME extension, and to download the models.
# The package never downloads anything while apt installs it.
#
# It packs the last commit (git archive), so files you have not committed are left out, and so is .env.
# Maintainer: DEB_MAINTAINER="Name <email>", or the name and email of git config. It is written into the package.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
VERSION="${1:-0.1.0}"
ID=io.github.abc_codes.Pombagira
MAINTAINER="${DEB_MAINTAINER:-$(git config user.name) <$(git config user.email)>}"
OUT="$ROOT/dist/pombagira_${VERSION}_amd64.deb"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

[ -z "$(git status --porcelain -- src scripts data gnome-extension assets)" ] ||
  echo "Note: uncommitted changes are not in the package (it packs the last commit)." >&2

mkdir -p "$STAGE/opt/pombagira" "$STAGE/usr/bin" "$STAGE/usr/share/applications" "$STAGE/DEBIAN"
git archive --format=tar "${REF:-HEAD}" src scripts data gnome-extension assets LICENSE README.md | tar -x -C "$STAGE/opt/pombagira"
ln -s /opt/pombagira/scripts/pomba "$STAGE/usr/bin/pomba"
# In the system, so GNOME knows it from each login on and turning it on needs no log out (scripts/install-extension.sh).
mkdir -p "$STAGE/usr/share/gnome-shell/extensions"
cp -r "$STAGE/opt/pombagira/gnome-extension/bridge@pombagira.local" "$STAGE/usr/share/gnome-shell/extensions/"

for icon in data/icons/hicolor/*/apps/"$ID.png"; do
  install -D -m 644 "$icon" "$STAGE/usr/share/$(dirname "${icon#data/}")/$ID.png"
done

# The same entry as scripts/install-app.sh writes for a clone, pointing at /opt.
cat >"$STAGE/usr/share/applications/$ID.desktop" <<APP
[Desktop Entry]
Type=Application
Name=Pombagira
GenericName=Voice assistant
GenericName[pt]=Assistente de voz
Comment=Control your computer by talking
Comment[pt]=Controle o computador falando
Exec="/opt/pombagira/scripts/pomba"
Icon=$ID
Terminal=false
Categories=Utility;Accessibility;
Keywords=voice;assistant;speech;voz;assistente;fala;
StartupNotify=true
StartupWMClass=$ID
Actions=play;

[Desktop Action play]
Name=Start or stop listening
Name[pt]=Começar ou parar de ouvir
Exec="/opt/pombagira/scripts/pomba" --play
APP

SIZE="$(du -sk --exclude=DEBIAN "$STAGE" | cut -f1)"
cat >"$STAGE/DEBIAN/control" <<CONTROL
Package: pombagira
Version: $VERSION
Section: utils
Priority: optional
Architecture: amd64
Installed-Size: $SIZE
Maintainer: $MAINTAINER
Homepage: https://github.com/lorenzo-leuck/pombagira-computer-use
Depends: python3 (>= 3.10), python3-gi, python3-venv, gir1.2-gtk-4.0, gir1.2-adw-1, gnome-shell (>= 49),
 libglib2.0-bin, pipewire-bin, wl-clipboard, tesseract-ocr, tesseract-ocr-eng, tesseract-ocr-por, curl, git, unzip
Description: Voice assistant that uses your GNOME desktop for you
 Pombagira opens and arranges apps, searches, writes, clicks and reads the screen when you talk to it.
 Speech is recognized on this computer. A small online model plans the steps.
 .
 This package holds the app. On first use it installs, for each user, the Python environments and the GNOME
 extension it needs, and downloads the speech and mouse models (several GB), into ~/.local/share/pombagira.
CONTROL

# Removing the package leaves each user's downloads; say where they are.
cat >"$STAGE/DEBIAN/postrm" <<'POSTRM'
#!/bin/sh
set -e
if [ "$1" = purge ] || [ "$1" = remove ]; then
  echo "Pombagira's downloads stay in each user's ~/.local/share/pombagira, and its settings in ~/.config/pombagira."
  echo "If ~/.config/pombagira/stand-in is there, so does the extension it used before the first login. To remove it:"
  echo "  gnome-extensions uninstall window-control@carlo9890.github.io"
fi
POSTRM
chmod 755 "$STAGE/DEBIAN/postrm"

# Owned by root and writable only by it, whatever this machine's umask is.
find "$STAGE" -type d -exec chmod 755 {} +
find "$STAGE" -type f -perm /111 -exec chmod 755 {} +
find "$STAGE" -type f ! -perm /111 -exec chmod 644 {} +
mkdir -p "$ROOT/dist"
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$OUT" >/dev/null
echo "Built $OUT"
echo "Install: sudo apt install $OUT"
