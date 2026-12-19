"""Feeds recordings to the speech worker at real speed. Usage: try_ears.py [--language L] FILE..."""
import json, os, subprocess, sys, time, wave
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
args = sys.argv[1:]
language = "auto"
if args[0] == "--language":
    language, args = args[1], args[2:]
env = os.environ | {"HF_HOME": str(ROOT / "models"), "HF_HUB_OFFLINE": "1", "USE_HUB_KERNELS": "NO"}
t = time.time()
p = subprocess.Popen([ROOT / ".venvs/speech/bin/python", ROOT / "src/pombagira/ears_worker.py", "--language", language],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE if not os.environ.get("V") else None, text=True, env=env)
def events():
    for line in p.stdout:
        yield json.loads(line)
ev = events()
first = next(ev, None)
if not first:
    sys.exit(p.stderr.read()[-3000:])
print(f"ready in {time.time() - t:.1f} s")
for path in args:
    with wave.open(path) as f:
        length = f.getnframes() / f.getframerate()
    t = time.time(); began = None
    p.stdin.write(json.dumps({"do": "start", "source": os.path.abspath(path)}) + "\n"); p.stdin.flush()
    finals = []
    for e in ev:
        now = time.time() - t
        if e["event"] == "partial" and began is None:
            began = now
        if e["event"] == "final":
            finals.append((now, e["text"]))
        if e["event"] == "error": print("ERROR", e)
        if now > length + 2.2 and e["event"] != "stopped":
            p.stdin.write('{"do": "stop"}\n'); p.stdin.flush()
        if e["event"] == "stopped":
            break
    print(f"{Path(path).name} ({length:.1f} s), first words at {began or -1:.2f} s")
    for at, text in finals:
        print(f"   {at:5.2f} s  {text}")
p.terminate()
