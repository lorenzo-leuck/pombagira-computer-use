"""The five-sentence demo in the hidden session, checked by its real effects.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/demo.py [--voice] [--pt] [--model M] [--effort E]
"""
import argparse
import os
import sys
import time
import wave

from stage import HOME, ROOT, SHOTS, files, start

SAY = {
    "en": ["Open text and the browser.", "Put the text on the left, and the browser on the right.",
           "Search for tomorrow's weather, actually, the weekend's.", "Write a short summary in the text file.",
           "Drag the beach photo into the Trip folder."],
    "pt": ["Abre o editor de texto e o navegador.", "Coloca o texto na esquerda e o navegador na direita.",
           "Pesquisa a previsão do tempo de amanhã. Na verdade, do fim de semana.",
           "Escreve um resumo curto no arquivo de texto.", "Arrasta a foto beach para a pasta Trip."],
}
parser = argparse.ArgumentParser()
parser.add_argument("--voice", action="store_true")
parser.add_argument("--pt", action="store_true")
parser.add_argument("--model")
parser.add_argument("--effort")
parser.add_argument("--api", choices=["responses", "chat"])
args = parser.parse_args()
lang = "pt" if args.pt else "en"

pictures = files()
os.system(f"xdg-user-dirs-update --set PICTURES {pictures}")
robot, show = start(voice=args.voice)
if args.model:
    show.agent.brain.settings["model"] = args.model
if args.api:
    show.agent.brain.settings["api"] = args.api
if args.effort:
    show.agent.brain.settings["effort"] = args.effort


def windows():
    return {w["app"].split(".")[-2] if "." in w["app"] else w["app"]: w for w in show.bridge.context()["windows"]}


def find(part):
    return next((w for w in show.bridge.context()["windows"] if part in w["app"]), None)


def text():
    editors = [w for w in show.bridge.context()["windows"] if "TextEditor" in w["app"]]
    return (show.eyes.read(editors[0]) if len(editors) == 1 else f"{len(editors)} editor windows") or ""


def check(n, before):
    """Returns '' when sentence n had the right effect, or what is wrong."""
    if n == 0:
        return "" if find("TextEditor") and find("chrome") else "a window is missing"
    if n == 1:
        a, b = find("TextEditor")["rect"], find("chrome")["rect"]
        return "" if a["x"] + a["w"] <= b["x"] + 2 and a["w"] > 900 and b["w"] > 900 else f"wrong places {a} {b}"
    if n == 2:
        path = HOME / "searches.txt"
        lines = path.read_text().splitlines() if path.exists() else []
        if len(lines) <= before:
            return "nothing was searched"
        q = lines[-1].lower()
        right = ("weekend" in q) or ("fim de semana" in q)
        return "" if right and "tomorrow" not in q and "amanh" not in q else f"searched {q!r}"
    if n == 3:
        t = text()
        missing = [x for x in ("31", "30") if x not in t]
        if missing:
            return f"facts missing {missing} in {t[:200]!r}"
        wanted = ("sábado", "domingo", "chuva") if lang == "pt" else ("saturday", "sunday", "rain", "shower")
        return "" if any(x in t.lower() for x in wanted) else f"wrong language: {t[:200]!r}"
    return "" if (pictures / "Trip/beach.jpg").exists() else "the photo did not move"


def speak(n):
    """Plays one recording through the speech model, as if into the microphone."""
    path = ROOT / f"tests/voice/{lang}{n + 1}.wav"
    with wave.open(str(path)) as f:
        length = f.getnframes() / f.getframerate()
    results.clear()
    show.listen(str(path))
    begin = time.monotonic()
    while not results and time.monotonic() - begin < 90:
        time.sleep(0.02)
    total = time.monotonic() - begin
    show.hush()
    time.sleep(0.6)
    return results[0] if results else (False, "nothing heard"), total - length


results = []
real = show.carry_out
show.carry_out = lambda *a: results.append(real(*a)) or results[-1]

passed, total = 0, 0
try:
    for n, sentence in enumerate(SAY[lang]):
        path = HOME / "searches.txt"
        before = len(path.read_text().splitlines()) if path.exists() else 0
        begin = time.monotonic()
        if args.voice:
            _, seconds = speak(n)
        else:
            show.carry_out(sentence)
            seconds = time.monotonic() - begin
        time.sleep(1.2)
        wrong = check(n, before)
        total += 1
        passed += not wrong
        robot.photo(str(SHOTS / f"demo{n + 1}.png"))
        after = "after the voice ended" if args.voice else ""
        print(f"[{'PASS' if not wrong else 'FAIL'}] {n + 1}. {seconds:.1f} s {after} {wrong}")
    u = show.agent.brain.usage
    print(f"{passed}/{total} passed, {u.calls} model calls, {u.input} tokens in ({u.cached} cached), {u.output} out, ${u.dollars:.4f}")
finally:
    show.close()
sys.stdout.flush()
os._exit(passed != total)
