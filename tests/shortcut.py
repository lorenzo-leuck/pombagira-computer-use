"""The Super+I shortcut: starts with no window, and the second time without GNOME's dialog.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/shortcut.py
"""
import subprocess
import time

from app_tools import Screen, check, config, done, wait
from stage import ROOT

R = str(ROOT)
subprocess.Popen(["pw-loopback", "--capture-props=media.class=Audio/Sink node.name=fakespeaker",
                  "--playback-props=media.class=Audio/Source node.name=fakemic"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
screen = Screen()
log = lambda: (config.HOME / "runs.log").read_text().rsplit("===== ", 1)[-1] if running() and (config.HOME / "runs.log").exists() else ""
dialog = lambda: screen._script("dialog").returncode == 0
shown = lambda: screen.window() is not None
running = lambda: subprocess.run(["pgrep", "-f", "pombagira.window"], capture_output=True).returncode == 0
key = lambda: subprocess.Popen([R + "/scripts/pomba", "--play"], stderr=subprocess.DEVNULL)
listening = lambda: ' ready {}' in log()

time.sleep(2)
screen.robot.key("esc")       # a new session starts in the overview, which shrinks the dialog
time.sleep(1)
key()
check("first time: GNOME's dialog", wait(dialog, 15))
check("and no Pombagira window", not shown())
time.sleep(1.5)
screen.robot.approve_sharing()
check("after Share it listens", wait(listening, 90))
check("still no window", not shown())
print("LOG1", (config.HOME / "runs.log").read_text()[-1200:], flush=True)
listed = lambda: subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.impl.portal.PermissionStore",
                                 "--object-path", "/org/freedesktop/impl/portal/PermissionStore", "--method",
                                 "org.freedesktop.impl.portal.PermissionStore.List", "remote-desktop"],
                                capture_output=True, text=True).stdout.strip()
check("GNOME's choice is not left where other programs can list it", listed() in ("([],)", "(@as [],)"))
check("and no file holds it", not (config.HOME / "share-token").exists())
key()
check("the key again stops and leaves", wait(lambda: not running(), 25))
check("a new start", wait(lambda: not running(), 1) and not listening())
key()
time.sleep(4)
check("second time: no dialog", not dialog())
check("and it listens", wait(listening, 90))
check("with no window", not shown())
key()
check("stops again", wait(lambda: not running(), 25))
done()
