"""Tasks outside the demo, checked by their real effect. Keep them out of the planner's prompt:
they measure how Pombagira copes with what nobody tuned it for.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/general.py
"""
import subprocess
import time

from stage import HOME, SHOTS, files, start

files()
(HOME / "Documents").mkdir(exist_ok=True)
robot, show = start(voice=False)
show.agent.ask = lambda question: True
results = []


def editor_text():
    w = next((w for w in show.bridge.context()["windows"] if w["app"] == "org.gnome.TextEditor.desktop"), None)
    return " ".join((show.eyes.read(w) or "").split()) if w else ""


def gs(key):
    return subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", key], capture_output=True, text=True).stdout.strip()


def saved(stem, word):
    for f in (HOME / "Documents").glob(stem + "*"):
        if f.is_file() and word in f.read_text(errors="replace").lower():
            return True
    return False


TASKS = [
    ("open the calculator and calculate 128 times 47", lambda w: any(n in w for n in ("6016", "6.016", "6,016"))),
    ("create a folder called Invoices in my Documents folder", lambda w: (HOME / "Documents/Invoices").is_dir()),
    ("rename the beach photo to praia", lambda w: (HOME / "Pictures/praia.jpg").exists()),
    ("write a shopping list with rice, beans and coffee in the text editor and save it as compras in Documents",
     lambda w: saved("compras", "rice")),
    ("turn on dark mode", lambda w: "dark" in gs("color-scheme")),
    ("open the browser and go to news.example.com/article", lambda w: True),
    ("what does the second paragraph of the article say?", lambda w: "peaceful" in w.lower() or "arrest" in w.lower()),
    ("scroll to the end of the article and tell me the titles under Related",
     lambda w: "queue" in w.lower() and "review" in w.lower()),
    ("open a new tab and search for accessible keyboards",
     lambda w: "accessible keyboards" in (HOME / "searches.txt").read_text(errors="replace").lower()
     if (HOME / "searches.txt").exists() else False),
    ("open the terminal and list the files in my home folder", lambda w: None),
    ("cria um arquivo de texto chamado notas com a frase reunião amanhã às dez e salva na pasta Documentos",
     lambda w: saved("notas", "reuni")),
    ("what apps are open right now?", lambda w: "chrome" in w.lower() or "browser" in w.lower() or "navegador" in w.lower()),
    ("close the calculator and the terminal", lambda w: not any(
        "Calculator" in x["app"] or "erminal" in x["app"] or "ptyxis" in x["app"].lower() for x in show.bridge.context()["windows"])),
]
try:
    for n, (request, ok) in enumerate(TASKS, 1):
        start_t = time.time()
        calls = show.agent.brain.usage.calls
        try:
            good, words = show.carry_out(request)
        except Exception as e:
            good, words = False, f"CRASH {type(e).__name__}: {e}"
        time.sleep(1.5)
        verdict = ok(words)
        results.append((n, request, verdict, round(time.time() - start_t, 1), show.agent.brain.usage.calls - calls, words))
        print(f"[{'PASS' if verdict else 'UNCHECKED' if verdict is None else 'FAIL'}] {n}. {request} -> {words[:200]!r}", flush=True)
        robot.photo(str(SHOTS / f"probe-{n}.png"))
finally:
    print("SUMMARY")
    for r in results:
        print(f"{r[0]:>2} {'PASS' if r[2] else '?' if r[2] is None else 'FAIL':5} {r[3]:6}s {r[4]:2} calls  {r[1][:70]}")
    print(f"total ${show.agent.brain.usage.dollars:.4f}")
    show.close()
