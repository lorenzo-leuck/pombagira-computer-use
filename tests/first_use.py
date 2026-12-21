"""The first login of a new account after the .deb was installed: no log out is needed.

  NEW_ACCOUNT=1 tests/headless.sh .venvs/app/bin/python tests/first_use.py

With an empty POMBA_DATA folder it also installs every package from the internet (several GB), as a new user does:

  POMBA_DATA=$(mktemp -d) NEW_ACCOUNT=1 tests/headless.sh .venvs/app/bin/python tests/first_use.py
"""
import os
import re
import subprocess
import sys
import time

from app_tools import check, done, wait
from robot import Robot
from stage import ROOT, SHOTS

from pombagira import config

PRESS = str(ROOT / "tests/press.py")
SHOTS.mkdir(parents=True, exist_ok=True)
read = lambda: subprocess.run(["/usr/bin/python3", PRESS, "read"], capture_output=True, text=True).stdout
press = lambda name: subprocess.run(["/usr/bin/python3", PRESS, "press", name], capture_output=True).returncode == 0
bridge = lambda: subprocess.run(["gdbus", "call", "--session", "--dest", "local.pombagira.Bridge", "--object-path", "/local/pombagira/Bridge",
                                 "--method", "local.pombagira.Bridge.Version"], capture_output=True).returncode == 0
fresh = not (config.VENVS / "app").exists()
robot = Robot()
robot.key("esc")
photo = lambda name: robot.photo(str(SHOTS / f"first-{name}.png"))
check("the extension is off at the first login", not bridge())
app = subprocess.Popen([str(ROOT / "scripts/pomba")])
if fresh:
    check("one click for everything", wait(lambda: "One click installs everything" in read(), 15))
    time.sleep(1)
    photo("1-start")
    check("install starts", press("Install") and wait(lambda: "Installing the packages" in read(), 10))
    seen, percents, end = [], [], time.monotonic() + int(os.environ.get("SECONDS_MAX", 900))
    while time.monotonic() < end and not (config.VENVS / ".root").exists() and app.poll() is None:
        text = read()
        line = next((t for t in text.splitlines() if re.search("(Downloading|Installing) .*(package|Python|Dexter)", t)
                     and "the packages…" not in t), "")
        number = re.search(r"(\d+)%", text)
        percents += [int(number[1])] if number else []
        if line and line != (seen or [""])[-1]:
            seen.append(line)
            print(f"   {percents[-1:]} {line}", flush=True)
            if len(seen) in (4, 12):
                photo(f"2-going-{len(seen)}")
        time.sleep(1)
    check("the packages are installed", wait(lambda: (config.VENVS / ".root").exists(), 5))
    check("the bar never went back", percents == sorted(percents))
    if any("Downloading" in s for s in seen):
        check("it named packages and sizes", any(re.search(r"Downloading .*: \S+, [\d.]+ [MG]B of", s) for s in seen))
        check("the bar moved along", len(set(percents)) > 5)
    else:
        print("   (all packages came from uv's cache, so no download was shown)")
else:
    check("it offers to turn the extension on", wait(lambda: "The GNOME extension needs to be turned on" in read(), 15))
    photo("1-off")
    check("one click", press("Turn On"))
check("the extension runs at once, with no log out", wait(bridge, 20))
if fresh and os.environ.get("POMBA_MODELS") and not (config.MODELS / "hub").exists():
    check("then the speech model downloads by itself", wait(lambda: re.search(r"Downloading: [\d.]+ [MG]B of 2.6 GB", read()), 30)
          and "Downloading the speech model" in read())
time.sleep(5)
photo("3-end")
check("and nobody asks for a log out", "log out" not in read().lower()) or print(read())
app.terminate()
app.wait(10)
sys.stdout.flush()
done()
