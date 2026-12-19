"""Everything the person touches, in the hidden session: a real (virtual) microphone, the talk
shortcut, saying yes with Super+Enter, stopping with Esc, and taking the mouse back.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/controls.py
"""
import os
import subprocess
import sys
import threading
import time

from stage import ROOT, SHOTS, files, start

files()
# A pretend microphone, fed by a pretend speaker. Only the hidden session's own sound server knows them.
subprocess.Popen(["pw-loopback", "--capture-props=media.class=Audio/Sink node.name=fakespeaker",
                  "--playback-props=media.class=Audio/Source node.name=fakemic"],
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
log = []
robot, show = start(say=lambda t: (log.append(t), print(t)))
fails = 0


def say(name):
    subprocess.run(["pw-play", "--target", "fakespeaker", str(ROOT / f"tests/voice/{name}.wav")], check=True)


def wait(what, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.03)
    return False


def check(name, ok):
    global fails
    fails += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name}", flush=True)


def is_open(part):
    return any(part in w["app"] for w in show.bridge.context()["windows"])


try:
    show.bridge.open("org.gnome.Calculator.desktop", False)
    check("idle: Esc is left to the apps", show.grabbed == ["<Super>k"])

    robot.key("super+k")
    check("Super+K starts listening", wait(lambda: show.listening, 2))
    time.sleep(0.6)
    threading.Thread(target=say, args=("en1",), daemon=True).start()
    check("the microphone is heard and both apps open", wait(lambda: is_open("TextEditor") and is_open("chrome")))
    robot.photo(str(SHOTS / "listening.png"))
    wait(lambda: not show.busy and any(l.startswith("  =") for l in log), 10)

    say("close-en")
    check("closing asks first", wait(lambda: show.asking is not None, 5) and is_open("Calculator"))
    robot.photo(str(SHOTS / "ask.png"))
    robot.key("esc")
    time.sleep(1.5)
    check("Esc refuses, and the window stays", is_open("Calculator") and not show.asking)
    check("Esc also stops listening", not show.listening)

    robot.key("super+k")
    wait(lambda: show.listening, 2)
    time.sleep(0.6)
    say("close-pt")
    wait(lambda: show.asking is not None, 5)
    robot.key("super+enter")
    check("Super+Enter allows, and the window closes", wait(lambda: not is_open("Calculator"), 5))
    wait(lambda: not show.busy, 5)

    for n, (voice, closes) in enumerate([(f"{w}-{v}", w in ("yes", "sim")) for v in ("alloy", "ash", "nova", "onyx")
                                         for w in ("yes", "no", "sim", "nao")]):
        show.bridge.open("org.gnome.Calculator.desktop")
        wait(lambda: is_open("Calculator"), 5)
        if not show.listening:
            show.listen()
        time.sleep(0.5)
        threading.Thread(target=show.carry_out, args=("close the calculator" if n % 4 < 2 else "fecha a calculadora",), daemon=True).start()
        asked = wait(lambda: show.asking is not None, 6)
        time.sleep(1)
        if n == 2:
            robot.photo(str(SHOTS / "ask-voice.png"))
        say("answers/" + voice)
        begin = time.monotonic()
        answered = wait(lambda: show.asking is None, 5)
        seconds = time.monotonic() - begin
        time.sleep(0.7)
        check(f"{voice} {'allows' if closes else 'refuses'} ({seconds:.1f} s after the word)",
              asked and answered and is_open("Calculator") != closes and show.listening)
        show.reply(False)
        wait(lambda: not show.busy, 5)
    show.hush()
    time.sleep(0.5)

    def slow(turns, cancelled):
        for _ in range(60):
            yield "wait 1"
    real, show.agent.brain.lines = show.agent.brain.lines, slow
    threading.Thread(target=show.carry_out, args=("do something long",), daemon=True).start()
    wait(lambda: show.busy, 2)
    time.sleep(0.5)
    begin = time.monotonic()
    robot.key("esc")
    stopped = wait(lambda: not show.busy, 5)
    check(f"Esc stops a running task ({(time.monotonic() - begin) * 1000:.0f} ms)", stopped and time.monotonic() - begin < 0.6)
    time.sleep(0.5)

    def typing(turns, cancelled):
        yield "open text editor"
        for _ in range(60):
            yield "type hello "
    show.agent.brain.lines = typing
    threading.Thread(target=show.carry_out, args=("type a lot",), daemon=True).start()
    wait(lambda: show.busy, 2)
    time.sleep(2)
    begin = time.monotonic()
    nudge = lambda: [(robot.move_mouse(5, 0), time.sleep(0.03)) for _ in range(5)]
    nudge()
    check(f"a small mouse move stops it even with no pause ({(time.monotonic() - begin) * 1000:.0f} ms)",
          wait(lambda: not show.busy, 3) and time.monotonic() - begin < 1.2)
    time.sleep(1)

    def thinking(turns, cancelled):
        yield "open text editor"
        for _ in range(60):
            time.sleep(0.6)          # a real model thinks between steps
            yield "type hello "
    show.agent.brain.lines = thinking

    def stopped_by(name, act):
        threading.Thread(target=show.carry_out, args=("type a lot",), daemon=True).start()
        wait(lambda: show.busy, 2)
        time.sleep(2.5)
        begin = time.monotonic()
        act()
        stopped = wait(lambda: not show.busy, 3)
        check(f"{name} stops it ({(time.monotonic() - begin) * 1000:.0f} ms)", stopped and time.monotonic() - begin < 1.2)
        time.sleep(1.5)
    stopped_by("one key press", lambda: robot.key("shift"))
    def nudge():
        for _ in range(5):
            robot.move_mouse(5, 0)
            time.sleep(0.03)
    stopped_by("a small mouse move", nudge)
    stopped_by("the mouse on the other monitor", lambda: robot.point_at(3500, 500))
    show.agent.brain.lines = real
    time.sleep(0.5)

    robot.key("super+k")
    wait(lambda: show.listening, 2)
    robot.key("super+k")
    check("Super+K again stops listening", wait(lambda: not show.listening, 2))
    time.sleep(0.5)
    check("idle again: Esc is given back", show.grabbed == ["<Super>k"])
finally:
    show.close()
print("all passed" if not fails else f"{fails} failed")
sys.stdout.flush()
os._exit(bool(fails))
