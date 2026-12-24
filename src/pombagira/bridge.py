"""Talks to the GNOME extension over D-Bus.

Any program of this user can use the session bus, so two things are checked here, not assumed:
the bridge must be GNOME Shell itself (a program can take the extension's name while GNOME has
turned it off, for example while the screen is locked), and its signals are only believed when
GNOME Shell sent them (any program can send a signal that looks like a pressed shortcut).
"""

import json
import os
import sys
import threading

from jeepney import DBusAddress, DBusErrorResponse, MatchRule, message_bus, new_method_call
from jeepney.io.threading import DBusRouter, open_dbus_connection
from jeepney.low_level import HeaderFields

from . import config

NAME = "local.pombagira.Bridge"
ADDRESS = DBusAddress("/local/pombagira/Bridge", NAME, NAME)
SHELL = "gnome-shell"
VERSION = 4
CLAIM_SECONDS = 30      # the extension may ask the person first, for up to 20 s


class BridgeMissing(Exception):
    pass


class BridgeError(Exception):
    pass


class BridgeOld(BridgeError):
    """GNOME runs an older version of the extension until the next login."""


class NotAllowed(BridgeError):
    """The extension refused this program: it was not started by the person, or another one is in control."""


def shell_pid(pid):
    """True when the process is GNOME Shell. Its file can only be changed by the system."""
    try:
        return os.path.basename(os.readlink(f"/proc/{pid}/exe")) == SHELL
    except OSError:
        return False


