"""The app as a person uses it, in the hidden session: icon, window, play, talk, stop, close.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/app.py
"""
import subprocess
import sys
import time

from app_tools import Screen, check, done, engines, wait
from stage import ROOT, SHOTS, files

files()
subprocess.Popen([sys.executable, str(ROOT / "tests/web.py")], stderr=subprocess.DEVNULL)
subprocess.Popen(["pw-loopback", "--capture-props=media.class=Audio/Sink node.name=fakespeaker",
                  "--playback-props=media.class=Audio/Source node.name=fakemic"],
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


screen = Screen()
robot, bridge, press, read = screen.robot, screen.bridge, screen.press, screen.read
screen.open()
wait(lambda: "Press play and talk" in read(), 10)
time.sleep(1)
robot.photo(str(SHOTS / "app-1-setup.png"))
print(read())
check("the agent does not see its own window", not any(w["app"] == screen.own for w in bridge.context()["windows"]))

check("play can be pressed", press("Play"))
check("play asks for the screen at once", wait(lambda: screen._script("dialog").returncode == 0, 8))
time.sleep(1.5)
robot.photo(str(SHOTS / "app-2-loading.png"))
begin = time.monotonic()
robot.approve_sharing()
check("then it listens by itself", wait(lambda: "I'm listening" in read(), 60))
print(f"       {time.monotonic() - begin:.0f} s after the screen was chosen")
robot.photo(str(SHOTS / "app-4-live.png"))
check("one button only", "Pause listening" not in read() and "Allow…" not in read())
time.sleep(1.5)
later = "mouse model is still loading" in read()

for voice in ("en1", "en2"):
    subprocess.run(["pw-play", "--target", "fakespeaker", str(ROOT / f"tests/voice/{voice}.wav")], check=True)
    time.sleep(1.5)
check("talking opens both apps", wait(lambda: screen.is_open("TextEditor") and screen.is_open("chrome")))
robot.photo(str(SHOTS / "app-5-apps.png"))
bridge.open(screen.own)
time.sleep(1)
text = read()
check("the window lists what was said and done", "browser" in text and " s" in text)
robot.photo(str(SHOTS / "app-6-turns.png"))
print(text)

check("nothing spent yet: no spending line", "This session:" not in text)
subprocess.run(["pw-play", "--target", "fakespeaker", str(ROOT / "tests/voice/en3.wav")], check=True)   # needs the online model
check("the window shows tokens and dollars", wait(lambda: "This session:" in read(), 20))
bridge.open(screen.own)
time.sleep(1)
robot.photo(str(SHOTS / "app-8-spent.png"))
print(read())
check("the line opens the costs", press(next((l.split(": ", 1)[1] for l in read().splitlines() if "This session:" in l), "")))
time.sleep(1)
print(read())
check("costs: session, today, month, total", all(k in read() for k in ("Current session", "Today", "This month", "Total", "(current)")))
robot.photo(str(SHOTS / "app-9-costs.png"))
check("and back", press("Assistant") or screen._script("tab", "Assistant").returncode == 0)

if later:
    check("the mouse model gets ready later", wait(lambda: "mouse model is still loading" not in read(), 90))
    print(f"       {time.monotonic() - begin:.0f} s after play")
robot.key("super+k")
check("Super+K pauses", wait(lambda: "Paused" in read(), 5))
check("play resumes, without asking again", press("Play") and wait(lambda: "I'm listening" in read(), 5)
      and screen._script("dialog").returncode == 1)
check("stop can be pressed", press("Stop"))
check("the window is back at the start", wait(lambda: "Press play and talk" in read(), 20))
check("both models and the microphone are off", wait(lambda: not engines(), 8))
print(engines())

check("play works again", press("Play"))
check("and asks for the screen again", wait(lambda: screen._script("dialog").returncode == 0, 8))
time.sleep(1.5)
robot.approve_sharing()
check("and listens again", wait(lambda: "I'm listening" in read(), 60))
robot.photo(str(SHOTS / "app-7-again.png"))
raw_window = screen.window()
bridge.act(raw_window["id"], "close")
check("closing the window turns everything off", wait(lambda: not engines(), 20))
print(engines())
done()
