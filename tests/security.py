"""Other programs of this user cannot drive the desktop through Pombagira. Runs with the real rules,
not the open door the other hidden-session tests use:

  POMBA_TEST_SESSION=0 tests/headless.sh .venvs/app/bin/python tests/security.py

A "stranger" is any other program on the session bus: a script a package installed, an app.
"""
import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from jeepney import DBusAddress, new_method_call, new_signal
from jeepney.io.blocking import open_dbus_connection

from app_tools import check, config, done, wait
from robot import Robot
from stage import ROOT

from pombagira.bridge import VERSION, Bridge, BridgeError, NotAllowed

BRIDGE = DBusAddress("/local/pombagira/Bridge", "local.pombagira.Bridge", "local.pombagira.Bridge")
OWN = config.APP_ID + ".desktop"
robot = Robot()
robot.key("esc")
time.sleep(0.5)
robot.point_at(1280, 500)
stranger = open_dbus_connection(bus="SESSION")


def call(method, signature=None, body=()):
    reply = stranger.send_and_get_reply(new_method_call(BRIDGE, method, signature, body), timeout=30)
    return reply.header.message_type.name, reply.body


def claim_answering(key):
    """A program started from a terminal claims the bridge; the person answers GNOME's question with a key."""
    result = {}

    def claim():
        try:
            result["bridge"] = Bridge()
        except Exception as e:
            result["error"] = e
    thread = threading.Thread(target=claim)
    thread.start()
    time.sleep(2)
    robot.key(key)
    thread.join(25)
    return result


def log():
    path = config.HOME / "runs.log"
    return path.read_text() if path.exists() else ""


def ours(*names):
    """The windows or engines of this hidden session, never those of the real desktop or of another test."""
    session, found = f"XDG_RUNTIME_DIR={os.environ['XDG_RUNTIME_DIR']}".encode(), []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            words = Path(f"/proc/{pid}/cmdline").read_bytes()
            if any(n.encode() in words for n in names) and session in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
                found.append(int(pid))
        except OSError:
            pass
    return found


def end_ours():
    for pid in ours("pombagira.window", "pombagira.engine"):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def dialog():
    return subprocess.run(["/usr/bin/python3", str(ROOT / "tests/press.py"), "dialog"]).returncode == 0


# ---- a stranger, with nobody in control

check("anyone may ask the version", call("Version") == ("method_return", (VERSION,)))
for method, signature, body in [("Context", None, ()), ("Keys", "as", (["a"],)),
                                ("Pill", "sssd", ("ask", "Say yes to continue", "", 0.0)),
                                ("Open", "sb", ("org.gnome.Calculator.desktop", False)), ("Take", None, ())]:
    check(f"a stranger may not call {method}", call(method, signature, body)[0] == "error")

# ---- a terminal program: GNOME asks, and only a key pressed on this computer answers

refused = claim_answering("esc")
check("Esc refuses a program the person did not start", isinstance(refused.get("error"), NotAllowed))
mine = claim_answering("super+enter").get("bridge")
check("Super+Enter allows it", mine is not None)
check("then it may see the desktop", mine is not None and "windows" in mine.context())
check("strangers still may not", call("Context")[0] == "error")
kind, body = call("Claim")
check("and cannot claim it meanwhile", kind == "error" or not json.loads(body[0])["ok"])
try:
    mine.keys(["a"])
    plain = True
except BridgeError:
    plain = False
check("even the owner cannot grab a plain letter (it would read typing)", not plain)
mine.keys(["<Super>k"])
heard = []
mine.on_key(heard.append)
stranger.send(new_signal(BRIDGE, "Key", "s", ("<Super>k",)))
stranger.send(new_signal(BRIDGE, "Key", "s", ("<Super>Return",)))     # "yes" to a risky question
time.sleep(1)
check("look-alike shortcut signals from a stranger are ignored", heard == [])
robot.key("super+k")
check("the real key press arrives", wait(lambda: heard == ["<Super>k"], 5))
mine.keep("a secret")
check("a stranger cannot take what Pombagira keeps", call("Take")[0] == "error")
check("the owner can", mine.take() == "a secret")
mine.keys([])
mine.release()
mine.close()

# ---- the person's own starts need no question; a stranger's start of the app is refused

(config.HOME).mkdir(parents=True, exist_ok=True)
(config.HOME / "config.json").write_text('{"mouse_model": false}\n')      # faster starts; not what is tested
subprocess.run([str(ROOT / "scripts/install-app.sh")], check=True, stdout=subprocess.DEVNULL)
time.sleep(1)
running = lambda: bool(ours("pombagira.engine"))

robot.key("super+i")       # held by the extension, which starts the app's "play" action itself
check("Super+I starts Pombagira, which may control the desktop", wait(dialog, 40))
check("with no question", "not-allowed" not in log())
print("LOG1", log()[-1500:], flush=True)
robot.key("esc")
time.sleep(1)
end_ours()
check("(stopped)", wait(lambda: not running(), 20))

subprocess.Popen([str(ROOT / "scripts/pomba")], stderr=subprocess.DEVNULL)
time.sleep(4)
mine = claim_answering("super+enter").get("bridge")      # only to find the window; given back at once
window = next((w for w in mine._call("Context")["windows"] if w["app"] == OWN), None)
mine.release()
mine.close()
spot = subprocess.run(["/usr/bin/python3", str(ROOT / "tests/press.py"), "where", "Play"], capture_output=True, text=True).stdout.split()
check("the window and its play button are found", window is not None and len(spot) == 2)
size = log()
robot.click_at(window["rect"]["x"] + int(spot[0]), window["rect"]["y"] + int(spot[1]))
check("a click on play starts it, with no question", wait(dialog, 40) and "not-allowed" not in log()[len(size):])
print("LOG2", log()[len(size):][-1500:], flush=True)
robot.key("esc")
check("(stopped)", wait(lambda: not running(), 30))

time.sleep(9)       # nobody touches Pombagira's window now
size = len(log())
subprocess.run(["gdbus", "call", "--session", "--dest", config.APP_ID, "--object-path", "/io/github/abc_codes/Pombagira",
                "--method", "org.gtk.Actions.Activate", "play", "[]", "{}"], capture_output=True)
time.sleep(3)       # the engine starts and claims; GNOME asks the person, who did not press anything
robot.key("esc")
check("a stranger pressing play for the person is refused", wait(lambda: "not-allowed" in log()[size:], 30))
check("and it never reached the screen", not dialog())
print("LOG3", log()[size:][-1500:], flush=True)
end_ours()
done()
