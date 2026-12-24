"""The first minutes after an update: the extension is turned off, or an old version is loaded.

  tests/headless.sh .venvs/app/bin/python tests/outdated.py
"""
import subprocess
import sys
import time

from app_tools import Screen, check, done, wait
from stage import ROOT, SHOTS

OLD = """
import sys
from gi.repository import Gio, GLib
xml = '<node><interface name="local.pombagira.Bridge"><method name="Context"><arg type="s" direction="out"/></method></interface></node>'
def up(bus, _name):
    bus.register_object("/local/pombagira/Bridge", Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], lambda *a: None, None, None)
Gio.bus_own_name(Gio.BusType.SESSION, "local.pombagira.Bridge", 0, up, None, None)
GLib.MainLoop().run()
"""
screen = Screen()
screen.open()
extension = lambda what: subprocess.run(["gnome-extensions", what, "bridge@pombagira.local"], check=True)
wait(lambda: "Press play and talk" in screen.read(), 10)
screen.bridge.act(screen.window()["id"], "close")
time.sleep(1)
extension("disable")
time.sleep(1)
app = subprocess.Popen([str(ROOT / "scripts/pomba")])
check("turned off: it offers to install", wait(lambda: "The GNOME extension needs to be turned on" in screen.read(), 10))
app.terminate()
app.wait(5)
old = subprocess.Popen(["/usr/bin/python3", "-c", OLD])
time.sleep(1)
app = subprocess.Popen([str(ROOT / "scripts/pomba")])
check("old version: it offers a way without a log out", wait(lambda: "Press Install there" in screen.read(), 10))
check("and the play button says so", "One last step to begin" in screen.read())
time.sleep(1)
screen.robot.photo(str(SHOTS / "old-1.png"))
app.terminate()
app.wait(5)
old.terminate()
app = subprocess.Popen([str(ROOT / "scripts/pomba")])
wait(lambda: "The GNOME extension needs to be turned on" in screen.read(), 10)
check("install turns the extension on", screen.press("Turn On") and wait(lambda: "Press play and talk" in screen.read(), 15)) or print(screen.read())
app.terminate()
app.wait(5)
sys.stdout.flush()
done()
