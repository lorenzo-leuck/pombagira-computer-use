"""Screen, keyboard and mouse, through the permission GNOME asks for once.

Built on Dexter's Wayland client. Dexter's model server is optional: without it
everything works except moving the mouse by description.
"""

import contextlib
import dataclasses
import io
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

from dexter_adapter_linux import WaylandAdapter
from dexter_client.errors import SessionError, UserTookControl
from dexter_client.session import open_session
from jeepney import DBusAddress, new_method_call
from jeepney.low_level import Array, DictEntry, Struct, Variant, parse_signature
from PIL import Image, ImageChops
from vla_client.screen import ScreenPoint, WindowInfo
from vla_client.session import LinkLoss, Phase, PointerHow
from vla_protocol import Rect

from dexter_client import ServerAddress

from . import config

logging.getLogger("vla_client").setLevel(logging.CRITICAL)

# Typed key by key only when every character is safe on any keyboard layout.
# Everything else is pasted, which also keeps accents right.
SAFE_TYPING = re.compile(r"^[A-Za-z0-9 .,\-/]{1,80}$")
ALIASES = {"return": "enter", "escape": "esc", "control": "ctrl", "super": "cmd", "win": "cmd", "meta": "cmd",
           "del": "delete", "pagedown": "page_down", "pageup": "page_up", "pgdn": "page_down", "pgup": "page_up",
           "arrowdown": "down", "arrowup": "up", "arrowleft": "left", "arrowright": "right", "spacebar": "space",
           "plus": "+", "minus": "-"}


class HandsError(Exception):
    pass


class TakenOver(HandsError):
    pass


class NoPermission(HandsError):
    """The person has not allowed typing and mouse control. Only they decide when GNOME asks."""


class Blocked(HandsError):
    """The mouse was about to press something that needs the person's OK. Nothing was pressed."""

    def __init__(self, label, point):
        super().__init__(f"it would press {label}")
        self.label, self.point = label, point


