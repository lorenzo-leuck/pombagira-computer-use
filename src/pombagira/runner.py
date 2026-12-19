"""Plans a command against the real desktop, then runs it."""

import time
from concurrent.futures import ThreadPoolExecutor

from .apps import resolve
from .bridge import BridgeError
from .commands import parse


def plan(text, context, aliases=None):
    """Parses the text and finds every app before anything happens on screen."""
    steps = []
    for step in parse(text):
        step.app = resolve(step.query, context, aliases)
        # "open text, put sublime on the left" names one app in two ways.
        same = next((s for s in steps if s.app["id"] == step.app["id"]
                     and s.open and step.open and not step.new_window), None)
        if same:
            same.slot = step.slot or same.slot
            same.other_monitor = same.other_monitor or step.other_monitor
            same.screen = step.screen or same.screen
        else:
            steps.append(step)
    return steps


def describe(step):
    name = step.app["name"]
    if step.act:
        return f"{step.act} {name}"
    words = [f"open {'a new ' if step.new_window else ''}{name}{' window' if step.new_window else ''}"]
    if step.slot:
        words.append({"full": "full screen", "center": "in the center"}.get(step.slot, f"on the {step.slot}"))
    if step.other_monitor:
        words.append("on the other monitor")
    if step.screen:
        words.append("on the rightmost screen" if step.screen == -1 else f"on screen {step.screen}")
    return " ".join(words)


def screen_index(context, number):
    """GNOME's index of screen `number`, counted from the left the way the person sees them. -1 is the rightmost."""
    monitors = context["monitors"]
    order = sorted(range(len(monitors)), key=lambda i: (monitors[i].get("x", 0), monitors[i].get("y", 0)))
    if number == -1:
        return order[-1]
    if not 1 <= number <= len(order):
        raise BridgeError(f"there is no screen {number}: there are {len(order)}" if len(order) > 1
                          else "there is only one screen")
    return order[number - 1]


def _monitor(step, context):
    current, count = context["current"], len(context["monitors"])
    if step.screen:
        return screen_index(context, step.screen)
    if not step.other_monitor:
        return current
    if count < 2:
        raise BridgeError("there is only one monitor")
    return (current + 1) % count


def _run_step(bridge, step, context):
    if step.act:
        window = next((w for w in context["windows"] if w["app"] == step.app["id"]), None)
        if not window:
            raise BridgeError(f"{step.app['name']} is not open")
        bridge.act(window["id"], step.act)
        return "done"
    opened = bridge.open(step.app["id"], step.new_window)
    note = f"{'was open' if opened['reused'] else 'opened'}, started in {opened['started_ms']:.0f} ms, ready in {opened['ready_ms']:.0f} ms"
    if step.slot or step.other_monitor or step.screen:
        placed = bridge.place(opened["window"], step.slot or "keep", _monitor(step, context))
        note += f", placed in {placed['ms']:.0f} ms"
        if placed.get("exact") is False:
            note += f" (it refused the exact size: {placed['rect']['w']}x{placed['rect']['h']})"
    return note


def by_app(steps):
    """Steps grouped by app, in the spoken order. Different apps can run at once; one app's steps cannot:
    in "the browser on screen 1 and a new browser window on screen 2" the new window must come second."""
    groups = {}
    for step in steps:
        groups.setdefault(step.app["id"] if step.app else step.query, []).append(step)
    return list(groups.values())


def run(bridge, steps, context):
    """Runs the apps at once, each app's steps in order. Returns [(step, ok, note)] in the spoken order, and seconds."""
    start = time.perf_counter()
    notes = {}

    def group(steps):
        for step in steps:
            try:
                notes[id(step)] = True, _run_step(bridge, step, context)
            except BridgeError as e:
                notes[id(step)] = False, str(e)

    groups = by_app(steps)
    with ThreadPoolExecutor(max_workers=max(1, len(groups))) as pool:
        list(pool.map(group, groups))
    return [(step, *notes[id(step)]) for step in steps], time.perf_counter() - start
