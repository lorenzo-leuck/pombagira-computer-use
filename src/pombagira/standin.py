"""Stands in for our GNOME extension in the session Pombagira was installed in, so nobody has to log out first.

GNOME looks for extensions only at login. The exception are those it installs itself from extensions.gnome.org: they
run at once. So until the next login, Window Control from there lists and moves the windows, desk_helper.py lists and
opens the apps, and GNOME's notifications take the place of the pill. The methods and the answers are Bridge's.

What waits for the next login: the shortcuts, the pill and the numbers on the screens. Touching the mouse or the
keyboard still stops Pombagira, and a question can be answered by voice or with the notification's buttons.
"""

import html
import json
import threading
import time

from jeepney import DBusAddress, DBusErrorResponse, MatchRule

from . import config
from .bridge import Bridge, BridgeError, BridgeMissing, shell_pid
from .helper import Helper

SHELL = "org.gnome.Shell"
WINDOWS = DBusAddress("/org/gnome/Shell/Extensions/WindowControl", SHELL, "org.gnome.Shell.Extensions.WindowControl")
NOTES = DBusAddress("/org/freedesktop/Notifications", SHELL, "org.freedesktop.Notifications")
LOCK = DBusAddress("/org/gnome/ScreenSaver", SHELL, "org.gnome.ScreenSaver")

ANSWERS = {"yes": "<Super>Return", "no": "no"}      # the buttons of a question, as the conductor knows them
APPS_SECONDS = 5            # an app installed meanwhile shows up after this
OPEN_SECONDS, ACT_SECONDS = 20, 2
PLACE_SECONDS = 3           # Window Control waits up to 2 s for a window that does not answer, and does the next move after it
NEAR = 2                    # pixels
# Fractions of the usable screen area: x, y, width, height. The same as in the extension.
SLOTS = {"left": (0, 0, .5, 1), "right": (.5, 0, .5, 1), "top": (0, 0, 1, .5), "bottom": (0, .5, 1, .5),
         "center": (.15, .1, .7, .8)}
VENDORS = ("", "gnome-", "fedora-", "mozilla-", "debian-")


def app_of(window, apps):
    """The desktop file of the app a window belongs to, looked for the way GNOME Shell does it, or None. `apps` by id."""
    if window["gtk_application_id"] == config.APP_ID:
        return config.APP_ID + ".desktop"       # ours is always recognized: it must never operate itself
    for name in (window["sandboxed_app_id"], window["gtk_application_id"]):
        if f"{name}.desktop" in apps:
            return f"{name}.desktop"
    classes = [c for c in (window["wm_class_instance"], window["wm_class"]) if c]
    for name in classes:
        for app in apps.values():
            if app["wm_class"] == name:
                return app["id"]
    for name in classes:
        for spelled in (name, name.lower().replace(" ", "-")):
            for vendor in VENDORS:
                if f"{vendor}{spelled}.desktop" in apps:
                    return f"{vendor}{spelled}.desktop"
    return None


def spot(slot, area):
    """The rectangle of a position on the usable area of a screen, both as (x, y, width, height)."""
    x, y, w, h = area
    fx, fy, fw, fh = SLOTS[slot]
    return round(x + w * fx), round(y + h * fy), round(w * fw), round(h * fh)


def near(a, b):
    return all(abs(p - q) <= NEAR for p, q in zip(a, b))


def until(check, seconds, pause=0.03):
    """The first true answer of `check`, or None after the time."""
    end = time.monotonic() + seconds
    while not (found := check()):
        if time.monotonic() > end:
            return None
        time.sleep(pause)
    return found


def since(begin):
    return round((time.monotonic() - begin) * 1000)


