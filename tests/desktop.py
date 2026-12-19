"""Real-desktop details, in the hidden session: the remembered Share permission, a window on
the other monitor, and the clipboard left as it was.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/desktop.py
"""
import os
import subprocess
import sys
import threading
import time

from stage import start

from pombagira import config
from pombagira.conductor import Conductor
from pombagira.hands import PermissionStore

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name}", flush=True)


robot, show = start(voice=False, mouse=False)
token = show.hands.session and show.hands.tokens.load()
listed = PermissionStore()._call("List", "s", ("remote-desktop",))[0]
check("the permission is kept, but not where other programs can list it", token and token not in listed)
check("and no file holds it", not (config.HOME / "share-token").exists())
show.close()

show = Conductor(voice=False, mouse=False)
opened = threading.Thread(target=show.hands.open, daemon=True)
opened.start()
opened.join(8)
check("the second start needs no Share dialog", not opened.is_alive())

editor = show.bridge.open("org.gnome.TextEditor.desktop", False)["window"]
show.bridge.place(editor, "left", 1)
time.sleep(0.8)
subprocess.run(["wl-copy"], input=b"my own text", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
show.agent.request, show.agent.looked = "", True
result = show.agent.do("type", "olá, ação número 1")
time.sleep(0.8)
window = next(w for w in show.bridge.context()["windows"] if w["id"] == editor)
check(f"a window on the other monitor is brought over and typed into ({result})", window["rect"]["x"] < 2560
      and "olá, ação número 1" in (show.eyes.read(window) or ""))
check("the clipboard is put back", subprocess.run(["wl-paste", "-n"], capture_output=True).stdout == b"my own text")
show.close()
sys.stdout.flush()
os._exit(bool(fails))
