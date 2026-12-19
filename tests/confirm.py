"""A garbled request asks "Did you mean …?" first. Yes does it, no does nothing.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/confirm.py      (needs the KolourPaint snap)
"""
import os
import threading
import time

from app_tools import check, done, wait
from stage import ROOT, SHOTS, files, start

apps = os.path.join(os.environ["XDG_DATA_HOME"], "applications")
os.makedirs(apps, exist_ok=True)
with open(os.path.join(apps, "org.kde.kolourpaint.desktop"), "w") as f:
    f.write(f"[Desktop Entry]\nType=Application\nName=KolourPaint\nCategories=Graphics;\n"
            f"Exec={ROOT}/tests/kolourpaint.sh\nStartupWMClass=org.kde.kolourpaint\n")
files()
robot, show = start(voice=False)
show.aliases["paint"] = "org.kde.kolourpaint.desktop"
asked = []


def answer(yes, photo=None):
    """Answers every question of the next request, and keeps the questions."""
    def go():
        while not stop.is_set():
            if wait(lambda: show.asking is not None or stop.is_set(), 1) and show.asking is not None:
                question = show.bridge_question if hasattr(show, "bridge_question") else ""
                asked.append(question)
                time.sleep(1)
                if photo and len(asked) == 1:
                    robot.photo(str(SHOTS / photo))
                show.reply(yes(len(asked)) if callable(yes) else yes)
                wait(lambda: show.asking is None, 3)
    stop = threading.Event()
    threading.Thread(target=go, daemon=True).start()
    return stop


def pixels():
    """Only KolourPaint's window: Pombagira's own bar changes the rest of the screen."""
    window = next(w for w in show.bridge.context()["windows"] if "KolourPaint" in w["title"])
    return show.hands.image(show.hands.clip(window["rect"])).tobytes()


try:
    wait(lambda: any("Kolour" in a["name"] for a in show.bridge.context()["apps"]), 12)
    show.carry_out("open paint")
    show.carry_out("draw a circle")
    before = pixels()
    lines = []
    show.say, real = (lambda text: (lines.append(text), real(text))[1]), show.say

    stop = answer(False, "confirm-ask.png")
    ok, words = show.carry_out("He raised this drawing")
    stop.set()
    question = next((l for l in lines if l.strip().startswith("? ")), "")
    check(f"a garbled request asks first: {question.strip()!r}", "Did you mean" in question)
    check(f"no does nothing: {words!r}", "did nothing" in words and pixels() == before)

    lines.clear()
    stop = answer(True)
    ok, words = show.carry_out("Rest to the left of the circle the sun")      # draw a sun to the left of the circle
    stop.set()
    time.sleep(1)
    check(f"yes does it: {words!r} after {[l.strip() for l in lines if l.strip().startswith('? ')]}", pixels() != before)

    lines.clear()
    ok, words = show.carry_out("draw a circle")
    check("a clear request does not ask", not any(l.strip().startswith("? ") for l in lines))
finally:
    show.close()
done()
