"""What breaks an assistant that stays on: locking the screen, crashes, the mouse, hanging steps. And drawing.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/hours.py
"""
import json
import math
import os
import subprocess
import sys
import threading
import time

from app_tools import check, done, wait
from stage import HOME, ROOT, SHOTS, files, start

from pombagira import conductor

os.environ["PAINT_LOG"] = str(HOME / "paint.json")
apps = os.path.join(os.environ["XDG_DATA_HOME"], "applications")
os.makedirs(apps, exist_ok=True)
with open(os.path.join(apps, "org.test.Paint.desktop"), "w") as f:
    f.write(f"[Desktop Entry]\nType=Application\nName=Paint\nCategories=Graphics;\nExec=env PAINT_LOG={HOME}/paint.json "
            f"/usr/bin/python3 {ROOT}/tests/paint.py\nStartupWMClass=org.test.Paint\n")
files()
subprocess.Popen(["pw-loopback", "--capture-props=media.class=Audio/Sink node.name=fakespeaker",
                  "--playback-props=media.class=Audio/Source node.name=fakemic"],
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
log = []
robot, show = start(say=lambda t: (log.append(t), print(t)))
paint = lambda: json.loads((HOME / "paint.json").read_text())
is_open = lambda part: any(part in (w["app"] or "") for w in show.bridge.context()["windows"])
extension = lambda what: subprocess.run(["gnome-extensions", what, "bridge@pombagira.local"], check=True)


def roundness(stroke):
    """Average radius, and how far points stray from it."""
    x, y = (sum(p[i] for p in stroke) / len(stroke) for i in (0, 1))
    sizes = [math.hypot(p[0] - x, p[1] - y) for p in stroke]
    mean = sum(sizes) / len(sizes)
    return mean, max(abs(s - mean) for s in sizes) / mean, (x, y)


def ask(text):
    ok, words = show.carry_out(text)
    time.sleep(0.5)
    return ok, words


try:
    wait(lambda: any("Paint" in a["name"] for a in show.bridge.context()["apps"]), 12)
    ask("open paint")
    show.bridge.place(next(w["id"] for w in show.bridge.context()["windows"] if "Paint" in w["title"]), "full", 0)
    time.sleep(0.6)
    print("== drawing")
    ask("draw a circle")
    strokes = paint()["strokes"]
    size, error, first = roundness(strokes[0]) if strokes else (0, 1, (0, 0))
    check(f"a real circle: radius {size:.0f} px, off by {error:.0%}", len(strokes) == 1 and size > 30 and error < 0.06)
    robot.photo(str(SHOTS / "draw-1.png"))
    robot.point_at(1500, 300)
    time.sleep(1)
    ask("I drew a circle, now draw another one just like it on its right side")
    strokes = paint()["strokes"]
    two = roundness(strokes[-1]) if len(strokes) > 1 else (0, 1, (0, 0))
    check(f"copies it beside the first: radius {two[0]:.0f} px", len(strokes) == 2 and two[1] < 0.06 and math.dist(two[2], first) > size + two[0] - 4)
    robot.photo(str(SHOTS / "draw-2.png"))

    print("== what is really under the mouse")
    asked = []
    real_ask, show.agent.ask = show.agent.ask, lambda q: asked.append(q)
    window = next(w for w in show.bridge.context()["windows"] if w["focused"])
    _, app = show.agent.focused(show.bridge.context())
    from pombagira.target import find_words
    area = show.hands.clip(window["rect"])
    spot = find_words(show.hands.image(area), "Delete all")
    show.agent.thinking, show.agent.touching = True, None
    # The planner calls it something harmless, and the mouse lands on Delete.
    real_point = show.hands.point
    from vla_client.screen import MouseCommand, ScreenPoint

    def land_on_delete(words, rect):
        target = ScreenPoint(area.x + spot[0], area.y + spot[1])
        desktop = show.hands.session.desktop
        show.hands.blocked = None
        for down in (False, True, False):
            desktop.apply(MouseCommand(target, down, False, 0))
            time.sleep(0.05)
        if show.hands.blocked:
            raise show.hands.blocked
    show.hands.point = land_on_delete
    try:
        show.agent.aim("Click the round thing", window, app)
    except Exception as e:
        print(f"    {type(e).__name__}: {e}")
    show.hands.point = real_point
    check(f"Delete under another name asks first {asked}", bool(asked) and "elete" in asked[0] and paint()["deleted"] == 0)
    show.agent.ask = lambda q: asked.append(q) or True
    print("   ", show.agent.do("click", "Delete all"))
    time.sleep(0.5)
    check("with the OK, a label only visible on screen is clicked exactly", paint()["deleted"] == 1)
    show.agent.thinking = False
    robot.photo(str(SHOTS / "delete.png"))
    show.agent.ask = real_ask

    print("== the person uses the mouse")
    stop = threading.Event()

    def wiggle():
        n = 0
        while not stop.is_set():
            robot.move_mouse(5 if n % 20 < 10 else -5, 2 if n % 2 else -2)
            n += 1
            time.sleep(0.02)
    person = threading.Thread(target=wiggle)
    person.start()
    time.sleep(1.2)
    ok, words = ask("open the calculator and then tell me what is open")
    check(f"moving the mouse does not block opening apps ({words})", ok and is_open("Calculator"))
    stop.set()
    person.join()

    def typing(turns, cancelled):
        for _ in range(40):
            yield "type hello "
    real, show.agent.brain.lines = show.agent.brain.lines, typing
    ask("open text editor")
    job = threading.Thread(target=show.carry_out, args=("type a lot",))
    job.start()
    time.sleep(2)
    stop.clear()
    person = threading.Thread(target=wiggle)
    person.start()
    job.join(8)
    stop.set()
    person.join()
    check("moving the mouse still stops typing", not job.is_alive() and any("You used the mouse or keyboard" in l for l in log))
    show.agent.brain.lines = real
    check("and the next simple command works", ask("open the browser")[0] and is_open("chrome"))

    print("== the screen locks (the extension goes away and comes back)")
    show.listen()
    time.sleep(0.5)
    extension("disable")
    check("locked: the microphone goes off", wait(lambda: not show.listening, 3))
    show.hands.session.close()
    time.sleep(1)
    extension("enable")
    check("unlocked: it listens again", wait(lambda: show.listening, 5))
    time.sleep(0.5)
    robot.key("super+k")
    check("unlocked: Super+K works again", wait(lambda: not show.listening, 3))
    check("unlocked: simple commands work", ask("put the calculator on the left")[0])
    ok, _ = ask("press the key escape")
    check("unlocked: the keyboard works, with no new dialog", ok)

    print("== crashes")
    show.listen()
    time.sleep(0.5)
    show.ears.process.kill()
    time.sleep(1)
    check("the speech model comes back and listens", wait(lambda: show.listening and show.ears.ready.is_set(), 60))
    time.sleep(0.6)
    before = len(log)
    subprocess.run(["pw-play", "--target", "fakespeaker", str(ROOT / "tests/voice/en1.wav")], check=True)
    check("and hears", wait(lambda: any(l.startswith("> ") for l in log[before:]), 8))
    wait(lambda: not show.busy, 10)
    show.hush()
    ask("open the calculator")
    show.eyes.process.kill()
    time.sleep(0.3)
    check("the button reader comes back", isinstance(show.agent.situation(), str) and "none reported" not in show.agent.situation())
    show.mouse.process.kill()
    show.mouse.process.wait()
    check("simple commands work without the mouse model", ask("open the calculator")[0])
    check("the mouse model comes back", show.hands.wait_mouse(120))

    print("== a step that hangs")
    conductor.LONGEST = 4

    def hang(turns, cancelled):
        while not cancelled.wait(0.2):
            pass
        return
        yield
    show.agent.brain.lines = hang
    begin = time.monotonic()
    show.carry_out("think forever")
    check(f"it is ended after the limit ({time.monotonic() - begin:.0f} s)", time.monotonic() - begin < 8)
    show.agent.brain.lines = real
    check("and the next command works", ask("open the browser")[0])
finally:
    show.close()
done()
