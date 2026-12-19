"""The video's script, in Portuguese, checked by its real effects: search, open results, copy and paste,
split the screen, go back, draw a house in KolourPaint, save it on the desktop, minimize everything, open it.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/video.py [--voice] [--from N]

Needs the KolourPaint snap (sudo snap install kolourpaint). --voice plays recordings of the sentences through the
speech model, as if said into the microphone (tests/voice/video*.wav, made by tests/make_voice.py).
"""
import os
import subprocess
import sys
import time
import wave

from app_tools import check, done, wait
from stage import HOME, ROOT, SHOTS, files, start

FIRST = ("A mecânica quântica é a teoria física que obtém sucesso no estudo dos sistemas físicos cujas dimensões são "
         "próximas ou abaixo da escala atômica")
SECOND = "A física quântica nasceu em 1900, quando Max Planck propôs que a energia é emitida em pequenos pacotes"
DESKTOP = HOME / "Desktop"

apps = os.path.join(os.environ["XDG_DATA_HOME"], "applications")
os.makedirs(apps, exist_ok=True)
with open(os.path.join(apps, "kolourpaint_kolourpaint.desktop"), "w") as f:   # replaces the snap's own entry
    f.write(f"[Desktop Entry]\nType=Application\nName=KolourPaint\nGenericName=Paint Program\nCategories=Qt;KDE;Graphics;2DGraphics;\n"
            f"MimeType=image/png;image/jpeg;\nExec={ROOT}/tests/kolourpaint.sh %f\nStartupWMClass=org.kde.kolourpaint\n")
DESKTOP.mkdir(exist_ok=True)
os.system(f"xdg-user-dirs-update --set DESKTOP {DESKTOP}")
files()
robot, show = start(voice="--voice" in sys.argv)
show.agent.ask = lambda question: True


def windows(part):
    return [w for w in show.bridge.context()["windows"] if part in (w["app"] or "")]


def title(part):
    found = windows(part)
    return found[0]["title"] if found else ""


def clipboard():
    out = subprocess.run(["wl-paste", "--no-newline"], capture_output=True, text=True, timeout=3).stdout
    return " ".join(out.split())


def editor():
    found = windows("org.gnome.TextEditor")
    return " ".join((show.eyes.read(found[0]) or "").split()) if found else ""


def searched():
    path = HOME / "searches.txt"
    return path.read_text().lower() if path.exists() else ""


def split():
    browser, text = windows("chrome"), windows("TextEditor")
    if not browser or not text:
        return False
    b, t = browser[0]["rect"], text[0]["rect"]
    return b["x"] + b["w"] <= t["x"] + 2 and abs(b["w"] - t["w"]) < 40 and abs(b["y"] - t["y"]) < 40


def drawings():
    return sorted(p.name for p in DESKTOP.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp"))


STEPS = [
    ("abre o navegador e pesquisa sobre física quântica",
     lambda: wait(lambda: "quântica" in searched() or "quantica" in searched() or "quantum" in searched(), 10)),
    ("clica no primeiro link", lambda: wait(lambda: "Mecânica quântica – Wikipédia" in title("chrome"), 10)),
    ("copia o primeiro parágrafo", lambda: clipboard().startswith(FIRST)),
    ("abre o editor de texto", lambda: wait(lambda: windows("TextEditor"), 10)),
    ("cola", lambda: FIRST in editor()),
    ("divide a tela, na esquerda o navegador e na direita o editor de texto", lambda: wait(split, 5)),
    ("volta", lambda: wait(lambda: "Pesquisa" in title("chrome"), 10)),
    ("abre o segundo link", lambda: wait(lambda: "Física Quântica: o que é" in title("chrome"), 10)),
    ("copia o primeiro parágrafo", lambda: clipboard().startswith(SECOND)),
    ("cola no editor de texto", lambda: FIRST in editor() and SECOND in editor()),
    ("abre o color paint", lambda: wait(lambda: windows("kolourpaint"), 15)),
    ("desenha uma casa", lambda: "*" in title("kolourpaint") or "modified" in title("kolourpaint").lower()),
    ("salva esse desenho na área de trabalho", lambda: wait(drawings, 10)),
    ("minimiza tudo", lambda: wait(lambda: all(w["minimized"] for w in show.bridge.context()["windows"]), 5)),
    ("abre o arquivo", lambda: wait(lambda: any(d.rsplit(".", 1)[0] in w["title"] for d in drawings()
                                                for w in show.bridge.context()["windows"] if not w["minimized"]), 10)),
]


def speak(n):
    """Plays one recording through the speech model, as if into the microphone."""
    path = ROOT / f"tests/voice/video{n + 1}.wav"
    with wave.open(str(path)) as f:
        length = f.getnframes() / f.getframerate()
    results.clear()
    show.listen(str(path))
    begin = time.monotonic()
    while not results and time.monotonic() - begin < 120:
        time.sleep(0.05)
    show.hush()
    time.sleep(0.6)
    return time.monotonic() - begin - length


results = []
real = show.carry_out
show.carry_out = lambda *a: results.append(real(*a)) or results[-1]
start_at = int(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else 1
try:
    for n, (sentence, effect) in enumerate(STEPS):
        if n + 1 < start_at:
            continue
        begin = time.monotonic()
        if "--voice" in sys.argv:
            seconds = speak(n)
        else:
            show.carry_out(sentence)
            seconds = time.monotonic() - begin
        time.sleep(0.8)
        words = results[-1][1] if results else ""
        ok = check(f"{n + 1}. {sentence} ({seconds:.1f} s): {words}", bool(effect()))
        robot.photo(str(SHOTS / f"video{n + 1}.png"))
        if not ok:
            print(f"    clipboard {clipboard()[:80]!r} | editor {editor()[:80]!r} | browser {title('chrome')!r} | "
                  f"paint {title('kolourpaint')!r} | desktop {drawings()}", flush=True)
    u = show.agent.brain.usage
    print(f"{u.calls} model calls, {u.input} tokens in ({u.cached} cached), {u.output} out, ${u.dollars:.4f}", flush=True)
finally:
    show.close()
done()
