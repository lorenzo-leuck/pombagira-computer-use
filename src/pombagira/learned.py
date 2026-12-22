"""Requests that worked, so the next time they run at once and with no model.

The planner is asked again for the same sentence every time, and mostly writes the same commands. When it wrote the same
ones twice, and both times all went well, they are kept and run directly. Only plans that needed nothing from the
screen are learned: a summary, a click on a search result or an answer to a question is different every time.
When a step does not fit any more, the plan is forgotten and the planner takes over from there.
"""

import json
import re

from . import config, words
from .apps import normalize

FILE = config.HOME / "learned.json"
TWICE, MOST = 2, 100
# Harmless to repeat, and their result can be checked. Never files, notes, closing, drawing or the mouse model.
SAFE = {"open", "place", "minimize", "folder", "setting", "wait", "key", "type", "click", "scroll"}
FRESH_START = {"ctrl+l", "ctrl+t"}      # in a browser these work whatever page is open


def load():
    try:
        return dict(json.loads(FILE.read_text()))
    except (OSError, ValueError):
        return {}


def _save(table):
    config.write_private(FILE, json.dumps(table, ensure_ascii=False, indent=1))


def key(said, already=()):
    """What the person asked, with what had already run while they were still talking."""
    return " | ".join([normalize(said), *already])


def stands_alone(said):
    """False for "put it there" or "the other one": what they mean depends on what came before."""
    return not words.has("refers", said)


def own_words(said, text):
    """True when all the text to type was in the request, or it is the address of a site named there."""
    heard = normalize(said)
    if set(normalize(text).split()) <= set(heard.split()):
        return True
    site = re.fullmatch(r"(?:https?://)?(?:www\.)?([\w-]+)(?:\.[a-z]{2,})+/?", text.strip().lower())
    return bool(site) and normalize(site[1]).replace(" ", "") in heard.replace(" ", "")


def worth(said, steps):
    """True for a plan that means the same every time."""
    return (bool(steps) and stands_alone(said)
            and all(s["do"] in SAFE and (s["do"] != "type" or own_words(said, s["arg"])) for s in steps))


def _essence(steps):
    """What a plan does, without what the planner adds or leaves out by chance: waiting, and bringing an app to the
    front that has the focus already."""
    out = []
    for n, step in enumerate(steps):
        then = steps[n + 1].get("app") if n + 1 < len(steps) else None
        if step["do"] != "wait" and not (step["do"] == "open" and step.get("opened") and step["opened"] == then):
            out.append((step["do"], step["arg"].lower(), step.get("app")))
    return out


def keep(name, said, steps, closing, app):
    """Counts a plan that worked. True when it is ready to run by itself."""
    table = load()
    old = table.pop(name, None)
    if not worth(said, steps):
        if old:
            _save(table)
        return False
    same = old and _essence(old["steps"]) == _essence(steps)
    times = old["times"] + 1 if same else 1
    if same and sum(s["do"] == "open" for s in old["steps"]) > sum(s["do"] == "open" for s in steps):
        steps = old["steps"]        # the one that also opens the app works from any other
    table[name] = {"steps": steps, "closing": closing, "app": app, "times": times}     # the newest is last
    _save(dict(list(table.items())[-MOST:]))
    return times >= TWICE


def ready(name):
    plan = load().get(name)
    return plan if plan and plan.get("times", 0) >= TWICE else None


def drop(name):
    table = load()
    if table.pop(name, None):
        _save(table)


def clear():
    """The person's notes changed, and the plans were made with the old ones."""
    if load():
        _save({})
