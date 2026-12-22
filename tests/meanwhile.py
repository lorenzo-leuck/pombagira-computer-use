"""Speaking again while a request runs, and requests that need no model the third time, with the real planner.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/meanwhile.py
"""
import os
import sys
import time

from stage import HOME, start

from pombagira import learned

robot, show = start(voice=False, mouse=False)
failed = 0


def check(name, good, why=""):
    global failed
    failed += not good
    print(f"[{'PASS' if good else 'FAIL'}] {name} {'' if good else why}", flush=True)


def searches():
    path = HOME / "searches.txt"
    return path.read_text().lower().splitlines() if path.exists() else []


def say(first, then="", after=1.0):
    """Says a sentence, and another one that many seconds later. Returns (seconds until all was done, model calls)."""
    begin, calls = time.monotonic(), show.agent.brain.usage.calls
    show.sentence(first)
    if then:
        time.sleep(after)
        show.sentence(then)
    time.sleep(0.3)
    while show.busy or not show.requests.empty():
        time.sleep(0.05)
    return time.monotonic() - begin, show.agent.brain.usage.calls - calls


try:
    say("open the browser")
    before = len(searches())
    say("search the web for red shoes and write a summary of the results in the text editor",
        "no, actually, just search for blue hats and write nothing", 0.5)
    new = searches()[before:]
    check("a correction wins", new and "blue hats" in new[-1], new)
    check("the old request is dropped", not any("TextEditor" in w["app"] for w in show.bridge.context()["windows"]))

    say("search the web for green tea", "and also open the calculator", 0.5)
    check("something more: the first request is still done", any("green tea" in s for s in searches()), searches())
    check("something more: and the second too", any("Calculator" in w["app"] for w in show.bridge.context()["windows"]))

    ask, runs = "search the web for the weekend weather", []
    for _ in range(3):
        before = len(searches())
        runs.append(say(ask))
        check(f"asked {len(runs)} times", any("weekend weather" in s for s in searches()[before:]), searches()[before:])
    say("open the text editor")
    runs.append(say(ask))
    check("from another app too", runs[3][1] == 0 and "chrome" in show.agent.focused(show.bridge.context())[0]["app"].lower())
    print("   seconds and model calls:", [(round(s, 1), c) for s, c in runs])
    check("the third time needs no model", runs[2][1] == 0, learned.load())
finally:
    show.close()
print(f"{failed} failed" if failed else "all passed")
sys.stdout.flush()
os._exit(failed > 0)