class StandIn(Bridge):
    def __init__(self):
        self.desk = Helper("desk_helper.py", apart=True)
        self.desk_lock = threading.Lock()
        self.installed, self.installed_at = None, float("-inf")
        self.started = {}           # process -> the app we opened with it, for windows that do not say what they are
        self.note, self.asked = 0, False        # the notification on the screen, and whether it is a question
        self.noting = threading.RLock()         # one at a time: a second one would hide the question behind it
        self.locked = False
        super().__init__(claim=False)

    def close(self):
        self.desk.close()
        super().close()

    def attach(self, claim=False):
        """Finds GNOME Shell and Window Control in it. There is nothing to claim: GNOME's sharing dialog is what lets
        Pombagira use the screen, and in this session it always asks."""
        try:
            owner = self._bus("GetNameOwner", "s", (SHELL,))
            pid = self._bus("GetConnectionUnixProcessID", "s", (owner,))
        except DBusErrorResponse as e:
            raise BridgeMissing("GNOME Shell is not running") from e
        if not shell_pid(pid):
            raise BridgeError(f"another program (process {pid}) is using GNOME Shell's name")
        self.owner = owner
        self._windows()

    def _ask(self, address, method, signature=None, *args, timeout=5):
        body = self._send(method, signature, args, timeout, address)
        return body[0] if len(body) == 1 else body

    def _control(self, method, signature=None, *args):
        if self.locked:
            raise BridgeMissing("the screen is locked")
        try:
            return self._ask(WINDOWS, method, signature, *args)
        except BridgeError as e:
            if ".Unknown" in str(e):
                raise BridgeMissing("the GNOME extension is not running") from e
            raise

    # ---- seeing

    def _windows(self):
        """The one in use first. GNOME lists them from the bottom of the pile up."""
        windows = [w for w in json.loads(self._control("ListDetailed")) if not w["is_skip_taskbar"]]
        return sorted(reversed(windows), key=lambda w: not w["has_focus"])

    def _window(self, number):
        window = next((w for w in self._windows() if w["id"] == number), None)
        if not window:
            raise BridgeError("that window is no longer open")
        return window

    def _installed(self):
        with self.desk_lock:
            if time.monotonic() - self.installed_at > APPS_SECONDS:
                try:
                    self.installed = self.desk.ask(do="apps")
                except RuntimeError as e:
                    raise BridgeError(f"could not list the apps: {e}") from e
                self.installed_at = time.monotonic()
            return self.installed

    def _desktop(self):
        installed = self._installed()
        by_id = {a["id"]: a for a in installed["apps"]}
        windows = []
        for w in self._windows():
            app, r = app_of(w, by_id), w["frame_rect"]
            windows.append({"id": w["id"], "app": app or self.started.get(w["pid"]) or f"window:{w['id']}", "title": w["title"],
                            "pid": w["pid"], "monitor": w["monitor_index"], "focused": w["has_focus"], "minimized": w["is_minimized"],
                            "rect": {"x": r["x"], "y": r["y"], "w": r["width"], "h": r["height"]}})
        screens = sorted(json.loads(self._control("ListMonitors")), key=lambda m: m["index"])
        primary = next((m["index"] for m in screens if m["is_primary"]), 0)
        running = {w["app"] for w in windows}
        return {"ok": True, "windows": windows, "defaults": installed["defaults"],
                "apps": [a | {"running": a["id"] in running} for a in installed["apps"]],
                "monitors": [{"x": m["x"], "y": m["y"], "w": m["width"], "h": m["height"]} for m in screens],
                "primary": primary, "current": next((w["monitor"] for w in windows if w["focused"]), primary)}

    def show_screens(self):
        raise BridgeError(config.tr("I count the screens from the left. I can show the numbers on them after your next login",
                                    "Eu conto as telas da esquerda para a direita. Mostro os números nelas depois que você entrar de novo na sessão"))

    # ---- doing

    def open(self, app_id, new_window=False):
        begin = time.monotonic()
        desktop = self._desktop()
        app = next((a for a in desktop["apps"] if a["id"] == app_id), None)
        if not app:
            raise BridgeError(f"no app called {app_id}")
        before = {w["id"] for w in desktop["windows"]}
        mine = [w["id"] for w in desktop["windows"] if w["app"] == app_id]
        reuse = bool(mine) and not new_window
        pid = None
        if reuse:
            self._control("Activate", "t", mine[0])
        else:
            try:
                pid = self.desk.ask(do="launch", app=app_id, again=bool(mine))
            except RuntimeError as e:
                raise BridgeError(f"{app['name']} did not start: {e}") from e
            if pid:
                self.started[pid] = app_id
        started = since(begin)

        def ready():
            for w in self._windows():
                right = (w["id"] == mine[0] if reuse else
                         w["id"] not in before and (app_of(w, {app_id: app}) == app_id or w["pid"] == pid))
                drawn = w["has_been_shown"] and not w["is_hidden"] and min(w["frame_rect"]["width"], w["frame_rect"]["height"]) > 1
                if right and drawn:
                    return w["id"]
            return None
        window = until(ready, OPEN_SECONDS)
        if not window:
            raise BridgeError(f"{app['name']} started, but no window appeared")
        if not reuse:
            self._control("Activate", "t", window)      # GNOME did not start it, so it may not have the focus
        return {"ok": True, "window": window, "reused": reuse, "started_ms": started, "ready_ms": since(begin)}

    def place(self, window, slot, monitor=-1):
        begin = time.monotonic()
        if slot not in (*SLOTS, "full", "keep"):
            raise BridgeError(f"unknown position {slot}")
        now = self._window(window)
        monitor = now["monitor_index"] if monitor < 0 else monitor
        area = tuple(self._control("GetWorkarea", "i", monitor))
        if area[2] < 0:
            raise BridgeError("that monitor does not exist")
        if now["is_minimized"]:
            self._control("Unminimize", "t", window)
        exact = True
        if slot in SLOTS:
            how = self._settle(window, slot, spot(slot, area))
            exact, problem = how == "exact", None if how else "the window did not move"
        else:
            if now["monitor_index"] != monitor:
                self._control("MoveToMonitor", "ti", window, monitor)
            if slot == "full":
                self._control("Maximize", "t", window)
                done = until(lambda: near(self._rect(window), area), PLACE_SECONDS)
                problem = None if done else "the window refused to maximize"
            else:
                done = until(lambda: self._inside(window, area), PLACE_SECONDS)
                problem = None if done else "the window did not change monitor"
        self._control("Activate", "t", window)
        if problem:
            raise BridgeError(problem)
        return {"ok": True, "exact": exact, "rect": dict(zip("xywh", self._rect(window))), "ms": since(begin)}

    def _rect(self, window):
        return tuple(self._control("GetGeometry", "t", window))

    def _inside(self, window, area):
        """The middle of a window is on that screen."""
        x, y, w, h = self._rect(window)
        return area[0] <= x + w / 2 < area[0] + area[2] and area[1] <= y + h / 2 < area[1] + area[3]

    def _settle(self, window, slot, want):
        """Moves a window until it is there. "exact", "edge" for an app with a larger minimum size, or None."""
        at = want[:2]
        for ask in range(3):        # apps resize themselves while they start, so one time may not be enough
            if ask < 2:
                self._free("MoveResize", "tiiii", window, *want)
            else:
                self._free("Move", "tii", window, *at)
            if until(lambda: near(self._rect(window), want), 0.15):
                return "exact"
            try:
                now = self._control("WaitForGeometry", "tii", window, 100, PLACE_SECONDS * 1000)
            except BridgeError:
                return None
            if near(now, want):
                return "exact"
            # Kept against the edge it was sent to, so "bottom" still means the bottom.
            at = (want[0] + min(0, want[2] - now[2]) * (slot == "right"), want[1] + min(0, want[3] - now[3]) * (slot == "bottom"))
            # Smaller than asked is no minimum size: on the way to a larger screen GNOME first keeps it as small as the old one.
            if near(now, at) and (ask == 2 or now[2] >= want[2] - NEAR and now[3] >= want[3] - NEAR):
                return "edge"
        return None

    def _free(self, method, signature, window, *args):
        """Moves a window. GNOME does not move one that is maximized or tiled, so that ends first."""
        try:
            self._control(method, signature, window, *args)
        except BridgeError as e:
            if ".Refused" not in str(e):
                raise
            self._control("Unfullscreen" if "is fullscreen" in str(e) else "Unmaximize", "t", window)
            self._control(method, signature, window, *args)

    def act(self, window, action):
        self._window(window)
        if action not in ("focus", "minimize", "close"):
            raise BridgeError(f"unknown action {action}")
        self._control({"focus": "Activate", "minimize": "Minimize", "close": "Close"}[action], "t", window)

        def done():
            now = next((w for w in self._windows() if w["id"] == window), None)
            return not now if action == "close" else now and now["has_focus" if action == "focus" else "is_minimized"]
        if not until(done, ACT_SECONDS):
            raise BridgeError("it is still open, maybe asking you to save" if action == "close" else f"could not {action} it")
        return {"ok": True}

    # ---- talking to the person

    def pill(self, state, text="", detail="", level=0.0):
        """A notification for what the person must see. That it is listening or working shows in Pombagira's window."""
        if state == "listening":
            return          # comes many times a second, and must not take away the last answer
        asks = state == "ask" and bool(detail)      # with the keys that answer it. Without them it only says what to do
        # A question gets a number of its own, so a late click on the one before does not answer it.
        with self.noting:
            if asks or self.asked or state not in ("ask", "done", "error"):
                self._take_away()
            if state in ("ask", "done", "error"):
                self._notify(state, text, asks)

    def _notify(self, state, text, asks):
        title = (config.tr("Yes or no?", "Sim ou não?") if asks else config.tr("Your turn", "Sua vez") if state == "ask" else
                 config.tr("Done", "Pronto") if state == "done" else config.tr("Not done", "Não deu"))
        buttons = ["yes", config.tr("Yes", "Sim"), "no", config.tr("No", "Não")] if asks else []
        hints = {"desktop-entry": ("s", config.APP_ID), "transient": ("b", True), "urgency": ("y", 2 if state == "ask" else 1)}
        self.note, self.asked = self._ask(NOTES, "Notify", "susssasa{sv}i", "Pombagira", self.note, config.APP_ID, title,
                                          html.escape(text, quote=False), buttons, hints, -1), asks

    def _take_away(self):
        note, self.note, self.asked = self.note, 0, False
        if note:
            self._ask(NOTES, "CloseNotification", "u", note)

    def keys(self, accelerators):
        """Only an extension of ours can take keys. But when "yes" is no longer among them, the question was answered."""
        with self.noting:
            if self.asked and ANSWERS["yes"] not in accelerators:
                self._take_away()
        return {"ok": True}

    def on_key(self, callback):
        """The buttons of a question count as its keys. GNOME Shell tells only us, and only its word counts."""
        rule = MatchRule(type="signal", interface=NOTES.interface, member="ActionInvoked", path=NOTES.object_path)

        def heard(message):
            if self.is_shell(message) and self.asked and message.body[0] == self.note and message.body[1] in ANSWERS:
                callback(ANSWERS[message.body[1]])
        self._listen(rule, "standin-buttons", heard)

    def on_presence(self, callback):
        """Calls back with False when the screen is locked and True when it is unlocked. Window Control works through a
        lock, unlike our extension, so here we stop by ourselves."""
        rule = MatchRule(type="signal", interface=LOCK.interface, member="ActiveChanged", path=LOCK.object_path)

        def heard(message):
            if self.is_shell(message):
                self.locked = message.body[0]
                callback(not self.locked)
        self._listen(rule, "standin-lock", heard)
        self.locked = self._ask(LOCK, "GetActive")

    def keep(self, secret):
        pass        # there is no safe place for it, so the next play asks again

    def take(self):
        return None
