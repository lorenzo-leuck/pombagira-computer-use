"""Reads and presses controls through the accessibility service.

Runs under the system Python, the only one with GNOME's bindings. One JSON request
per line in, one JSON answer per line out.
"""

import json
import sys
import time

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

USEFUL = {"push button", "button", "toggle button", "check box", "radio button", "entry", "text", "link", "menu item",
          "page tab", "combo box", "switch", "list item", "tree item", "table cell", "icon", "slider", "spin button",
          "password text", "menu", "check menu item", "radio menu item", "document web", "terminal"}
MAX_ITEMS, MAX_SECONDS, MAX_DEPTH = 150, 0.6, 40
PAGE = {"document web", "document frame"}
found = {}
asked = {}       # process id -> when its browser was last asked to show its pages


def app_for(pid):
    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app and app.get_process_id() == pid and app.get_child_count():
            return app


def wake(app, window):
    """Browsers and Electron apps show an empty window until someone asks for its attributes, as a screen reader does.
    Then they build the tree by themselves, also for pages opened later. Takes a moment, once per browser."""
    if app.get_toolkit_name() != "Chromium":
        return
    now, pid = time.monotonic(), app.get_process_id()
    window.get_attributes()
    if now - asked.get(pid, -60) < 5 or has_page(window):
        return
    asked[pid] = now
    while time.monotonic() < now + 1.2 and not has_page(window):
        time.sleep(0.05)
    time.sleep(0.1)       # the rest of the page comes right behind


def has_page(window):
    """True when a page with something in it is on the screen."""
    pages = (node for node, _ in walk(window, MAX_DEPTH, time.monotonic() + 0.2) if node.get_role_name() in PAGE)
    return any(sum(1 for _ in zip(range(4), walk(page, 6, time.monotonic() + 0.1))) == 4 for page in pages)


def controls(pid, title):
    """What can be used in a window. Remembers the controls, so press() can use their numbers."""
    items, nodes = scan(pid, title)
    found.clear()
    found.update(nodes)
    return items


def scan(pid, title):
    nodes, app = {}, app_for(pid)
    if not app:
        return [], nodes
    windows = [w for i in range(app.get_child_count()) if (w := app.get_child_at_index(i))]
    active = [w for w in windows if w.get_state_set().contains(Atspi.StateType.ACTIVE)]
    named = [w for w in windows if (w.get_name() or "") == title]
    for window in active or named:
        try:
            wake(app, window)
        except Exception:
            continue
    items, end = [], time.monotonic() + MAX_SECONDS
    stack = [(w, 0, False) for w in reversed(active or named or windows)]
    while stack and len(items) < MAX_ITEMS and time.monotonic() < end:
        node, depth, page = stack.pop()
        try:
            states = node.get_state_set()
            if depth and not states.contains(Atspi.StateType.SHOWING):
                continue
            role, name = node.get_role_name(), (node.get_name() or "").strip()
            focused = states.contains(Atspi.StateType.FOCUSED)
            page = page or role in PAGE
            if role in USEFUL and (name or focused or role in ("entry", "text")):
                item = {"n": len(items) + 1, "role": role, "name": name[:80]}
                if page:
                    item["page"] = True       # the page chose this name, so it proves nothing
                if focused:
                    item["focused"] = True
                if states.contains(Atspi.StateType.CHECKED):
                    item["checked"] = True
                if role in ("entry", "text") and not name:
                    item["name"] = (node.get_description() or "").strip()[:80]
                nodes[item["n"]] = node
                items.append(item)
            if depth < MAX_DEPTH:
                count = min(node.get_child_count(), 120)
                stack.extend((k, depth + 1, page) for i in range(count - 1, -1, -1) if (k := node.get_child_at_index(i)))
        except Exception:
            continue
    return items, nodes


DIALOG_ROLES = {"dialog", "alert", "file chooser", "alert dialog"}
SKIP = {"list", "tree", "table", "tree table", "tool bar", "menu bar", "menu", "page tab list"}


def walk(node, depth, end, skip=()):
    """Showing nodes under `node`, in reading order. Does not enter the roles in `skip`."""
    stack = [(node, 0)]
    while stack and time.monotonic() < end:
        node, d = stack.pop()
        try:
            if d and not node.get_state_set().contains(Atspi.StateType.SHOWING):
                continue
            yield node, d
            if d < depth and (not d or node.get_role_name() not in skip):
                count = min(node.get_child_count(), 120)
                stack.extend((k, d + 1) for i in range(count - 1, -1, -1) if (k := node.get_child_at_index(i)))
        except Exception:
            continue


def find_dialog(pid):
    """The window of this app that waits for an answer: a dialog window, or a dialog inside the active window."""
    app = app_for(pid)
    if not app:
        return None
    windows = [w for i in range(app.get_child_count()) if (w := app.get_child_at_index(i))]
    for window in windows:
        if not window.get_state_set().contains(Atspi.StateType.ACTIVE):
            continue
        if window.get_role_name() in DIALOG_ROLES:
            return window
        browser = app.get_toolkit_name() == "Chromium"
        # Short: this runs before every request, and web pages are huge.
        for node, depth in walk(window, 8, time.monotonic() + 0.15, SKIP | PAGE):
            # A bar at the top of a browser ("Restore pages?") calls itself an alert, but it does not wait.
            if depth and node.get_role_name() in (DIALOG_ROLES - {"alert"} if browser else DIALOG_ROLES):
                return node
    return None


