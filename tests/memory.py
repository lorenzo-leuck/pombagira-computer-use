"""The person's notes, live: taught by voice, used later, read back and forgotten.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/memory.py
"""
import json
import time

from stage import HOME, files, start

from pombagira import notes

notes.MEMORY_FILE = HOME / ".config/pombagira/memory.json"     # never the real one
notes.MEMORY_FILE.unlink(missing_ok=True)
files()
robot, show = start(voice=False)
show.agent.ask = lambda question: True


def editor_text():
    w = next((w for w in show.bridge.context()["windows"] if w["app"] == "org.gnome.TextEditor.desktop"), None)
    return " ".join((show.eyes.read(w) or "").split()) if w else ""


def kept():
    return json.loads(notes.MEMORY_FILE.read_text()) if notes.MEMORY_FILE.exists() else {}


STEPS = [
    ("remember that I always sign my messages with Abraço, Ana",
     lambda w: any("Abraço, Ana" in s for s in kept().get("always", []))),
    ("in the text editor write a short message to Bia saying the meeting moved to Friday",
     lambda w: "Friday" in editor_text() and "Ana" in editor_text()),
    ("o que você lembra sobre mim?", lambda w: "Ana" in w),
    ("esquece tudo que eu pedi pra lembrar", lambda w: not kept().get("always") and not kept().get("apps")),
]
failed = 0
try:
    for request, ok in STEPS:
        good, words = show.carry_out(request)
        time.sleep(1)
        verdict = ok(words)
        failed += not verdict
        print(f"[{'PASS' if verdict else 'FAIL'}] {request} -> {words[:160]!r}", flush=True)
    print("editor:", editor_text()[:200])
finally:
    print("all passed" if not failed else f"{failed} failed")
    show.close()
