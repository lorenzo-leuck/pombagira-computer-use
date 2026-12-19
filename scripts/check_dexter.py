"""Loads Dexter and lets it click buttons in a simulated window.

Touches neither your screen nor your mouse. The loop runs on a 30 Hz clock: the
model looks every LOOK frames, and its moves take effect only after the delay
its real compute time would cause.
"""
import io, math, statistics, time
import torch
from PIL import Image, ImageDraw, ImageFont
from dexter_server.config import CAPTURE_SIZES
from dexter_server.runner import Fire, ModelRunner, download_model_dir

W, H, HZ, LIMIT = 1366, 768, 30, 150
NAMES = ["Open", "Save", "Print", "Search", "Delete", "Settings"]
BOXES = {n: (120 + 400 * (i % 3), 180 + 260 * (i // 3), 360 + 400 * (i % 3), 250 + 260 * (i // 3)) for i, n in enumerate(NAMES)}

font = ImageFont.load_default(24)
base = Image.new("RGB", (W, H), "#f2f2f2")
d = ImageDraw.Draw(base)
d.rectangle((0, 0, W, 44), fill="#303030")
d.text((20, 8), "Test window", fill="white", font=font)
for name, b in BOXES.items():
    d.rounded_rectangle(b, 10, fill="#2563eb")
    d.text(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), name, fill="white", font=font, anchor="mm")

def frame(x, y):
    img = base.copy()
    px, py = x * W, y * H
    arrow = [(0, 0), (0, 17), (4, 13), (7, 19), (10, 18), (7, 12), (12, 12)]
    ImageDraw.Draw(img).polygon([(px + a, py + b) for a, b in arrow], fill="black", outline="white")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()

t = time.perf_counter()
runner = ModelRunner.load(download_model_dir(), "cuda:0", CAPTURE_SIZES)
print(f"loaded in {time.perf_counter() - t:.1f} s")
cfg = runner.model_config
n = cfg.n_history_cursor_states
back = round(cfg.input_frame_stride_ms / 1000 * HZ)

def fire(states, now, start, task):
    window = states[-n:]
    look = lambda s: frame(s[0], s[1])
    f = Fire([look(states[-1 - back]), look(states[-1])], window, [(now - n + 1 + i) / HZ for i in range(n)], start / HZ, task)
    begin = time.perf_counter()
    result = runner.run(f)
    return result, (time.perf_counter() - begin) * 1000

rest = [0.5, 0.92, 0.0, 0.0, 0.0]
warm = [fire([rest] * n, n, n, 'Click the "Open" button')[1] for _ in range(12)][4:]
step_ms = statistics.median(warm)
LOOK = math.ceil(step_ms / 1000 * HZ)
print(f"time per look: {step_ms:.0f} ms, so it looks every {LOOK} frames ({LOOK * 1000 / HZ:.0f} ms)")

hits, clicks = 0, []
for name, (x0, y0, x1, y1) in BOXES.items():
    states, plan, clicked = [rest] * n, {}, None
    for k in range(LIMIT):
        now = n + k
        if k % LOOK == 0:
            rows = fire(states, now, n, f'Click the "{name}" button')[0].actions
            # Moves start playing when the answer arrives. The click is always the first one.
            for i, row in enumerate(rows[:LOOK]):
                plan[now + LOOK + i] = [float(v) for v in row]
        row = plan.get(now, [*states[-1][:2], 0.0, 0.0, 0.0])
        down = float(row[2] >= 0.5)
        states.append([min(max(row[0], 0), 1), min(max(row[1], 0), 1), down, 0.0, 0.0])
        if down:
            clicked = (k + 1) * 1000 / HZ
            break
    x, y = states[-1][0] * W, states[-1][1] * H
    ok = clicked is not None and x0 <= x <= x1 and y0 <= y <= y1
    hits += ok
    if ok:
        clicks.append(clicked)
    print(f"  {name:9} " + (f"clicked at ({x:.0f}, {y:.0f}) after {clicked:.0f} ms  {'inside' if ok else 'MISSED'}" if clicked else f"no click in {LIMIT / HZ:.0f} s, cursor at ({x:.0f}, {y:.0f})"))
print(f"correct clicks: {hits}/{len(BOXES)}" + (f", median {statistics.median(clicks):.0f} ms from instruction to click" if clicks else ""))
print(f"GPU memory: {torch.cuda.max_memory_allocated() / 1e9:.1f} GB")
