"""Requests that wait for something on the screen: not before it happens, not on what only looks like it, and soon after.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/watch.py [downloads] [trap] [shop] [pt] [tickets] [money] [order] [classes]
"""
import re
import sys
import threading
import time

from stage import HOME, SHOTS, start

SCENES = {     # name: page, request, what must be clicked in the end, the most seconds it may take after it happened
    "downloads": ("downloads", "when report.pdf finishes downloading, open the calculator", None, 6),
    "pt": ("downloads", "fica de olho e, assim que o report.pdf terminar de baixar, abre a calculadora", None, 6),
    "trap": ("trap", "when report.pdf finishes downloading, open the calculator", None, 6),
    "shop": ("shop", "as soon as a front row ticket is available, reserve it", "front-available", 6),
    "tickets": ("tickets", "if Bruna refuses the return of the broken lamp from ticket 118, give that ticket to Carlos Lima", "give-Carlos-Lima", 15),
    "money": ("money", "quando o dólar ficar abaixo de 5,20, compra dólar", r"buy-Dollar-5\.1\d", 6),
    "order": ("order", "if coffee goes above 5 dollars, buy 3 bags", "sent-BUY-3", 6),
    "classes": ("classes", "assim que abrir vaga na natação de sexta às 18h, inscreve a Júlia, nível iniciante, antes que o prazo acabe",
                r"signed-Friday-18:00-J\S+lia-Beginner", 40),
}
robot, show = start(voice=False)
show.agent.ask = lambda question: True
notes, good = HOME / "notes.txt", True


def calculator():
    return any("Calculator" in w["app"] for w in show.bridge.context()["windows"])


try:
    for name in sys.argv[1:] or SCENES:
        page, request, wanted, most = SCENES[name]
        notes.write_text("")
        show.carry_out("open the browser")
        time.sleep(2)
        robot.key("ctrl+l")
        for c in f"example.com/{page}":
            robot.key(c)
        robot.key("enter")
        time.sleep(1)
        usage = show.agent.brain.usage
        out, calls, dollars, acted = [], usage.calls, usage.dollars, None
        job = threading.Thread(target=lambda: out.append(show.carry_out(request)))
        job.start()
        since = time.time()
        while job.is_alive():
            if time.time() - since > 80:
                show.agent.stop()
            if not wanted and acted is None and calculator():
                acted = time.time()
            time.sleep(0.1)
        lines = [line.split(" ", 1) for line in notes.read_text().splitlines()]
        ready = next((float(t) for t, what in lines if what == "ready"), None)
        clicks = [(float(t), what) for t, what in lines if what != "ready"]
        if wanted:
            acted = clicks[0][0] if clicks else None
        right = len(clicks) == 1 and re.fullmatch(wanted, clicks[0][1]) if wanted else not clicks
        ok = bool(ready and acted and 0 <= acted - ready <= most and right)
        good = good and ok
        late = f"{acted - ready:+.1f} s" if ready and acted else "never" if ready else "before it was ready"
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: acted {late}, {usage.calls - calls} calls, ${usage.dollars - dollars:.4f}, "
              f"clicks {[w for _, w in clicks]} -> {out[0][1]!r}", flush=True)
        robot.photo(str(SHOTS / f"watch-{name}.png"))
        if calculator():
            show.bridge.act(next(w["id"] for w in show.bridge.context()["windows"] if "Calculator" in w["app"]), "close")
            time.sleep(1)
finally:
    print(f"total ${show.agent.brain.usage.dollars:.4f}")
    show.close()
sys.exit(0 if good else 1)