class Bridge:
    """Safe to call from several threads, so apps can open at the same time.

    `claim=False` only checks the extension's version: nothing else is allowed without a claim.
    """

    def __init__(self, claim=True):
        self.connection = open_dbus_connection(bus="SESSION")
        self.router = DBusRouter(self.connection)
        self.owner = None           # GNOME Shell's unique name on the bus, once checked
        self.claimed = False
        try:
            self.attach(claim)
        except Exception:
            self.close()
            raise

    def close(self):
        self.router.close()
        self.connection.close()

    def _bus(self, method, signature=None, args=()):
        reply = self.router.send_and_get_reply(new_method_call(message_bus, method, signature, args), timeout=5)
        if reply.header.message_type.name == "error":
            raise DBusErrorResponse(reply)
        return reply.body[0]

    def attach(self, claim=True):
        """Finds GNOME Shell's extension, checks it is really GNOME Shell, and claims it. Again after an unlock."""
        try:
            owner = self._bus("GetNameOwner", "s", (NAME,))
            pid = self._bus("GetConnectionUnixProcessID", "s", (owner,))
        except DBusErrorResponse as e:
            raise BridgeMissing("the GNOME extension is not running") from e
        if not shell_pid(pid):
            raise BridgeError(f"another program (process {pid}) is using the GNOME extension's name")
        self.owner, self.claimed = owner, False
        version = self.version()
        if version < VERSION:
            raise BridgeOld("the old version of the GNOME extension is loaded. Log out and back in to load the new one")
        if claim:
            self._call("Claim", timeout=CLAIM_SECONDS)
            self.claimed = True

    def _send(self, method, signature, args, timeout, address=ADDRESS):
        if self.owner is None:
            raise BridgeMissing("the GNOME extension is not running")       # the screen is locked
        # The unique name, not the well-known one: a program that takes the name later is never asked.
        shell = DBusAddress(address.object_path, self.owner, address.interface)
        reply = self.router.send_and_get_reply(new_method_call(shell, method, signature, args), timeout=timeout)
        try:
            body = reply.body
            if reply.header.message_type.name == "error":
                raise DBusErrorResponse(reply)
        except DBusErrorResponse as e:
            if "ServiceUnknown" in e.name or "NameHasNoOwner" in e.name:
                raise BridgeMissing("the GNOME extension is not running") from e
            if "AccessDenied" in e.name:
                raise NotAllowed(str(e.data[0]) if e.data else "the GNOME extension refused") from e
            raise BridgeError(f"{e.name}: {e.data}") from e
        return body

    def version(self):
        try:
            return self._send("Version", None, (), 3)[0]
        except BridgeError as e:
            if "UnknownMethod" in str(e):
                return 2
            raise

    def _call(self, method, signature=None, args=(), timeout=30):
        body = self._send(method, signature, args, timeout)
        if not body:
            return {"ok": True}
        result = json.loads(body[0])
        if not result.get("ok"):
            error = result.get("error") or "unknown error"
            raise (NotAllowed if method == "Claim" else BridgeError)(error)
        return result

    def is_shell(self, message):
        return self.owner is not None and message.header.fields.get(HeaderFields.sender) == self.owner

    def show_screens(self):
        """A big number on each screen for a few seconds, counted from the left. Returns how many there are."""
        return self._call("ShowScreens", timeout=3)["screens"]

    def _desktop(self):
        return self._call("Context", timeout=5)

    def context(self):
        """What is open and installed, without Pombagira's own window: the agent must never operate itself."""
        context = self._desktop()
        own = config.APP_ID + ".desktop"
        # GNOME does not list dialogs. When nothing in the list has the focus, the newest window's dialog probably has it.
        if not any(w["focused"] for w in context["windows"]):
            newest = next(iter(context["windows"]), None)
            if newest and not newest["minimized"]:
                newest["dialog"] = True
        context["windows"] = [w for w in context["windows"] if w["app"] != own]
        context["apps"] = [a for a in context["apps"] if a["id"] != own]
        return context

    def open(self, app_id, new_window=False):
        return self._call("Open", "sb", (app_id, new_window))

    def place(self, window, slot, monitor=-1):
        return self._call("Place", "usi", (window, slot, monitor))

    def act(self, window, action):
        return self._call("Act", "us", (window, action))

    def show_folder(self, uri):
        files = DBusAddress("/org/freedesktop/FileManager1", "org.freedesktop.FileManager1", "org.freedesktop.FileManager1")
        reply = self.router.send_and_get_reply(new_method_call(files, "ShowFolders", "ass", ([uri], "")), timeout=10)
        if reply.header.message_type.name == "error":
            raise BridgeError(f"the file manager answered: {reply.body}")

    def pill(self, state, text="", detail="", level=0.0):
        self._call("Pill", "sssd", (state, text, detail, float(level)), timeout=3)

    def keys(self, accelerators):
        return self._call("Keys", "as", (list(accelerators),), timeout=3)

    def release(self):
        if self.claimed:
            self._call("Release", timeout=3)
            self.claimed = False

    def keep(self, secret):
        """GNOME Shell holds it until the next start or the end of the session. Nothing is written to disk."""
        self._call("Keep", "s", (secret,), timeout=3)

    def take(self):
        return self._call("Take", timeout=3).get("secret") or None

    def _listen(self, rule, name, heard):
        """Calls back on a thread of its own with each signal that fits. It listens before this returns, so none is lost."""
        messages = self.router.filter(rule, bufsize=32)
        queue = messages.__enter__()
        reply = self.router.send_and_get_reply(message_bus.AddMatch(rule), timeout=5)
        if reply.header.message_type.name == "error":
            raise BridgeError(f"cannot listen to GNOME: {reply.body}")

        def listen():
            while (message := queue.get()) is not None:
                heard(message)

        threading.Thread(target=listen, name=name, daemon=True).start()

    def on_presence(self, callback):
        """Calls back with False when the extension goes away (GNOME turns it off while the screen is locked) and
        True when it is back, checked and claimed again. By then it has forgotten our shortcuts."""
        rule = MatchRule(type="signal", interface="org.freedesktop.DBus", member="NameOwnerChanged",
                         path="/org/freedesktop/DBus")
        rule.add_arg_condition(0, ADDRESS.bus_name)

        def heard(message):
            # Only the bus itself announces owners.
            if message.header.fields.get(HeaderFields.sender) != "org.freedesktop.DBus":
                return
            here = bool(message.body[2])
            if here:
                try:
                    self.attach(self.claimed)
                except Exception as e:
                    print(f"bridge: {e}", file=sys.stderr, flush=True)
                    here = False
            if not here:
                self.owner = None
            callback(here)

        self._listen(rule, "bridge-presence", heard)

    def on_key(self, callback):
        """Calls back with the shortcut each time one of ours is pressed. Only GNOME Shell can say so."""
        rule = MatchRule(type="signal", interface=ADDRESS.interface, member="Key", path=ADDRESS.object_path)
        self._listen(rule, "bridge-keys", lambda message: self.is_shell(message) and callback(message.body[0]))


def connect(claim=True):
    """The way to the windows in this session: our extension or, until the next login, its stand-in."""
    from .standin import StandIn
    try:
        return Bridge(claim)
    except (BridgeMissing, BridgeOld):
        try:
            return StandIn()
        except BridgeMissing:
            pass
        raise
