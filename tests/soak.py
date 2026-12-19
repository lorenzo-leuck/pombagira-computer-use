"""Many hours of use in a few minutes: thousands of requests, real speech without a break, and a look at
memory, threads and open files of every process. A leak shows up as growth from the middle to the end.

  DEMO_APPS=1 MINUTES=10 tests/headless.sh .venvs/app/bin/python tests/soak.py
"""
import os
import random
import subprocess
import sys
import threading
import time

from app_tools import check, done, wait
from stage import ROOT, files, start

MINUTES = float(os.environ.get("MINUTES", 10))
files()
subprocess.Popen(["pw-loopback", "--capture-props=media.class=Audio/Sink node.name=fakespeaker",
                  "--playback-props=media.class=Audio/Source node.name=fakemic"],
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
heard, results = [], []
robot, show = start(say=lambda t: (heard if t.startswith("> ") else results if t[:4] in ("  = ", "  x ") else []).append(t))


def measure():
    shell = next(int(p) for p in subprocess.run(["pgrep", "-x", "gnome-shell"], capture_output=True, text=True).stdout.split()
                 if os.environ["XDG_RUNTIME_DIR"].encode() in open(f"/proc/{p}/environ", "rb").read())
    found = {}
    for name, pid in (("assistant", os.getpid()), ("speech", show.ears.process.pid), ("mouse", show.mouse.process.pid),
                      ("buttons", show.eyes.process.pid if show.eyes.process else os.getpid()), ("GNOME", shell)):
        status = open(f"/proc/{pid}/status").read()
        number = lambda key: int(status.split(key + ":")[1].split()[0])
        found[name] = (number("VmRSS") // 1024, number("Threads"), len(os.listdir(f"/proc/{pid}/fd")))
    gpu = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True).stdout
    memory = dict(line.split(", ") for line in gpu.strip().splitlines() if ", " in line)
    found["GPU speech"] = (int(memory.get(str(show.ears.process.pid), 0) or 0), 0, 0)
    found["GPU mouse"] = (int(memory.get(str(show.mouse.process.pid), 0) or 0), 0, 0)
    return found


def model(turns, cancelled):
    """Stands in for the online model: opens, looks, types, moves the mouse."""
    show.agent.brain.usage.calls += 1
    if len(turns) == 1:
        yield from random.choice([["open text editor", "key ctrl+a", "type all good"], ["look"], ["open calculator", "look"],
                                  ["open text editor", "look"], ["open calculator", "key 1"]])
    else:
        yield "done ok"


show.agent.brain.lines = model
REQUESTS = ["open the browser", "text on the left, calculator on the right", "open the calculator", "do something clever",
            "write something", "put the browser on the right", "minimize the calculator", "what do you see?"]
try:
    show.settings["idle_seconds"] = 0
    show.listen()
    end, count, talking = time.monotonic() + MINUTES * 60, 0, threading.Event()

    def talk():
        while not talking.is_set():
            for voice in ("en1", "en2", "pt1", "pt2"):
                subprocess.run(["pw-play", "--target", "fakespeaker", str(ROOT / f"tests/voice/{voice}.wav")], check=False)
                talking.wait(2.5)
    threading.Thread(target=talk, daemon=True).start()
    sizes, next_look, bad = [], 0, []
    while time.monotonic() < end:
        ok, words = show.carry_out(random.choice(REQUESTS))
        count += 1
        if not ok:
            bad.append(words)
        if count % 40 == 0:     # pausing and resuming all day
            show.hush()
            time.sleep(0.2)
            show.listen()
        if time.monotonic() > next_look:
            next_look = time.monotonic() + MINUTES * 60 / 12
            sizes.append(measure())
            print(f"{count:5d} requests, {len(heard) - count:4d} spoken  " + "  ".join(
                f"{k} {v[0]}MB" + (f"/{v[1]}t/{v[2]}f" if v[1] else "") for k, v in sizes[-1].items()), flush=True)
    talking.set()
    sizes.append(measure())
    half, last = sizes[len(sizes) // 2], sizes[-1]
    print(f"{count} requests, {len(heard) - count} spoken ones, {len(bad)} failed: {sorted(set(bad))[:5]}")
    check("almost everything worked", len(bad) < count * 0.02)
    check("it kept hearing to the end", len(heard) - count > MINUTES * 4)
    for name in last:
        grown = last[name][0] - half[name][0]
        check(f"{name}: {grown:+d} MB, {last[name][1] - half[name][1]:+d} threads, {last[name][2] - half[name][2]:+d} files in the second half",
              grown < max(60, half[name][0] * 0.05) and last[name][1] - half[name][1] < 8 and last[name][2] - half[name][2] < 12)
    time.sleep(3)
    begin = len(heard)
    subprocess.run(["pw-play", "--target", "fakespeaker", str(ROOT / "tests/voice/en1.wav")], check=True)
    check("a spoken command still works at the end", wait(lambda: len(heard) > begin, 8))
finally:
    show.close()
sys.stdout.flush()
done()
