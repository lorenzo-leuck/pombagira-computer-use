"""Lists and opens the apps for standin.py, in a session where GNOME does not have our extension yet.

Runs under the system Python, the only one with GNOME's bindings. One JSON request
per line in, one JSON answer per line out.
"""

import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from gi.repository import Gio, GLib

try:
    from gi.repository.GioUnix import DesktopAppInfo
except ImportError:      # GLib before 2.80
    from gi.repository.Gio import DesktopAppInfo

# The same words as in the extension.
DEFAULTS = {"text": "text/plain", "browser": "x-scheme-handler/https", "files": "inode/directory", "video": "video/mp4",
            "music": "audio/mpeg", "image": "image/png", "pdf": "application/pdf", "mail": "x-scheme-handler/mailto"}


def most_used():
    """Desktop files, the most used first, from the file where GNOME counts it."""
    try:
        root = ET.parse(Path(GLib.get_user_data_dir()) / "gnome-shell" / "application_state").getroot()
    except (OSError, ET.ParseError):
        return []
    return [a.get("id") for a in sorted(root.iter("application"), key=lambda a: -float(a.get("score") or 0))]


def apps():
    shown = {a.get_id(): a for a in Gio.AppInfo.get_all() if a.should_show()}
    dock = [i for i in Gio.Settings.new("org.gnome.shell").get_strv("favorite-apps") if i in shown]
    usage = [i for i in most_used() if i in shown]
    listed = [{
        "id": i,
        "name": a.get_name(),
        "original": a.get_string("Name") or a.get_name(),
        "generic": a.get_generic_name() or "",
        "keywords": list(a.get_keywords()),
        "categories": [c for c in (a.get_categories() or "").split(";") if c],
        "dock": dock.index(i) if i in dock else -1,
        "usage": usage.index(i) if i in usage else -1,
        "wm_class": a.get_startup_wm_class() or "",
    } for i, a in shown.items()]
    defaults = {name: Gio.AppInfo.get_default_for_type(kind, False) for name, kind in DEFAULTS.items()}
    return {"apps": listed, "defaults": {name: a.get_id() if a else None for name, a in defaults.items()}}


def scope_name(app, pid):
    """A systemd name in the form desktops use, app-LAUNCHER-APP-RANDOM.scope, so others can tell which app it is."""
    plain = re.sub(r"[^A-Za-z0-9:_.]", lambda m: "".join(f"\\x{b:02x}" for b in m[0].encode()), app.removesuffix(".desktop"))
    return f"app-pombagira-{plain}-{pid}.scope"


def set_apart(app, pid):
    """Gives a new app its own place in systemd, as GNOME does. Otherwise it would count as a part of Pombagira, also
    when it asks GNOME for a permission."""
    try:
        Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager", "StartTransientUnit",
            GLib.Variant("(ssa(sv)a(sa(sv)))", (scope_name(app, pid), "fail", [
                ("PIDs", GLib.Variant("au", [pid])), ("CollectMode", GLib.Variant("s", "inactive-or-failed"))], [])),
            None, Gio.DBusCallFlags.NO_AUTO_START, 2000, None)
    except GLib.Error:
        pass        # no systemd, or the app already ended


def launch(app, again):
    """Starts an app. `again`: it has a window already, and another one is wanted. Returns its process, when that is known."""
    info = DesktopAppInfo.new(app)
    if not info:
        raise ValueError(f"no app called {app}")
    context, pids = Gio.AppLaunchContext(), []
    context.connect("launched", lambda _c, _i, data: pids.append(data.unpack().get("pid")))
    if again and "new-window" in info.list_actions():
        info.launch_action("new-window", context)
    else:
        info.launch([], context)
    pid = next(filter(None, pids), None)
    if pid:
        set_apart(app, pid)
    return pid


def main():
    # The apps opened from here must not inherit the socket, or they could answer in our name.
    questions, answers = os.fdopen(os.dup(0), "r", encoding="utf-8"), os.fdopen(os.dup(1), "w", encoding="utf-8")
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, 0)
    os.dup2(nothing, 1)
    for line in questions:
        try:
            ask = json.loads(line)
            answer = {"ok": True, "result": {"apps": apps, "launch": launch}[ask.pop("do")](**ask)}
        except Exception as e:
            answer = {"ok": False, "error": str(e) or type(e).__name__}
        print(json.dumps(answer), file=answers, flush=True)


if __name__ == "__main__":
    sys.exit(main())
