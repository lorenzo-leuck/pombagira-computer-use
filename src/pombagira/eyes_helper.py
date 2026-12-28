"""Reads and presses controls through the accessibility service.

Runs under the system Python, the only one with GNOME's bindings. One JSON request
per line in, one JSON answer per line out.
"""

import json
import re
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


# ---- the text of a whole window or page, also what is out of sight, for requests that wait for something (live.py)

ROLE = Atspi.Role
KINDS = {"PUSH_BUTTON": "button", "BUTTON": "button", "TOGGLE_BUTTON": "switch", "LINK": "link", "CHECK_BOX": "checkbox",
         "RADIO_BUTTON": "choice", "ENTRY": "field", "PASSWORD_TEXT": "password field", "SPIN_BUTTON": "field",
         "COMBO_BOX": "list", "MENU_ITEM": "menu item", "CHECK_MENU_ITEM": "menu item", "RADIO_MENU_ITEM": "menu item",
         "PAGE_TAB": "tab", "SLIDER": "slider", "SWITCH": "switch"}
CONTROLS = {getattr(ROLE, name): kind for name, kind in KINDS.items() if hasattr(ROLE, name)}
WRITTEN = {getattr(ROLE, name) for name in ("STATIC", "LABEL", "IMAGE") if hasattr(ROLE, name)}
ROWS = {getattr(ROLE, name) for name in ("TABLE_ROW", "LIST_ITEM", "TREE_ITEM", "ARTICLE") if hasattr(ROLE, name)}
MAX_NODES, MAX_OPTIONS = 2500, 20
numbered, held, watched = {}, {}, {}      # node -> its number, number -> node, and the window that is being read
sourced = {}       # node -> whether its name comes from a label beside it: then the browser does not tell its own words
named = {}         # (kind, name without its numbers, which one of them) -> number: pages often replace a button by a new one


def page_root(pid, title):
    """The page inside the active window of an app, or the window itself."""
    app = app_for(pid)
    windows = [w for i in range(app.get_child_count()) if (w := app.get_child_at_index(i))] if app else []
    active = [w for w in windows if w.get_state_set().contains(Atspi.StateType.ACTIVE)]
    window = next(iter(active or [w for w in windows if (w.get_name() or "") == title] or windows), None)
    if window is None:
        raise RuntimeError("that window says nothing about itself")
    wake(app, window)
    pages = [n for n, _ in walk(window, MAX_DEPTH, time.monotonic() + 0.4, PAGE) if n.get_role_name() in PAGE]
    return pages[0] if pages else window


def everything(root):
    """The controls, texts and rows under a node, in reading order. One question to the app when it can answer it."""
    roles = [*CONTROLS, *WRITTEN, *ROWS]
    try:
        rule = Atspi.MatchRule.new(Atspi.StateSet.new([]), Atspi.CollectionMatchType.ALL, {}, Atspi.CollectionMatchType.ALL,
                                   roles, Atspi.CollectionMatchType.ANY, [], Atspi.CollectionMatchType.ALL, False)
        return root.get_matches(rule, Atspi.CollectionSortOrder.CANONICAL, MAX_NODES, True)
    except Exception:       # GTK 4 has no such question
        return [n for n, _ in walk(root, MAX_DEPTH, time.monotonic() + 0.6) if n.get_role() in roles]


def letters(text):
    return "".join(c for c in text.lower() if c.isalnum())


def page(pid, title, again=False, mark=None):
    """Everything written in a window, one line per row: [in sight, [[number or 0, kind, text, state, choices], ...]].

    Numbers stay the same while the control exists. `again` reads the same page as last time, even behind another window.
    None when nothing changed since `mark`."""
    root = watched.get("root") if again else None
    nodes = []
    if root is not None:
        try:
            nodes = everything(root)
        except Exception:
            nodes = []
    if not nodes:
        root = watched["root"] = page_root(pid, title)
        nodes = everything(root)
    seen = []
    for node in nodes:
        try:
            role, name = node.get_role(), " ".join((node.get_name() or "").split())
            states = node.get_state_set()
            state = tuple(states.contains(s) for s in (Atspi.StateType.SHOWING, Atspi.StateType.ENABLED, Atspi.StateType.CHECKED,
                                                        Atspi.StateType.PRESSED, Atspi.StateType.SELECTED, Atspi.StateType.FOCUSED))
            value = text_of(node) if CONTROLS.get(role) in ("field", "list") else ""
            seen.append((node, role, name, state, " ".join(value.replace("\ufffc", " ").split())))
        except Exception:
            continue
    now = str(hash(tuple((role, name, state, value) for _, role, name, state, value in seen)))
    if now == mark:
        return None
    lines = lines_of(seen)
    labelled = [numbered[node] for node, role, _, state, _ in seen
                if state[0] and CONTROLS.get(role) in ("button", "switch", "tab") and node in numbered and by_label(node)]
    return {"mark": now, "lines": lines, "labelled": labelled[:20]}


def by_label(node):
    if node not in sourced:
        try:
            sourced[node] = (node.get_attributes() or {}).get("name-from") == "related-element"
        except Exception:
            return False
    return sourced[node]


def boxes(numbers, width, height):
    """Where numbered controls are, from the corner of their window: [[number, x, y, width, height], ...]."""
    found_ = []
    for n in numbers:
        try:
            b = held[n].get_component_iface().get_extents(Atspi.CoordType.WINDOW)
            left, top = shadow(held[n], width, height)
            found_.append([n, b.x - left, b.y - top, b.width, b.height])
        except Exception:
            continue
    return found_