def text_of(node):
    try:
        text = node.get_text_iface()
        return Atspi.Text.get_text(text, 0, min(text.get_character_count(), 300)) if text else ""
    except Exception:
        return ""


def has_items(node, depth=0, budget=None):
    """True when a list hangs under the node, shown or not: then it is a choice, not a place to write."""
    budget = budget if budget is not None else [80]
    for i in range(min(node.get_child_count(), 40)):
        budget[0] -= 1
        child = node.get_child_at_index(i)
        if budget[0] < 0 or child is None:
            return False
        if child.get_role_name() in ("list item", "menu item") or depth < 3 and has_items(child, depth + 1, budget):
            return True
    return False


def dialog(pid):
    """What a waiting window asks: its title, message, buttons and text fields. None when no window waits."""
    window = find_dialog(pid)
    if window is None:
        return None
    found.clear()
    buttons, fields, message, label = [], [], [], ""
    for node, _depth in walk(window, 30, time.monotonic() + 0.8, SKIP):
        role, name = node.get_role_name(), " ".join((node.get_name() or "").split())
        states = node.get_state_set()
        if role in ("label", "static"):
            words = " ".join((name or text_of(node)).split())
            if words.endswith(":"):
                label = words.rstrip(":")
            elif words:
                message.append(words)
        elif role in ("push button", "button", "toggle button") and name:
            n = len(found) + 1
            found[n] = node
            buttons.append({"n": n, "name": name.replace("_", "").replace("&", ""),
                            "enabled": states.contains(Atspi.StateType.SENSITIVE)})
        elif role in ("entry", "text", "password text") and states.contains(Atspi.StateType.EDITABLE):
            parent, value = node.get_parent(), text_of(node)
            if name == " ".join(value.split()):
                name = ""        # some apps name a field after what is written in it
            if parent is not None and parent.get_role_name() == "combo box":
                if has_items(parent):
                    continue     # a choice from a list, such as a file type, not a place to write
                outer = " ".join((parent.get_name() or "").split())
                name = "" if outer == " ".join(value.split()) else outer or name
            n = len(found) + 1
            found[n] = node
            fields.append({"n": n, "label": (name or label or node.get_description() or "").rstrip(":")[:60],
                           "text": value, "focused": states.contains(Atspi.StateType.FOCUSED),
                           "secret": role == "password text"})
            label = ""
    return {"title": (window.get_name() or "").strip(), "message": " ".join(message)[:400],
            "buttons": buttons[:20], "fields": fields[:10]}


def press(n):
    node = found[n]
    role = node.get_role_name()
    if role in ("entry", "text", "password text"):
        node.get_component_iface().grab_focus()
        return "focused"
    action = node.get_action_iface()
    if action and action.get_n_actions():
        if action.do_action(0):
            return "pressed"
    raise RuntimeError("this control cannot be pressed directly")


def shadow(node, width, height):
    """How far the visible window starts inside the one Chromium measures from: its shadow counts there."""
    while (parent := node.get_parent()) is not None and node.get_role_name() != "frame":
        node = parent
    if node.get_role_name() != "frame" or node.get_application().get_toolkit_name() != "Chromium":
        return 0, 0
    box = node.get_component_iface().get_extents(Atspi.CoordType.WINDOW)
    return max(0, (box.width - width) // 2), max(0, (box.height - height) // 2)


def middle(n, width, height):
    """The middle of a control, from the corner of its window of that size."""
    box = found[n].get_component_iface().get_extents(Atspi.CoordType.WINDOW)
    if box.width < 2 or box.height < 2:
        raise RuntimeError("this control has no place on the screen")
    left, top = shadow(found[n], width, height)
    return box.x + box.width // 2 - left, box.y + box.height // 2 - top


def at(pid, title, x, y, width, height):
    """(name, whether a page chose it) of the smallest control at a point of the window. No name when there is none."""
    best, smallest = ("", False), float("inf")
    items, nodes = scan(pid, title)
    if nodes:
        left, top = shadow(next(iter(nodes.values())), width, height)
        x, y = x + left, y + top
    for item in items:
        try:
            box = nodes[item["n"]].get_component_iface().get_extents(Atspi.CoordType.WINDOW)
        except Exception:
            continue
        size = box.width * box.height
        if item["name"] and 0 < size < smallest and box.x <= x < box.x + box.width and box.y <= y < box.y + box.height:
            best, smallest = (item["name"], item.get("page", False)), size
    return best


def read(pid, title):
    """Text of the focused field, for checking what was really typed."""
    items, nodes = scan(pid, title)
    for item in items:
        if item.get("focused") and item["role"] in ("entry", "text", "terminal"):
            text = nodes[item["n"]].get_text_iface()
            if text:
                return Atspi.Text.get_text(text, 0, min(text.get_character_count(), 4000))
    return None


Atspi.init()
Atspi.set_timeout(400, 2000)
for line in sys.stdin:
    try:
        ask = json.loads(line)
        do = {"controls": controls, "press": press, "read": read, "at": at, "middle": middle, "dialog": dialog}[ask.pop("do")]
        answer = {"ok": True, "result": do(**ask)}
    except Exception as e:
        answer = {"ok": False, "error": str(e) or type(e).__name__}
    print(json.dumps(answer), flush=True)
