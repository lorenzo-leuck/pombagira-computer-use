#!/usr/bin/env bash
# Runs a command inside a hidden GNOME session with the extension loaded.
# Uses a throwaway home folder and its own D-Bus, so your desktop is not touched.
#   tests/headless.sh scripts/pomba "open the calculator on the left"
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UUID=bridge@pombagira.local
BOX="$(mktemp -d)"
cleanup() {
  # Helpers GNOME started for this session carry its folder in their environment.
  for env in /proc/[0-9]*/environ; do
    pid="${env#/proc/}"; pid="${pid%/environ}"
    [ "$pid" != "$$" ] && grep -qsa "XDG_RUNTIME_DIR=$BOX/run" "$env" && { kill "$pid" 2>/dev/null || true; }
  done
  sleep 0.5
  for env in /proc/[0-9]*/environ; do
    pid="${env#/proc/}"; pid="${pid%/environ}"
    [ "$pid" != "$$" ] && grep -qsa "XDG_RUNTIME_DIR=$BOX/run" "$env" && { kill -9 "$pid" 2>/dev/null || true; }
  done
  rm -rf "$BOX" 2>/dev/null || true
}
trap cleanup EXIT
mkdir -p "$BOX"/{home,run,data/gnome-shell/extensions,data/applications,config,cache}
chmod 700 "$BOX/run"
# With the .deb installed, GNOME would open that Pombagira and the tests would test it. Its icon must start this one.
ICON=io.github.abc_codes.Pombagira.desktop
if [ -f "/usr/share/applications/$ICON" ]; then
  sed "s|/opt/pombagira|$ROOT|" "/usr/share/applications/$ICON" >"$BOX/data/applications/$ICON"
fi
# NEW_ACCOUNT=1: like the first login after the .deb was installed. The extension is in the system, turned off.
# LOGGED_IN=1: like before the .deb was installed. The test puts the extension in $BOX/system, with GNOME already running.
if [ "${NEW_ACCOUNT:-0}" = 1 ] || [ "${LOGGED_IN:-0}" = 1 ]; then
  mkdir -p "$BOX/system/gnome-shell/extensions"
  [ "${LOGGED_IN:-0}" = 1 ] || cp -r "$ROOT/gnome-extension/$UUID" "$BOX/system/gnome-shell/extensions/"
  export XDG_DATA_DIRS="$BOX/system:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
else
  cp -r "$ROOT/gnome-extension/$UUID" "$BOX/data/gnome-shell/extensions/"
fi
# REAL_APPS=1 copies your app list and usage history, to test names. Never launch apps with it.
if [ "${REAL_APPS:-0}" = 1 ]; then
  cp -rL "$HOME/.local/share/applications" "$BOX/data/" 2>/dev/null || true
  cp "$HOME/.local/share/gnome-shell/application_state" "$BOX/data/gnome-shell/" 2>/dev/null || true
  cp "$HOME/.config/mimeapps.list" "$BOX/config/" 2>/dev/null || true
  FAVORITES="$(gsettings get org.gnome.shell favorite-apps)"
fi
# DEMO_APPS=1 adds a clean Chrome as the default browser. Every site it visits is
# tests/web.py, a local page, so tests never touch real websites.
if [ "${DEMO_APPS:-0}" = 1 ]; then
  mkdir -p "$BOX/data/applications"
  cat >"$BOX/data/applications/google-chrome.desktop" <<APP
[Desktop Entry]
Type=Application
Name=Google Chrome
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
StartupWMClass=google-chrome
Exec=/usr/bin/google-chrome --ozone-platform=wayland --password-store=basic --no-first-run --no-default-browser-check --disable-search-engine-choice-screen --user-data-dir=$BOX/chrome --ignore-certificate-errors --host-resolver-rules="MAP * 127.0.0.1:${POMBA_WEB:-18443}" %U
Icon=google-chrome
APP
  printf '[Default Applications]\nx-scheme-handler/http=google-chrome.desktop\nx-scheme-handler/https=google-chrome.desktop\ntext/html=google-chrome.desktop\ntext/plain=org.gnome.TextEditor.desktop\n' >"$BOX/config/mimeapps.list"
  FAVORITES="['google-chrome.desktop', 'org.gnome.TextEditor.desktop', 'org.gnome.Nautilus.desktop', 'org.gnome.Calculator.desktop']"
