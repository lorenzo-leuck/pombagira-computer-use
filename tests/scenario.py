"""20 commands in a row on a real (hidden) GNOME session. Run: tests/headless.sh .venvs/app/bin/python tests/scenario.py

After each command the result is checked by asking the desktop again, not by
trusting what the command reported.
"""
import statistics, sys, time
sys.path.insert(0, "src")
from pombagira.bridge import Bridge
from pombagira.runner import plan, run

CALC, FILES, CLOCKS = "org.gnome.Calculator", "org.gnome.Nautilus", "org.gnome.clocks"
OTHER = "other"
# Command, then what must be true: app -> position, "open", "focused", "min" or "gone".
SCRIPT = [
    ("open the calculator", {CALC: "open"}),
    ("open files on the left", {FILES: "left"}),
    ("calculator on the right", {CALC: "right"}),
    ("files on the right, calculator on the left", {FILES: "right", CALC: "left"}),
    ("maximize files", {FILES: "full"}),
    ("split the screen with files and the calculator", {FILES: "left", CALC: "right"}),
    ("minimize the calculator", {CALC: "min"}),
    ("switch to the calculator", {CALC: "focused"}),
    ("close the calculator", {CALC: "gone"}),
    ("abra a calculadora e o relogio", {CALC: "open", CLOCKS: "open"}),
    ("arquivos na esquerda, calculadora na direita", {FILES: "left", CALC: "right"}),
    ("coloca a calculadora à esquerda e os arquivos à direita", {CALC: "left", FILES: "right"}),
    ("move files to the other monitor", {FILES: OTHER}),
    ("put files on the left", {FILES: "left"}),
    ("files at the top, calculator at the bottom", {FILES: "top", CALC: "bottom"}),
    ("maximiza os arquivos", {FILES: "full"}),
    ("files on the left on the other monitor", {FILES: "left-other"}),
    ("feche a calculadora e o relogio", {CALC: "gone", CLOCKS: "gone"}),
    ("open the calculator and files, calculator on the left, files on the right", {CALC: "left", FILES: "right"}),
    ("close files, close the calculator", {FILES: "gone", CALC: "gone"}),
]
HALF = {"left": (0, 0), "right": (.5, 0), "top": (0, 0), "bottom": (0, .5)}


def holds(ctx, app, want):
    win = next((w for w in ctx["windows"] if w["app"] == app + ".desktop"), None)
    if want == "gone":
        return win is None
    if win is None:
        return False
    if want == "min":
        return win["minimized"]
    if want == "focused":
        return win["focused"]
    if want == "open":
        return not win["minimized"]
    here = ctx["current"]
    if want == OTHER:
        return win["monitor"] != here
    side, _, other = want.partition("-")
    if (win["monitor"] != here) != bool(other):
        return False
    m, r = ctx["monitors"][win["monitor"]], win["rect"]
    if side == "full":
        return r["w"] == m["w"] and r["h"] >= m["h"] - 80
    if side == "bottom":  # apps with a minimum height sit against the bottom edge
        return abs(r["y"] + r["h"] - m["y"] - m["h"]) < 5 and r["y"] > m["y"] + 200
    fx, fy = HALF[side]
    return abs(r["x"] - m["x"] - m["w"] * fx) < 90 and abs(r["y"] - m["y"] - m["h"] * fy) < 60


bridge, passed, starts = Bridge(), 0, []
for text, wants in SCRIPT:
    begin = time.perf_counter()
    ctx = bridge.context()
    steps = plan(text, ctx)
    understood = (time.perf_counter() - begin) * 1000
    results, seconds = run(bridge, steps, ctx)
    after = bridge.context()
    bad = [f"{a} should be {w}" for a, w in wants.items() if not holds(after, a, w)]
    bad += [note for _, ok, note in results if not ok]
    passed += not bad
    starts.append(understood)
    print(f"{'ok    ' if not bad else 'FAILED'} {text}  [{understood:.0f} ms to understand, {seconds * 1000:.0f} ms total]" + "".join(f"\n         {b}" for b in bad))
    if bad:
        for w in after["windows"]:
            print("         ", w["app"], w["rect"], "monitor", w["monitor"], "min" if w["minimized"] else "")
print(f"{passed}/{len(SCRIPT)} passed. Time to understand and start: median {statistics.median(starts):.0f} ms, worst {max(starts):.0f} ms")
bridge.close()
sys.exit(passed != len(SCRIPT))