def screen_locked():
    """GNOME ends screen sharing when the screen locks, which is not the person taking the permission back."""
    try:
        out = subprocess.run(["gdbus", "call", "--session", "--timeout", "2", "--dest", "org.gnome.ScreenSaver", "--object-path",
                              "/org/gnome/ScreenSaver", "--method", "org.gnome.ScreenSaver.GetActive"],
                             capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "true" in out


STORE = DBusAddress("/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore",
                    "org.freedesktop.impl.portal.PermissionStore")
TABLE = "remote-desktop"


def _tuples(kind, value):
    """Gives back the tuples JSON turned into lists, as the D-Bus signature wants them."""
    if isinstance(kind, Variant):
        signature, inner = value
        return signature, _tuples(parse_signature(list(signature)), inner)
    if isinstance(kind, Struct):
        return tuple(_tuples(field, item) for field, item in zip(kind.fields, value))
    if isinstance(kind, Array) and isinstance(kind.elt_type, DictEntry):
        return {key: _tuples(kind.elt_type.fields[1], item) for key, item in value.items()}
    if isinstance(kind, Array) and not isinstance(value, bytes):
        return [_tuples(kind.elt_type, item) for item in value]
    return value


class PermissionStore:
    """GNOME's remembered "Share" answers. Every program of this user can read and write this store."""

    def __init__(self):
        self.connection = None

    def _call(self, method, signature=None, body=()):
        from jeepney.io.blocking import open_dbus_connection
        if self.connection is None:
            self.connection = open_dbus_connection(bus="SESSION")
        reply = self.connection.send_and_get_reply(new_method_call(STORE, method, signature, body), timeout=3)
        if reply.header.message_type.name == "error":
            raise HandsError(f"permission store: {reply.body}")
        return reply.body

    def take_out(self, token):
        """Removes the entry and returns it, so nobody can list it. None when it is not there."""
        try:
            permissions, data = self._call("Lookup", "ss", (TABLE, token))
            self._call("Delete", "ss", (TABLE, token))
        except HandsError:
            return None
        return {"token": token, "permissions": permissions, "data": data}

    def put_back(self, entry):
        body = (TABLE, True, entry["token"], entry["permissions"], entry["data"])
        self._call("Set", "sbsa{sas}v", _tuples(parse_signature(list("(sbsa{sas}v)")), body))

    def forget(self, app_id=config.APP_ID):
        """Deletes every remembered answer for this app, for example one left by an old version."""
        try:
            for token in self._call("List", "s", (TABLE,))[0]:
                if app_id in self._call("Lookup", "ss", (TABLE, token))[0]:
                    self._call("Delete", "ss", (TABLE, token))
        except HandsError:
            pass


class SealedTokens:
    """GNOME's permission, never left where other programs can find it.

    The portal keeps it in a store any program of this user can list, and with it they could control
    the screen with no dialog. So it stays there only for the moment the portal reads it. In between it
    is held by the GNOME extension, in memory, until the person logs out; nothing is written to disk.
    """

    def __init__(self, bridge=None, locked=screen_locked, patience=4.0, store=None):
        self.bridge, self.locked, self.patience = bridge, locked, patience
        self.store = store or PermissionStore()
        self.entry = None           # {"token", "permissions", "data"} while out of the store
        self.out = True             # False while the entry is in the store
        self.fetched = bridge is None

    def _fetch(self):
        if not self.fetched:
            self.fetched = True
            try:
                kept = self.bridge.take()
                self.entry = json.loads(kept) if kept else None
            except Exception:
                logging.getLogger("pombagira").debug("taking back the permission", exc_info=True)

    def _keep(self):
        if self.bridge:
            try:
                self.bridge.keep(json.dumps(self.entry) if self.entry else "")
            except Exception:
                logging.getLogger("pombagira").debug("handing over the permission", exc_info=True)

    def load(self):
        self._fetch()
        return self.entry["token"] if self.entry else None

    def unseal(self):
        """Puts the entry back just before the portal reads it."""
        self._fetch()
        if self.entry and self.out:
            try:
                self.store.put_back(self.entry)
                self.out = False
            except HandsError:
                self.entry = None

    def seal(self):
        """Takes the entry out again, whatever the portal answered."""
        if self.entry and not self.out:
            self.entry = self.store.take_out(self.entry["token"]) or None
        self.out = True
        self._keep()

    def replace(self, token):
        """The portal answers with a new token after every start; the old one is gone."""
        self.entry = self.store.take_out(token)
        self.out = True
        self._keep()

    def forget(self):
        """The person pressed play: GNOME asks again which screen to share."""
        self._fetch()
        self.entry = None
        self._keep()

    def clear(self):
        """Forgets the permission, unless it only ended because the screen is locking."""
        entry, self.entry = self.entry, None
        if entry and not self.out:
            self.store.take_out(entry["token"])
            self.out = True
        self._keep()
        if entry:
            threading.Thread(target=self._put_back_if_locked, args=(entry,), daemon=True).start()

    def _put_back_if_locked(self, entry):
        end = time.monotonic() + self.patience
        while time.monotonic() < end:
            if self.locked():
                if self.entry is None:
                    self.entry = entry
                    self._keep()
                return
            time.sleep(0.25)


def forget_listed_permissions():
    """Anything of ours the portal still lists is a leak: our own answer is never left there.

    Version 2 kept the permission in a file and left it listed in the store for anyone. Both go.
    """
    (config.HOME / "share-token").unlink(missing_ok=True)
    PermissionStore().forget()


def listener_of(port):
    """Inode of the socket listening on 127.0.0.1:port, or None."""
    want = f"0100007F:{port:04X}"
    try:
        lines = Path("/proc/net/tcp").read_text().splitlines()[1:]
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if fields[1] == want and fields[3] == "0A":     # 0A: listening
            return int(fields[9])
    return None


def owns_socket(pid, inode):
    try:
        return any(os.readlink(f"/proc/{pid}/fd/{fd}") == f"socket:[{inode}]" for fd in os.listdir(f"/proc/{pid}/fd"))
    except OSError:
        return False


def view_sizes(display):
    """The only view sizes the mouse model is given, smallest first.

    Each new size costs the model several seconds of preparation, so a few are
    prepared at the start and every window uses the smallest one that holds it.
    """
    sizes = {(min(960, display.w), min(720, display.h)), (display.w // 2, display.h), (display.w, display.h)}
    return sorted(sizes, key=lambda s: s[0] * s[1])


def view_for(area, display):
    """A standard-size view around a screen area, kept inside the display."""
    w, h = next(s for s in view_sizes(display) if s[0] >= area.w and s[1] >= area.h)
    x = min(max(area.x - (w - area.w) // 2, display.x), display.x + display.w - w)
    y = min(max(area.y - (h - area.h) // 2, display.y), display.y + display.h - h)
    return Rect(x, y, w, h)


class PreparedDesktop:
    """Dexter's mouse and keyboard, with three additions.

    It lists our standard views, because GNOME does not list windows to Dexter. It asks
    `hands.before_press` before the mouse button goes down. And it can draw any path.
    """

    def __init__(self, desktop, display, hands=None):
        self._desktop, self._display, self._hands = desktop, display, hands
        self._swallow = False

    QUIET = {"display_rects", "list_windows", "position"}     # the rest sends input

    def _ours(self):
        return self._hands.watch.ours() if self._hands else contextlib.nullcontext()

    def apply(self, command):
        with self._ours():
            self._apply(command)

    def _apply(self, command):
        hands = self._hands
        if hands and hands.before_press and command.left_down and not self._desktop.left_down and not self._swallow:
            label = hands.before_press(command.position)
            if label:
                hands.blocked = Blocked(label, command.position)
                self._swallow = True
                # Not from here: this runs on the thread that stop() waits for.
                threading.Thread(target=hands.stop, daemon=True).start()
        if not command.left_down:
            self._swallow = False
        if self._swallow:
            command = dataclasses.replace(command, left_down=False)
        self._desktop.apply(command)

    def drag(self, start, end, stopped):
        with self._ours():
            self._drag(start, end, stopped)

    def _drag(self, start, end, stopped):
        path, self._hands.path = (self._hands.path, None) if self._hands else (None, None)
        if not path:
            return self._desktop.drag(start, end, stopped)
        self._desktop.move(path[0], stopped)
        stopped.wait(0.08)
        if stopped.is_set():
            return
        self._desktop.send_button("left", 1)
        try:
            stopped.wait(0.06)
            for point in path[1:]:
                if stopped.is_set():
                    return
                self._desktop.send_motion(point)
                stopped.wait(0.009)
            stopped.wait(0.05)
        finally:
            self._desktop.send_button("left", 0, releasing=True)

    def __getattr__(self, name):
        thing = getattr(self._desktop, name)
        if name in self.QUIET or not callable(thing):
            return thing

        def sending(*args, **kwargs):
            with self._ours():   # the moment our input goes out, so the watch knows it is not the person's
                return thing(*args, **kwargs)
        return sending

    def list_windows(self):
        d = self._display()
        return tuple(WindowInfo(n, "view", "", Rect(d.x, d.y, w, h)) for n, (w, h) in enumerate(view_sizes(d)))


class InputWatch:
    """Notices the person's own mouse and keyboard, on every monitor, the moment they use them.

    GNOME counts the time since the last input of any kind. Ours resets it too, but every key and mouse event
    of ours passes through PreparedDesktop, which notes when: input we did not send is the person's.
    While our mouse is moving, Dexter's cursor watch does the job.
    """

    POLL = 0.08
    OURS = 0.04     # our input reaches GNOME before our call returns; this is spare

    def __init__(self, on_person, idle_ms=None):
        self.on_person = on_person
        self.idle_ms = idle_ms or self._ask_gnome
        self.sending, self.sent = 0, float("-inf")
        self.lock = threading.Lock()
        self.connection = None
        self.last = float("-inf")       # the person's last input that we noticed
        self.started = False

    @contextlib.contextmanager
    def ours(self):
        with self.lock:
            self.sending += 1
        try:
            yield
        finally:
            with self.lock:
                self.sending -= 1
                self.sent = time.monotonic()

    def start(self):
        if not self.started:
            self.started = True
            threading.Thread(target=self._run, name="input-watch", daemon=True).start()

    def _ask_gnome(self):
        from jeepney import DBusAddress, new_method_call
        from jeepney.io.blocking import open_dbus_connection
        if self.connection is None:
            self.connection = open_dbus_connection(bus="SESSION")
        monitor = DBusAddress("/org/gnome/Mutter/IdleMonitor/Core", bus_name="org.gnome.Mutter.IdleMonitor",
                              interface="org.gnome.Mutter.IdleMonitor")
        return self.connection.send_and_get_reply(new_method_call(monitor, "GetIdletime"), timeout=1).body[0]

    def look(self, now=None):
        """One check. Returns when the person's input came, or None."""
        now = time.monotonic() if now is None else now
        try:
            at = now - self.idle_ms() / 1000
        except Exception:
            self.connection = None
            return None
        if self.last == float("-inf"):
            self.last = at          # what came before the watch is history
            return None
        with self.lock:
            busy, sent = self.sending, self.sent
        if busy or at <= sent + self.OURS or at <= self.last + 0.05:
            return None
        self.last = at
        self.on_person(at)
        return at

    def _run(self):
        while True:
            self.look()
            time.sleep(self.POLL)


class Streak:
    """Notices when a person moves the mouse while ours is moving too. A single twitch does not count."""

    def __init__(self, seconds=0.1, gap=0.3):
        self.seconds, self.gap = seconds, gap
        self.start = self.last = float("-inf")

    def moved(self, at):
        if at - self.last > self.gap:
            self.start = at
        self.last = at
        return at - self.start >= self.seconds


class Adapter(WaylandAdapter):
    def __init__(self, tokens, hands):
        super().__init__(tokens)
        self.on_user_mouse, self.hands = hands._user_moved, hands

    def attempt(self):
        """The remembered permission is in the portal's store only while the portal reads it."""
        self.tokens.unseal()
        try:
            super().attempt()
        finally:
            self.tokens.seal()

    def watch_mouse(self, callback, on_failure):
        # Dexter only looks for the person during an action. We also care between actions.
        def moved(at):
            self.on_user_mouse(at)
            callback(at)
        return super().watch_mouse(moved, on_failure)

    def desktop(self):
        desktop = super().desktop()
        return PreparedDesktop(desktop, lambda: desktop.display_rects()[0], self.hands)


class MouseServer:
    """Runs Dexter's model on the GPU, reachable only from this computer."""

    def __init__(self):
        self.ready = threading.Event()
        self.start()

    def start(self):
        self.ready.clear()
        self.checked = False
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.key = secrets.token_hex(16)
        env = os.environ | {"HF_HOME": str(config.MODELS), "HF_HUB_OFFLINE": "1", "DEXTER_SERVER_KEY": self.key}
        self.process = subprocess.Popen(
            [config.ROOT / ".venvs/dexter-server/bin/dexter-server", "serve", "--host", "127.0.0.1",
             "--port", str(self.port), "--device", "cuda:0"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        threading.Thread(target=self._watch, args=(self.process,), daemon=True).start()

    def _watch(self, process):
        for line in process.stderr:
            if "serving on" in line and process is self.process:
                self.ready.set()

    def ensure(self):
        """Starts the model again if it crashed."""
        if self.process.poll() is not None:
            self.start()

    def address(self):
        if not self.ready.is_set() or self.process.poll() is not None:
            return None
        if not self.checked:
            # The port was free a moment before the server took it. Make sure no other program took it instead:
            # the mouse would follow whatever answers there, and it would learn the key.
            inode = listener_of(self.port)
            if inode is None or not owns_socket(self.process.pid, inode):
                logging.getLogger("pombagira").warning("mouse model: port %s belongs to another program", self.port)
                return None
            self.checked = True
        return ServerAddress(f"ws://127.0.0.1:{self.port}/ws", self.key)

    def close(self):
        self.process.terminate()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()


class Hands:
    def __init__(self, server=None, tokens=None):
        self.server = server
        self.tokens = tokens or SealedTokens()
        self.session = None
        self.streak = Streak()
        self.on_takeover = None     # called when the person keeps moving the mouse
        self.lock = threading.RLock()
        self.before_press = None    # (point) -> label that needs an OK, or None
        self.blocked = None         # what before_press stopped
        self.path = None            # points of the stroke being drawn
        self.address = None         # the mouse model this session is connected to
        self.missed = False         # something needed the permission and did not have it
        self.watch = InputWatch(self._person_used)

    def allowed(self):
        """True when GNOME will not have to ask: it already said yes, or remembers it."""
        return bool(self.session and self.session.live()) or self.tokens.load() is not None

    def _user_moved(self, at):
        """Dexter's cursor watch, while our own mouse is moving."""
        if self.streak.moved(at) and self.on_takeover:
            self.on_takeover(self.streak.start)

    def _person_used(self, at):
        """GNOME's count of input, between our own actions: any mouse or key, on any monitor."""
        if self.on_takeover:
            self.on_takeover(at)

    def person_busy(self, seconds=0.5):
        """True while the person is using the mouse or the keyboard."""
        return time.monotonic() - max(self.streak.last, self.watch.last) < seconds

    # ---- session

    def open(self, ask=False):
        """Opens the screen-sharing session. GNOME's dialog may only appear with `ask`, never by surprise."""
        with self.lock:
            address = self.server.address() if self.server else None
            if self.session and self.session.live():
                if address is None or address == self.address:
                    return self.session
                self.close()  # the mouse model finished loading: reconnect with it
            if not ask and not self.allowed():
                self.missed = True
                raise NoPermission("I need your permission to type and use the mouse. Press play in Pombagira's window")
            self.watch.start()
            self.session = open_session(Adapter(self.tokens, self), address, prompt=lambda _p: True,
                                        link_loss=LinkLoss.KEEP_LOCAL)
            self.address = address
            return self.session

    def close(self):
        with self.lock:
            session, self.session = self.session, None
            if session:
                try:
                    session.close()
                except Exception:
                    logging.getLogger("pombagira").debug("closing the screen session", exc_info=True)

    def stop(self):
        session = self.session
        if session:
            session.stop()

    def _do(self, work):
        for attempt in (1, 2):
            try:
                return work(self.open())
            except UserTookControl as e:
                self.close()
                raise TakenOver("you used the mouse, so I stopped") from e
            except SessionError as e:
                self.close()
                if attempt == 2:
                    raise HandsError(str(e)) from e

    @property
    def display(self):
        return self._do(lambda s: s.displays()[0])

    # ---- seeing

    def image(self, rect=None):
        jpeg = self._do(lambda s: s.frame(rect or s.displays()[0])).jpeg
        return Image.open(io.BytesIO(jpeg)).convert("RGB")

    def clip(self, r):
        """The part of a window that is on the shared screen, or None."""
        d = self.display
        x, y = max(r["x"], d.x), max(r["y"], d.y)
        right, bottom = min(r["x"] + r["w"], d.x + d.w), min(r["y"] + r["h"], d.y + d.h)
        return Rect(x, y, right - x, bottom - y) if right - x > 60 and bottom - y > 60 else None

    # ---- keyboard

    def press(self, combo):
        keys = [ALIASES.get(k, k) for k in combo.lower().replace(" ", "").replace("++", "+plus").split("+") if k]
        self._do(lambda s: s.press_keys(keys))

    def type(self, text):
        if SAFE_TYPING.match(text):
            self._do(lambda s: s.type_text(text))
        else:
            self._paste(text)

    def _paste(self, text):
        """Pastes with Shift+Insert, which works in editors, browsers and terminals.

        Same method as Myno Audio Transcription: fill both clipboards, paste, put the old ones back.
        """
        places = ((), ("--primary",))
        before = [self._read_clipboard(p) for p in places]
        for place in places:
            subprocess.run(["wl-copy", *place, "--type", "text/plain;charset=utf-8"], input=text.encode(),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=True)
        time.sleep(0.12)
        self._do(lambda s: s.press_keys(["shift", "insert"]))
        time.sleep(0.5)  # the app reads the clipboard in its own time
        for place, old in zip(places, before):
            if old is not None:
                subprocess.run(["wl-copy", *place], input=old, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)

    @staticmethod
    def _read_clipboard(place):
        try:
            return subprocess.run(["wl-paste", "--no-newline", "--type", "text", *place],
                                  capture_output=True, check=True, timeout=1).stdout
        except (OSError, subprocess.SubprocessError):
            return None

    # ---- mouse

    def wait_mouse(self, seconds=90):
        """Waits until the mouse model is loaded and prepared."""
        end = time.monotonic() + seconds
        self.server.ensure()
        if not self.server.ready.wait(seconds):
            return False
        session = self.open()
        while session.state().phase is Phase.OPENING and time.monotonic() < end:
            time.sleep(0.02)
        state = session.state()
        if state.phase is not Phase.READY:
            logging.getLogger("pombagira").warning("mouse model: %s %s", state.phase.value, state.detail or "")
        return state.phase is Phase.READY

    def point(self, instruction, rect, timeout=6):
        """Lets Dexter carry out one mouse instruction inside a screen area."""
        if not self.server:
            raise HandsError("the mouse model is turned off")
        if not self.wait_mouse():
            raise HandsError("the mouse model did not start")
        self.blocked = None
        for _ in range(2):   # a second try starts from a new mouse position, which often is enough
            result = self._do(lambda s: s.pointer(instruction, view_for(rect, s.displays()[0]), timeout_s=timeout))
            if self.blocked:
                raise self.blocked
            if result.how in (PointerHow.RELEASED, PointerHow.COMPLETE):
                return result.seconds
            if result.how is PointerHow.STOPPED:
                break
        raise HandsError(f"the mouse could not do it ({result.how.value})")

    def click_at(self, point):
        self._do(lambda s: s.click(point))

    def move_to(self, x, y):
        self._do(lambda s: s.move(ScreenPoint(x, y)))

    def stroke(self, points):
        """Holds the button and follows the points."""
        def draw(session):
            self.path = [ScreenPoint(x, y) for x, y in points]
            session.drag(self.path[0], self.path[-1])
        self._do(draw)

    def scroll(self, rect, notches):
        self._do(lambda s: s.scroll(ScreenPoint(rect.x + rect.w // 2, rect.y + rect.h // 2), notches))


def changed(before, after, threshold=12):
    """Share of the picture that changed, 0 to 1. Used to prove an action did something."""
    if before.size != after.size:
        return 1.0
    diff = ImageChops.difference(before.resize((480, 270)), after.resize((480, 270))).convert("L")
    hist = diff.histogram()
    return sum(hist[threshold:]) / sum(hist)
