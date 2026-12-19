"""Presses a button of the Pombagira window, or prints its texts, the way a screen reader does.

  /usr/bin/python3 tests/press.py press Play      /usr/bin/python3 tests/press.py read
  /usr/bin/python3 tests/press.py where Play      (its centre, in window coordinates)
"""
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402


def walk(node, depth=0):
    if node is None or depth > 40:
        return
    yield node
    for i in range(node.get_child_count()):
        yield from walk(node.get_child_at_index(i), depth + 1)


def window():
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app and "ombagira" in (app.get_name() or ""):
            return app
    return None


def showing(node):
    states = node.get_state_set()
    return states.contains(Atspi.StateType.SHOWING) and states.contains(Atspi.StateType.VISIBLE)


if sys.argv[1] == "dialog":   # is GNOME's sharing dialog on the screen?
    desktop = Atspi.get_desktop(0)
    apps = [desktop.get_child_at_index(i) for i in range(desktop.get_child_count())]
    portals = [a for a in apps if a and "portal" in (a.get_name() or "")]
    sys.exit(0 if any(n.get_name() == "Remote Desktop" and showing(n) for a in portals for n in walk(a)) else 1)

if sys.argv[1] == "switch":   # is "Allow Remote Interaction" on in GNOME's dialog?
    desktop = Atspi.get_desktop(0)
    apps = [desktop.get_child_at_index(i) for i in range(desktop.get_child_count())]
    nodes = [n for a in apps if a and "portal" in (a.get_name() or "") for n in walk(a)]
    sys.exit(0 if any(n.get_role_name() == "switch" and n.get_n_actions() and showing(n)
                      and n.get_state_set().contains(Atspi.StateType.CHECKED) for n in nodes) else 1)

end = time.monotonic() + 8
while time.monotonic() < end:
    app = window()
    nodes = [n for n in walk(app) if showing(n)] if app else []
    if sys.argv[1] == "read" and nodes:
        seen = []
        for n in nodes:
            on = n.get_state_set().contains(Atspi.StateType.SENSITIVE)
            name = (n.get_name() or "").replace("\n", " ")
            if name and (not seen or seen[-1][1] != name):
                seen.append((n.get_role_name(), name, on))
        for role, name, on in seen:
            print(f"{role}: {name}" + ("" if on else " (off)"))
        sys.exit(0)
    for n in nodes:
        if n.get_name() == sys.argv[-1] and n.get_role_name() in ("button", "push button", "switch", "toggle button", "page tab", "radio button"):
            if n.get_state_set().contains(Atspi.StateType.SENSITIVE) and n.get_n_actions():
                if sys.argv[1] == "where":    # the centre inside the window, for a real click
                    box = n.get_extents(Atspi.CoordType.WINDOW)
                    print(box.x + box.width // 2, box.y + box.height // 2)
                else:
                    n.do_action(0)
                sys.exit(0)
    time.sleep(0.2)
sys.exit(1)
