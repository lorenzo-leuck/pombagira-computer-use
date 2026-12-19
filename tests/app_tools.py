"""Helpers for tests that use the app's window in the hidden session."""
import os
import subprocess
import sys
import time

from stage import ROOT, SHOTS
from robot import Robot

from pombagira import config
from pombagira.bridge import Bridge

fails = 0
SHOTS.mkdir(parents=True, exist_ok=True)


def check(name, ok):
    global fails
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name}", flush=True)
    return ok


def wait(what, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.1)
    return False


def done():
    print("all passed" if not fails else f"{fails} failed")
    sys.stdout.flush()
    os._exit(bool(fails))


def engines():
    """Every process of ours that should be gone after Stop: the engine, both models, the microphone."""
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            box = open(f"/proc/{pid}/environ", "rb").read()
            line = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode()
        except OSError:
            continue
        if os.environ["XDG_RUNTIME_DIR"].encode() in box and any(
                k in line for k in ("pombagira.engine", "ears_worker", "dexter-server", "pw-record")):
            found.append(line[:90])
    return found


class Screen:
    own = config.APP_ID + ".desktop"

    def __init__(self):
        self.robot, self.bridge = Robot(), Bridge()
        self.robot.key("esc")
        time.sleep(0.5)
        self.robot.point_at(1280, 500)   # the first move only wakes the pointer up

    def raw(self):
        return self.bridge._call("Context", timeout=5)   # with our own window, which context() hides

    def window(self):
        return next((w for w in self.raw()["windows"] if w["app"] == self.own), None)

    def is_open(self, part):
        return any(part in (w["app"] or "") for w in self.raw()["windows"])

    def open(self):
        subprocess.run([str(ROOT / "scripts/install-app.sh")], check=True, stdout=subprocess.DEVNULL)
        check("the icon is in the dock", wait(lambda: any(a["id"] == self.own and a["dock"] >= 0 for a in self.raw()["apps"]), 12))
        self.bridge.open(self.own)
        check("clicking the icon opens the window", wait(self.window, 10))

    def _script(self, *words):
        return subprocess.run(["/usr/bin/python3", str(ROOT / "tests/press.py"), *words], capture_output=True, text=True)

    def press(self, name):
        return self._script("press", name).returncode == 0

    def read(self):
        return self._script("read").stdout
