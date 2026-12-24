"""The .deb installed with the session already open, up to talking to it, with no log out. Then the next login.

  LOGGED_IN=1 DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/no_logout.py

It needs the internet: GNOME downloads Window Control from extensions.gnome.org.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from app_tools import check, done, engines, wait
from robot import Robot
from stage import ROOT, SHOTS

from pombagira import config
from pombagira.bridge import Bridge, BridgeMissing, connect
from pombagira.standin import StandIn

OURS = config.EXTENSION.name
SHOTS.mkdir(parents=True, exist_ok=True)
script = lambda *words: subprocess.run(["/usr/bin/python3", str(ROOT / "tests/press.py"), *words], capture_output=True, text=True)
press = lambda name: script("press", name).returncode == 0
read = lambda: script("read").stdout
known = lambda uuid: uuid in subprocess.run(["gnome-extensions", "list"], capture_output=True, text=True).stdout.split()
robot = Robot()
robot.key("esc")
robot.point_at(1280, 900)
photo = lambda name: robot.photo(str(SHOTS / f"no-logout-{name}.png"))
start = lambda: subprocess.Popen([str(ROOT / "scripts/pomba")])


def leave(app):
    app.terminate()
    app.wait(20)


def button(name):
    """The centre of a button of the notification on the screen, or None."""
    code = ("(() => { const find = a => a.label === '%s' && a.mapped ? a : a.get_children().map(find).find(x => x);"
            " const b = find(Main.messageTray); if (!b) return null; const [x, y] = b.get_transformed_position();"
            " return [x + b.width / 2, y + b.height / 2]; })()" % name)
    ok, answer = robot.call("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", "s", (code,))
    return json.loads(answer) if ok and answer else None


def running():
    try:
        Bridge(claim=False).close()
        return True
    except BridgeMissing:
        return False


if os.environ["LOGIN"] == "2":
    check("at the next login our extension runs by itself", running())
    check("and removes Window Control, with the app still closed", wait(lambda: not known(config.STAND_IN), 15)
          and wait(lambda: not config.STAND_IN_MARK.exists(), 2))
    app = start()
    check("everything is ready, the shortcuts too", wait(lambda: "Press play and talk" in read(), 15)
          and "next login" not in read()) or print(read())
    photo("8-next-login")
    leave(app)
    done()

shutil.copytree(config.EXTENSION, Path(os.environ["BOX"]) / "system/gnome-shell/extensions" / OURS)     # the package lands
check("GNOME does not see the extension of the package", not known(OURS) and not running())
app = start()
check("the app offers to turn it on", wait(lambda: "The GNOME extension needs to be turned on" in read(), 15))
check("one click", press("Turn On"))
check("it says what to do in GNOME's window", wait(lambda: "Press Install in GNOME's window" in read(), 5)) or print(read())
time.sleep(2)
photo("1-gnome-asks")
robot.key("esc")
check("refused: a log out does it too", wait(lambda: "log out once" in read(), 10)) or print(read())
check("and nothing was installed", not known(config.STAND_IN) and not config.STAND_IN_MARK.exists())
photo("2-refused")
leave(app)

app = start()
check("opened again, it offers the way without a log out", wait(lambda: "Press Install there" in read(), 15)) or print(read())
clicked = time.monotonic()
check("one click", press("Turn On") and wait(lambda: "Press Install in GNOME's window" in read(), 5))
time.sleep(2)
robot.key("enter")
check("ready, with no log out", wait(lambda: "Press play and talk" in read(), 30) and "log out" not in read().lower()) or print(read())
print(f"       {time.monotonic() - clicked:.0f} s after the click")
check("our own extension waits for the next login", not running())
photo("3-ready")

subprocess.Popen([sys.executable, str(ROOT / "tests/web.py")], stderr=subprocess.DEVNULL)
subprocess.Popen(["pw-loopback", "--capture-props=media.class=Audio/Sink node.name=fakespeaker",
                  "--playback-props=media.class=Audio/Source node.name=fakemic"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
say = lambda name: subprocess.run(["pw-play", "--target", "fakespeaker", str(ROOT / f"tests/voice/{name}.wav")], check=True)
bridge = connect()
check("the app will use the stand-in", isinstance(bridge, StandIn))
is_open = lambda part: any(part in w["app"] for w in bridge.context()["windows"])
check("play", press("Play") and wait(lambda: script("dialog").returncode == 0, 15))
time.sleep(1.5)
photo("4-share")
robot.approve_sharing()
check("it listens", wait(lambda: "I'm listening" in read(), 60)) or print(read())
photo("5-listening")
for voice in ("en1", "en2"):
    say(voice)
    time.sleep(1.5)
check("talking opens and places the apps", wait(lambda: is_open("TextEditor") and is_open("chrome"), 20))
time.sleep(2)
sides = {w["app"].split(".")[-2]: (w["rect"]["x"], w["rect"]["w"]) for w in bridge.context()["windows"]}
print("      ", sides)
photo("6-apps")

calculator = lambda: is_open("Calculator")
for answer in ("No", "Yes", "a spoken yes"):
    bridge.open("org.gnome.Calculator.desktop")
    time.sleep(1)
    say("close-en")
    check("closing asks first, in a notification", wait(lambda: button("Yes"), 10) and calculator())
    time.sleep(0.8)
    photo("7-question")
    if answer == "a spoken yes":
        say("yes")
    else:
        robot.click_at(*button(answer))
    check(f"{answer}: the question goes away", wait(lambda: not button("Yes"), 5))
    check("and the window stays" if answer == "No" else "and the window closes",
          calculator() if answer == "No" else wait(lambda: not calculator(), 5))
    time.sleep(1)
    check("and it goes on listening", "Paused" not in read())
check("Stop", press("Stop") and wait(lambda: "Press play and talk" in read(), 20) and wait(lambda: not engines(), 8)) or print(read())
leave(app)
sys.stdout.flush()
from app_tools import fails  # noqa: E402
os._exit(1 if fails else 75)      # and now the next login