fi
DEFAULT_FAVORITES="['org.gnome.Nautilus.desktop', 'org.gnome.Calculator.desktop', 'org.gnome.clocks.desktop']"
export ROOT UUID BOX FAVORITES="${FAVORITES:-$DEFAULT_FAVORITES}"
# Keep the private media server away from real sound cards, cameras and Bluetooth.
mkdir -p "$BOX/config/wireplumber/wireplumber.conf.d"
cat >"$BOX/config/wireplumber/wireplumber.conf.d/no-hardware.conf" <<'CONF'
wireplumber.profiles = {
  main = { hardware.audio = disabled, hardware.bluetooth = disabled, hardware.video-capture = disabled }
}
CONF
exec 3>&1 4>&2   # keep the command's own output apart from GNOME's chatter
env -u DISPLAY -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS -u XAUTHORITY \
  PIPEWIRE_RUNTIME_DIR="$BOX/run" HOME="$BOX/home" XDG_RUNTIME_DIR="$BOX/run" XDG_DATA_HOME="$BOX/data" XDG_CONFIG_HOME="$BOX/config" XDG_CACHE_HOME="$BOX/cache" \
  GSETTINGS_BACKEND=keyfile XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=GNOME \
  POMBA_TEST_SESSION="${POMBA_TEST_SESSION:-1}" \
  dbus-run-session -- bash -c '
    [ "${NEW_ACCOUNT:-0}${LOGGED_IN:-0}" = 00 ] && gsettings set org.gnome.shell enabled-extensions "[\"$UUID\"]"
    gsettings set org.gnome.shell welcome-dialog-last-shown-version 999
    gsettings set org.gnome.shell favorite-apps "$FAVORITES"
    # Private sound and video server, so screen sharing works without touching yours.
    pipewire >"$BOX/pipewire.log" 2>&1 &
    wireplumber >"$BOX/wireplumber.log" 2>&1 &
    # Accessibility service, normally started by systemd.
    gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.a11y.Bus.GetAddress >/dev/null 2>&1
    /usr/libexec/at-spi2-registryd >"$BOX/atspi.log" 2>&1 &
    export WAYLAND_DISPLAY=pomba-test
    login() {
      env -u WAYLAND_DISPLAY gnome-shell --unsafe-mode --headless --no-x11 --wayland-display=pomba-test \
        --virtual-monitor 2560x1080 --virtual-monitor 1920x1080 >>"$BOX/shell.log" 2>&1 &
      SHELL_PID=$!
      if gsettings get org.gnome.shell enabled-extensions | grep -q "$UUID"; then
        for _ in $(seq 200); do
          gdbus call --session --dest local.pombagira.Bridge --object-path /local/pombagira/Bridge \
            --method local.pombagira.Bridge.Version >/dev/null 2>&1 && break
          sleep 0.1
        done
      else
        sleep 6     # the extension is off, so nothing says when GNOME is ready
      fi
    }
    login
    dbus-update-activation-environment WAYLAND_DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE 2>/dev/null
    status=0
    LOGIN=1 "$@" >&3 2>&4 || status=$?
    if [ "$status" = 75 ]; then     # the test asks for a log out: GNOME starts again, and the test goes on with LOGIN=2
      kill $SHELL_PID; wait $SHELL_PID 2>/dev/null
      login
      status=0
      LOGIN=2 "$@" >&3 2>&4 || status=$?
    fi
    grep -iE "pombagira|JS ERROR|bridge@" "$BOX/shell.log" | head -20 >&4 || true
    [ "$status" = 0 ] || tail -5 "$BOX/shell.log" >&4
    [ -z "${KEEP_LOGS:-}" ] || cp "$BOX"/*.log "$KEEP_LOGS/"
    kill $SHELL_PID; wait $SHELL_PID 2>/dev/null
    exit $status' _ "$@" >/dev/null 2>&1
