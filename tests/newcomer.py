"""What somebody without models or a key sees, and a real download started, paused and resumed.

  POMBA_MODELS=$(mktemp -d) tests/headless.sh .venvs/app/bin/python tests/newcomer.py
"""
import os
import subprocess
import time
from pathlib import Path

from app_tools import Screen, check, done, wait
from stage import SHOTS

from pombagira import config

models = Path(os.environ["POMBA_MODELS"])
assert not (models / "hub").exists(), "point POMBA_MODELS at an empty folder"
os.environ["OPENAI_API_KEY"] = ""
subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", "prefer-dark"])
screen = Screen()
# An own copy of the project's .env must not count here, so ask for another server, which has no key.
config.save(config.load() | {"brain": config.DEFAULTS["brain"] | {
    "api": "chat", "base_url": "http://127.0.0.1:9/v1", "model": "", "key_env": "POMBA_SERVER_KEY"}})
screen.open()
check("it asks for the speech model first", wait(lambda: "Download the speech model to begin" in screen.read(), 10)) or print(screen.read())
screen.robot.photo(str(SHOTS / "new-1.png"))
size = lambda: sum(f.stat().st_size for f in models.rglob("*") if f.is_file())
check("download starts", screen.press("Download") and wait(lambda: size() > 20e6, 40))
time.sleep(1.5)
screen.robot.photo(str(SHOTS / "new-2.png"))
check("it says what it downloads, and how much", "Downloading the speech model" in screen.read()
      and "Downloading: " in screen.read() and " of 2.6 GB" in screen.read()) or print(screen.read())
check("the download can be paused", screen.press("Pause the download") and wait(lambda: "Resume" in screen.read(), 8))
before = size()
time.sleep(2)
check("nothing is downloaded while paused", size() == before)
check("it resumes where it was", screen.press("Resume") and wait(lambda: size() > before + 5e6, 40))
screen.robot.photo(str(SHOTS / "new-3.png"))
screen.bridge.act(screen.window()["id"], "close")
time.sleep(1.5)
before = size()
time.sleep(1.5)
check("closing the window stops the download", size() == before and not screen.window())
done()