def list_of(node):
    """The closed or open list that a choice belongs to."""
    for _ in range(3):
        node = node.get_parent()
        if node is None or node.get_role() == ROLE.COMBO_BOX:
            return node
    return None


def chosen(node):
    """What a list shows now."""
    level = [node]
    for _ in range(3):
        level = [k for n in level for i in range(min(n.get_child_count(), 300)) if (k := n.get_child_at_index(i))]
        for k in level:
            if CONTROLS.get(k.get_role()) == "menu item" and k.get_state_set().contains(Atspi.StateType.SELECTED):
                return " ".join((k.get_name() or "").split())
    return " ".join(text_of(node).replace("\ufffc", "").split())


def number_of(node, kind, name, here, count):
    """A number that stays with a control, also when the page puts a new one of the same name in its place."""
    key = kind, re.sub(r"\d+", "#", name)
    count[key] = count.get(key, 0) + 1
    key += (count[key],)
    number = numbered.get(node)
    if number is None:
        number = named.get(key)
        if number is None or held[number] in here:
            number = len(held) + 1
        numbered[node] = number
    named[key], held[number] = number, node
    return number


def lines_of(seen):
    lines, row, control, last, lists, here, count = [], None, None, None, {}, {entry[0] for entry in seen}, {}
    for node, role, name, (showing, enabled, checked, pressed, selected, focused), value in seen:
        try:
            b = node.get_component_iface().get_extents(Atspi.CoordType.WINDOW)
        except Exception:
            continue
        box = (b.x, b.y, b.x + b.width, b.y + b.height)
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        inside = lambda other: other and other[0] <= x <= other[2] and other[1] <= y <= other[3] and box != other
        kind = CONTROLS.get(role)
        if role in ROWS and not name:
            row, last = box, None            # what follows and lies in it is one line
            lines.append([False, []])
            continue
        kind = kind or ("choice" if role in ROWS else None)
        if kind is None:
            if not letters(name) and len(name) < 2 or b.width < 1:
                continue
            if control and inside(control["box"]):
                part = control["part"]       # the words on a button, when they are not its name
                if letters(name) not in letters(part[2]) and len(part[2]) < 160:
                    part[2] = f"{part[2]}: {name}" if part[2] else name
                continue
            part = [0, "", name[:300], "", []]
        else:
            owner = list_of(node) if kind == "menu item" and lists else None
            if owner in lists:               # a choice: it stands with its list, which fill() sets
                part = lists[owner]
                part[4].append(name[:60])
                if selected:
                    part[2] += f" = {name[:60]}"
                continue
            number = number_of(node, kind, name, here, count)
            if kind in ("field", "list") and letters(value) != letters(name):
                name = f"{name} = {value[:80]}" if value else name
            state = [w for w, on in (("disabled", not enabled), ("on", checked or pressed or selected and kind != "field"),
                                     ("off", kind in ("checkbox", "switch", "choice") and not (checked or pressed or selected)),
                                     ("focused", focused and kind in ("field", "list"))) if on]
            part = [number, kind, name[:160], ", ".join(state), []]
            if kind == "list":
                lists[node] = part
            control = {"box": box, "part": part}
        if inside(row):
            line = lines[-1]
        else:
            row = None
            level = last and min(box[3], last[3]) - max(box[1], last[1]) > 0.5 * min(b.height, last[3] - last[1]) and box[0] >= last[0]
            if not (level and lines and lines[-1][1]):
                lines.append([False, []])
            line = lines[-1]
            last = box
        line[1].append(part)
        line[0] = line[0] or showing and b.width > 0
    for part in lists.values():
        part[4] = part[4][:MAX_OPTIONS] + ([f"and {len(part[4]) - MAX_OPTIONS} more"] if len(part[4]) > MAX_OPTIONS else [])
    return [line for line in lines if line[1]]


def place(n, width, height):
    """The middle of a numbered control, from the corner of its window. Scrolls the page to it when it is out of sight."""
    for tries in range(5):
        node = held[n]
        try:
            part = node.get_component_iface()
            box = part.get_extents(Atspi.CoordType.WINDOW)
            left, top = shadow(node, width, height)
            x, y = box.x + box.width // 2 - left, box.y + box.height // 2 - top
            if box.width > 1 and node.get_state_set().contains(Atspi.StateType.SHOWING) and 0 <= x < width and 0 <= y < height:
                return x, y
            if tries < 2:
                part.scroll_to(Atspi.ScrollType.ANYWHERE)
        except Exception:
            pass
        time.sleep(0.12)
        if tries in (0, 2):         # the page may have put a new one in its place
            page(None, None, True)
    raise RuntimeError("that control is not on the screen any more")


def value(n):
    if held[n].get_role() == ROLE.COMBO_BOX:
        return chosen(held[n])
    return " ".join((text_of(held[n]) or held[n].get_name() or "").split())


def push(n):
    found[-1] = held[n]
    return press(-1)


Atspi.init()
Atspi.set_timeout(400, 2000)
for line in sys.stdin:
    try:
        ask = json.loads(line)
        do = {"controls": controls, "press": press, "read": read, "at": at, "middle": middle, "dialog": dialog,
              "page": page, "place": place, "boxes": boxes, "value": value, "push": push}[ask.pop("do")]
        answer = {"ok": True, "result": do(**ask)}
    except Exception as e:
        answer = {"ok": False, "error": str(e) or type(e).__name__}
    print(json.dumps(answer), flush=True)
