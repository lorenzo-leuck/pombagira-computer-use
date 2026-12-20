"""Play, and every way to answer GNOME's sharing dialog.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/share.py
"""
import subprocess
import sys
import time

from app_tools import Screen, check, config, done, engines, wait
from stage import ROOT, SHOTS, files

SWITCH, MONITOR, SHARE, CANCEL, REMEMBER = (1533, 463), (1160, 667), (1566, 329), (997, 329), (1190, 398)
files()
subprocess.Popen([sys.executable, str(ROOT / "tests/web.py")], stderr=subprocess.DEVNULL)
screen = Screen()
read, press = screen.read, screen.press
log = lambda: (config.HOME / "runs.log").read_text().rsplit("===== ", 1)[-1]
dialog = lambda: screen._script("dialog").returncode == 0


def click(*spots):
    time.sleep(2)
    for spot in spots:
        screen.robot.click_at(*spot)
        time.sleep(0.3)


def say(name):
    subprocess.run(["pw-play", "--target", "fakespeaker", str(ROOT / f"tests/voice/{name}.wav")], check=True)


def play():
    press("Play")
    return wait(dialog, 10)


screen.open()
wait(lambda: "Press play and talk" in read(), 10)
check("play opens the dialog", play())
time.sleep(1)
check("the switch as GNOME shows it, off: nothing turns it on behind the person's back",
      screen._script("switch").returncode != 0)
screen.robot.photo(str(SHOTS / "share-4.png"))
click(SWITCH, SHARE)
check("share without a monitor: it says to click one", wait(lambda: "before a monitor was clicked" in read(), 15) and "button: Play" in read())
time.sleep(4)
check("and the dialog does not come back by itself", not dialog())

play()
click(MONITOR, SHARE)
check("switch left off: it explains", wait(lambda: '"Allow Remote Interaction" was off' in read(), 15))
screen.robot.photo(str(SHOTS / "share-3.png"))

check("play opens it again", play())
click(CANCEL)
check("cancelled: it says so", wait(lambda: "No screen was chosen" in read(), 15))

play()
time.sleep(1)
press("Cancel")      # while GNOME's dialog waits, the button is the logo, and it cancels
check("cancel works while the dialog is open", wait(lambda: "Press play and talk" in read(), 20) and wait(lambda: not dialog(), 5)
      and wait(lambda: not engines(), 8))

play()
click(SWITCH, MONITOR, SHARE)
check("no microphone: it says so, and that stays", wait(lambda: "no microphone was found" in read(), 60))
subprocess.Popen(["pw-loopback", "--capture-props=media.class=Audio/Sink node.name=fakespeaker",
                  "--playback-props=media.class=Audio/Source node.name=fakemic"],
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2)
check("play tries again, without a dialog", press("Play") and wait(lambda: "I'm listening" in read(), 10) and not dialog())
check("a silent microphone is reported", wait(lambda: "I hear almost nothing" in read(), 20))
check("the mouse gets ready, with no second dialog", wait(lambda: 'mouse {"state": "ok"}' in log(), 90) and not dialog())
before = log().count("result {")
say("en3")
check("a search works", wait(lambda: log().count("result {") > before and '"ok": true' in log().rsplit("result {", 1)[1], 25))
press("Stop")
wait(lambda: "Press play and talk" in read(), 20)

play()
click(SWITCH, REMEMBER, MONITOR, SHARE)
check("not remembered: typing works, the mouse is off", wait(lambda: '"forgotten"' in log(), 30) and not dialog())
press("Stop")
wait(lambda: "Press play and talk" in read(), 20)
done()
