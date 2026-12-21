"""Plays the user in the hidden test session: presses real keys, clicks, and takes photos.

Uses GNOME's private remote-control service, which only the hidden session needs.
"""
from pathlib import Path
import os
import subprocess
import shutil
import threading
import time

from jeepney import DBusAddress, new_method_call
from jeepney.io.threading import DBusRouter, open_dbus_connection

MUTTER = "org.gnome.Mutter.RemoteDesktop"
KEYS = {"tab": 0xFF09, "enter": 0xFF0D, "esc": 0xFF1B, "space": 0x20, "down": 0xFF54, "super": 0xFFEB, "shift": 0xFFE1,
        "ctrl": 0xFFE3, "alt": 0xFFE9}


class Robot:
    def __init__(self):
        self.router = DBusRouter(open_dbus_connection(bus="SESSION"))
        path = self.call(MUTTER, "/org/gnome/Mutter/RemoteDesktop", MUTTER, "CreateSession")[0]
        self.session = path
        self.call(MUTTER, path, MUTTER + ".Session", "Start")

    def call(self, name, path, interface, member, signature=None, body=()):
        reply = self.router.send_and_get_reply(
            new_method_call(DBusAddress(path, name, interface), member, signature, body), timeout=15)
        if reply.header.message_type.name == "error":
            raise RuntimeError(f"{member}: {reply.body}")
        return reply.body

    def key(self, combo):
        syms = [KEYS.get(k) or ord(k) for k in combo.split("+")]
        for state, order in ((True, syms), (False, syms[::-1])):
            for sym in order:
                self.call(MUTTER, self.session, MUTTER + ".Session", "NotifyKeyboardKeysym", "ub", (sym, state))
                time.sleep(0.02)

    def move_mouse(self, dx, dy):
        self.call(MUTTER, self.session, MUTTER + ".Session", "NotifyPointerMotionRelative", "dd", (float(dx), float(dy)))

    def point_at(self, x, y, height=1080):
        # Start from the bottom-left corner: the top-left one opens the overview.
        self.move_mouse(-9000, 9000)
        time.sleep(0.05)
        self.move_mouse(x, y - (height - 1))

    def click_at(self, x, y, button=0x110):
        self.point_at(x, y)
        time.sleep(0.1)
        for state in (True, False):
            self.call(MUTTER, self.session, MUTTER + ".Session", "NotifyPointerButton", "ib", (button, state))
            time.sleep(0.05)

    def approve_sharing(self):
        """Clicks through GNOME's "Remote Desktop" dialog, as the user does once."""
        # The dialog takes a moment to answer to clicks, so look at the switch instead of trusting the time.
        on = lambda: subprocess.run(["/usr/bin/python3", str(Path(__file__).with_name("press.py")), "switch"]).returncode == 0
        time.sleep(0.8)
        for _ in range(5):
            if on():
                break
            self.click_at(1533, 463)   # Allow Remote Interaction
            time.sleep(0.6)
        self.click_at(1160, 667)   # the first monitor
        time.sleep(0.2)
        self.click_at(1566, 329)   # Share

    def photo(self, path):
        _, used = self.call("org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot",
                            "Screenshot", "bbs", (True, False, f"/tmp/pomba-photo-{os.getpid()}.png"))
        shutil.move(used, path)
