"""Routines, live: saved by voice, run with a changing part, saved from the last request, deleted.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/routines.py
"""
import json
import time

from stage import HOME, files, start

from pombagira import routines

routines.FILE = HOME / ".config/pombagira/routines.json"     # never the real one
routines.FILE.unlink(missing_ok=True)
files()
robot, show = start(voice=False)
show.agent.ask = lambda question: True


def kept():
    return json.loads(routines.FILE.read_text()) if routines.FILE.exists() else {}


def browser_titles():
    return " ".join(w["title"] for w in show.bridge.context()["windows"]).lower()


def calculator_open():
    return any("Calculator" in w["app"] for w in show.bridge.context()["windows"])


STEPS = [
    ("create a routine called research: open the browser and search the web for whatever I say",
     lambda w: any("{" in s for s in kept().get("research", []))),
    ("run research with braille displays", lambda w: "braille" in browser_titles()),
    ("abre a calculadora", lambda w: calculator_open()),
    ("salva isso como uma rotina chamada contas", lambda w: "contas" in kept()),
    ("fecha a calculadora", lambda w: not calculator_open()),
    ("roda a rotina contas", lambda w: calculator_open()),
    ("apaga a rotina research", lambda w: "research" not in kept() and "contas" in kept()),
]
failed = 0
try:
    for request, ok in STEPS:
        good, words = show.carry_out(request)
        time.sleep(1.5)
        verdict = ok(words)
        failed += not verdict
        print(f"[{'PASS' if verdict else 'FAIL'}] {request} -> {words[:160]!r}", flush=True)
    print("kept:", kept())
finally:
    print("all passed" if not failed else f"{failed} failed")
    show.close()
