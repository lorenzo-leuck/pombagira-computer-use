"""Answering a window that waits: Save / Discard / Cancel, and a file name said on its own.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/save_dialog.py      (needs the KolourPaint snap)
"""
import os
import time

from app_tools import check, done, wait
from stage import HOME, ROOT, SHOTS, files, start

apps = os.path.join(os.environ["XDG_DATA_HOME"], "applications")
os.makedirs(apps, exist_ok=True)
with open(os.path.join(apps, "org.kde.kolourpaint.desktop"), "w") as f:
    f.write(f"[Desktop Entry]\nType=Application\nName=KolourPaint\nCategories=Graphics;\n"
            f"Exec={ROOT}/tests/kolourpaint.sh\nStartupWMClass=org.kde.kolourpaint\n")
files()
robot, show = start(voice=False)
show.aliases["paint"] = "org.kde.kolourpaint.desktop"
show.agent.ask = lambda question: True      # "Close KolourPaint?" yes
title = lambda: next((w["title"] for w in show.bridge.context()["windows"] if "KolourPaint" in w["title"]), None)
waiting = lambda: (show.agent.waiting() or [None])[0]


def say(text):
    ok, words = show.carry_out(text)
    time.sleep(1)
    return words


try:
    wait(lambda: any("Kolour" in a["name"] for a in show.bridge.context()["apps"]), 12)
    say("open paint")
    say("draw a circle")
    words = say("close paint")
    check(f"closing asks Save, Discard or Cancel: {words!r}", all(b in words for b in ('"Save"', '"Discard"', '"Cancel"')))
    words = say("Click on Save")
    check(f"Save opens the file window, and it asks for the name: {words!r}", "Save Image As" in str(waiting()) and "Name" in words)
    robot.photo(str(SHOTS / "save-1.png"))
    words = say("My drawing")
    field = next((f for f in (waiting() or {"fields": []})["fields"] if f["label"] == "Name"), {})
    check(f"the words go into the name: {field.get('text')!r}", "my drawing" in field.get("text", "").lower())
    time.sleep(2)
    check(f"and nothing is saved until the person says so: {words!r}", waiting() is not None and not any(HOME.glob("*rawing*")))
    robot.photo(str(SHOTS / "save-2.png"))
    words = say("save")
    check(f"save saves it, and closing finishes: {words!r}",
          wait(lambda: any(HOME.glob("*rawing*")), 8) and wait(lambda: title() is None, 5))

    say("open paint")
    say("draw a circle")
    words = say("fecha o paint")
    check(f"in Portuguese too: {words!r}", "Diga" in words)
    words = say("cancela")
    check(f"cancel keeps the drawing open: {words!r}", waiting() is None and title() is not None)
    say("close paint")
    words = say("discord")          # misheard Discard
    check(f"discard closes without saving: {words!r}", wait(lambda: title() is None, 5) and len(list(HOME.glob("*rawing*"))) == 1)
finally:
    show.close()
done()
