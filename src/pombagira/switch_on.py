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


def find_switch():
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if not app or "portal" not in (app.get_name() or ""):
            continue
        for window in (app.get_child_at_index(j) for j in range(app.get_child_count())):
            if window and window.get_name() in DIALOG and showing(window):
                for node in walk(window):
                    # The row and the switch inside it share the name. Only the inner one can be toggled.
                    if (node.get_role_name() == "switch" and node.get_n_actions()
                            and (node.get_name() or "").replace("_", "") in SWITCH):
                        return node
    return None


def main(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            switch = find_switch()
            if switch:
                if not switch.get_state_set().contains(Atspi.StateType.CHECKED):
                    switch.do_action(0)
                print("on", flush=True)
                return 0
        except Exception as e:      # the dialog closing while we read it
            print(f"switch: {e}", file=sys.stderr, flush=True)
        time.sleep(0.15)
    return 1


if __name__ == "__main__":
    sys.exit(main(float(sys.argv[1]) if len(sys.argv) > 1 else 60))
