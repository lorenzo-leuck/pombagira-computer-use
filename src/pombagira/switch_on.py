"""Turns on "Allow Remote Interaction" in GNOME's screen sharing dialog, once, the way a screen reader would.

GNOME always shows that switch off, and almost everyone presses Share without seeing it. The person still
chooses the monitor and presses Share: this only saves them the switch. If they turn it off again, it stays off.
Runs under the system Python, the only one with GNOME's bindings. Ends when done, or after `seconds`.
"""

import gettext
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

DIALOG = {gettext.dgettext("xdg-desktop-portal-gnome", "Remote Desktop"), "Remote Desktop"}
SWITCH = {gettext.dgettext("xdg-desktop-portal-gnome", "Allow Remote _Interaction").replace("_", ""),
          "Allow Remote Interaction"}


def walk(node, depth=0):
    if node is None or depth > 25:
        return
    yield node
    for i in range(node.get_child_count()):
        yield from walk(node.get_child_at_index(i), depth + 1)


def showing(node):
    states = node.get_state_set()
    return states.contains(Atspi.StateType.SHOWING) and states.contains(Atspi.StateType.VISIBLE)


# An app that hangs keeps each question to it waiting for D-Bus's own limit, 25 seconds: by then the person has
# pressed Share long ago. So ask briefly, and remember where the portal is instead of asking every app each time.
Atspi.set_timeout(400, 2000)
portals = []


def find_portals():
    desktop = Atspi.get_desktop(0)
    found = []
    for i in range(desktop.get_child_count()):
        try:
            app = desktop.get_child_at_index(i)
            if app and "portal" in (app.get_name() or ""):
                found.append(app)
        except Exception:        # a hung or closing app: skip it
            continue
    return found


def find_switch():
    global portals
    for attempt in range(2):
        for app in portals:
            try:
                windows = [app.get_child_at_index(j) for j in range(app.get_child_count())]
            except Exception:
                continue
            for window in windows:
                if window and window.get_name() in DIALOG and showing(window):
                    for node in walk(window):
                        # The row and the switch inside it share the name. Only the inner one can be toggled.
                        if (node.get_role_name() == "switch" and node.get_n_actions()
                                and (node.get_name() or "").replace("_", "") in SWITCH):
                            return node
        if attempt == 0 and not any(_alive(app) for app in portals):
            portals = find_portals()     # first time, or the portal was started again
        else:
            break
    return None


def _alive(app):
    try:
        return app.get_child_count() >= 0 and "portal" in (app.get_name() or "")
    except Exception:
        return False


CONFIRM = 0.6    # after turning it on, look again: GNOME can still be setting up the dialog and undo it


def checked(switch):
    return switch.get_state_set().contains(Atspi.StateType.CHECKED)


def main(seconds):
    end = time.monotonic() + seconds
    tries = 0
    while time.monotonic() < end:
        try:
            switch = find_switch()
            if switch:
                if not checked(switch):
                    if tries == 3:
                        break
                    switch.do_action(0)
                    tries += 1
                time.sleep(CONFIRM)
                if checked(switch):
                    print("on", flush=True)
                    return 0
                continue
        except Exception as e:      # the dialog closing while we read it
            print(f"switch: {e}", file=sys.stderr, flush=True)
        time.sleep(0.1)
    return 1


if __name__ == "__main__":
    sys.exit(main(float(sys.argv[1]) if len(sys.argv) > 1 else 60))
