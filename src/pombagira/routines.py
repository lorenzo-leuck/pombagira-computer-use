"""Routines: requests the person does often, saved under a name and run again by voice.

A routine keeps the person's own words, not clicks, so it still works when the screen looks
different next time. A part in braces changes each time: "search the web for {topic}" runs
as "run routine search with accessible keyboards". Saved only from the person's words.
"""

import json
import re

from . import config, notes, words
from .apps import normalize

FILE = config.HOME / "routines.json"
MAX_ROUTINES, MAX_STEPS, MAX_CHARS = 20, 10, 300
SLOT = re.compile(r"\{([^{}]{1,30})\}")
HELP = ("routine save NAME: STEP; STEP, routine save NAME: last (the request before this one), "
        "routine run NAME [with VALUE], routine delete NAME")


def load():
    try:
        return dict(json.loads(FILE.read_text()))
    except (OSError, ValueError):
        return {}


def _save(table):
    config.write_private(FILE, json.dumps(table, ensure_ascii=False, indent=1))


def names():
    return list(load())


def _find(name, table):
    wanted = normalize(name)
    return next((k for k in table if normalize(k) == wanted), None)


def _clean(step):
    # Braces survive plain(): they mark the part that changes.
    return notes.plain(step)[:MAX_CHARS]


def routine(arg, request, earlier, words_from):
    """Runs a routine command. earlier is the person's previous request, for "save that"."""
    verb, _, rest = arg.strip().partition(" ")
    verb, table = verb.lower(), load()
    if verb in ("save", "delete") and not words.has("routine", request):
        raise ValueError(f"{verb} a routine only when the user asks for it")
    if verb == "save":
        name, colon, body = rest.partition(":")
        if not colon or not name.strip() or not body.strip():
            raise ValueError(f"use {HELP}")
        if normalize(body) == "last":
            if not earlier:
                raise ValueError("there is no earlier request to save")
            steps = [earlier]
        else:
            steps = [s.strip() for s in body.split(";") if s.strip()]
            if not all(words_from(request, SLOT.sub(" ", s)) for s in steps):
                raise ValueError("save only the user's own words from the request")
        steps = [_clean(s) for s in steps][:MAX_STEPS]
        name = notes.plain(name.strip())[:40]
        old = _find(name, table)
        if not old and len(table) >= MAX_ROUTINES:
            raise ValueError(f"there are {MAX_ROUTINES} routines already: the user should delete one first")
        table.pop(old, None)
        table[name] = steps
        _save(table)
        slots = sorted({s for step in steps for s in SLOT.findall(step)})
        return (f"saved the routine \"{name}\" with {len(steps)} step(s)"
                + (f". It asks for: {', '.join(slots)}" if slots else ""))
    if verb == "delete":
        found = _find(rest, table)
        if not found:
            raise ValueError(f"no routine called \"{rest}\". Routines: {', '.join(table) or 'none'}")
        table.pop(found)
        _save(table)
        return f"deleted the routine \"{found}\""
    if verb == "run":
        parts = re.split(r"\s+with\s+", rest, maxsplit=1)
        name, value = parts[0], parts[1] if len(parts) > 1 else ""
        found = _find(name, table)
        if not found:
            raise ValueError(f"no routine called \"{name}\". Routines: {', '.join(table) or 'none'}")
        filled = _filled(found, value, table)
        return (f"ROUTINE \"{found}\", the user's own requests. Do them now, in order, as if the user said them:\n"
                + "\n".join(f"{n}. {s}" for n, s in enumerate(filled, 1)))
    raise ValueError(f"use {HELP}")


def keep(name, steps):
    """Saves steps that did not come from the model, like the windows of a layout. Replaces one with the same name."""
    table = load()
    name = notes.plain(name.strip())[:40]
    old = _find(name, table)
    if not old and len(table) >= MAX_ROUTINES:
        raise ValueError(f"there are {MAX_ROUTINES} routines already: delete one first")
    table.pop(old, None)
    table[name] = [_clean(s) for s in steps][:MAX_STEPS]
    _save(table)
    return name


def remove(name):
    """Deletes a routine the person picked in the app."""
    table = load()
    found = _find(name, table)
    if found:
        table.pop(found)
        _save(table)
    return found


def _filled(found, value, table):
    steps = table[found]
    slots = sorted({s for step in steps for s in SLOT.findall(step)})
    if slots and not value.strip():
        raise ValueError(f"the routine \"{found}\" needs {', '.join(slots)}: ask the user with done")
    return [SLOT.sub(value.strip(), s) for s in steps]


def _any(key):
    return words.alternatives(key)


def spoken(request, earlier):
    """The two fixed sentences, understood with no model.

    Returns ("saved", (name, step)), ("nothing", None) with no earlier request, ("run", steps text) or None.
    """
    text = normalize(request)
    filler = r"(?:(?:please|por favor|agora|now|pombagira)\s+)*"
    art = r"(?:(?:" + _any("articles") + r"|la|el)\s+)?"
    keep = re.fullmatch(filler + _any("keep") + r"\s+" + _any("this") + r"\s+(?:" + _any("called") + r"\s+)?"
                        + art + _any("routine") + r"\s+(?:" + _any("called") + r"\s+)?(?P<name>.{1,40})", text)
    if keep:
        if not earlier:
            return "nothing", None
        name = keep["name"].strip()
        routine(f"save {name}: last", request, earlier, lambda *_: True)
        return "saved", (name, _clean(earlier))
    asked = _asked(text, load())
    if asked:
        found, value = asked
        return "run", routine(f"run {found}" + (f" with {value}" if value else ""), request, earlier, None)
    return None


def _asked(text, table):
    """(routine name, value) when `text` asks to run a saved routine, or None."""
    filler = r"(?:(?:please|por favor|agora|now|pombagira)\s+)*"
    art = r"(?:(?:" + _any("articles") + r"|la|el)\s+)?"
    run = re.fullmatch(filler + _any("run") + r"\s+" + art + r"(?:" + _any("routine") + r"\s+)?"
                       + r"(?P<name>.+?)(?:\s+" + _any("with") + r"\s+(?P<value>.+))?", text)
    if run:
        bare = re.sub(r"\s+" + _any("routine") + r"$", "", run["name"])     # "the morning routine"
        plain = re.sub(r"^(?:layout|arranjo|disposicion)\s+", "", bare)      # "run the layout work"
        for name, value in ((run["name"], run["value"]), (bare, run["value"]), (plain, run["value"]),
                            (f"{run['name']} {run['value'] or ''}".strip(), None)):
            found = _find(name, table)
            if found:
                return found, value
    return None


def steps_of(request):
    """The filled-in steps when `request` runs a saved routine, or None. A layout of apps then needs no model."""
    table = load()
    asked = _asked(normalize(request), table)
    if not asked:
        return None
    try:
        return _filled(asked[0], asked[1] or "", table)
    except ValueError:
        return None       # the brain asks for the missing part
