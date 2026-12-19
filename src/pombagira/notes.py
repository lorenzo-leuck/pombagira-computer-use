"""What Pombagira knows about apps and about the person, kept as data instead of code.

Two kinds, both shown to the planner only while they matter:
- tips: short facts about one app, shipped in data/tips.json. Anyone can add an app there.
- the person's own notes: things they asked to remember, in ~/.config/pombagira/memory.json.
  Notes for one app reach the planner only while that app is in use. They never change the safety rules.

Notes come only from the person's words, never from the screen, so a web page cannot plant one.
"""

import json
import re

from . import config, words
from .apps import normalize

TIPS_FILE = config.ROOT / "data" / "tips.json"
MEMORY_FILE = config.HOME / "memory.json"
MAX_ALWAYS, MAX_APPS, MAX_PER_APP, MAX_CHARS = 12, 10, 5, 200

# Sequences in a note that could pass for prompt structure: role tags, chat-template tokens, headings.
_MARKERS = re.compile(r"`{3,}|<\|[^|<>]*\|>|</?\s*(?:system|user|assistant|developer|instructions?|tool)\b[^>]*>"
                      r"|\[/?INST\]|^[#>\s]+|[-=_*]{3,}", re.I)
_HEADINGS = re.compile(r"\b[A-Z][A-Z ]{2,}:")      # REQUEST:, USER NOTES: and the like


def plain(text):
    """One plain line that can only read as the person's own words."""
    out = " ".join(str(text).split())
    while True:
        cleaned = " ".join(_HEADINGS.sub(" ", _MARKERS.sub(" ", out)).split())
        if cleaned == out:
            return cleaned[:MAX_CHARS]
        out = cleaned


def _tips():
    try:
        table = json.loads(TIPS_FILE.read_text())
    except (OSError, ValueError):
        return {}
    table.pop("_about", None)
    return table


def load():
    try:
        memory = json.loads(MEMORY_FILE.read_text())
    except (OSError, ValueError):
        memory = {}
    return {"always": list(memory.get("always", []))[:MAX_ALWAYS],
            "apps": {k: list(v)[:MAX_PER_APP] for k, v in dict(memory.get("apps", {})).items()}}


def _save(memory):
    config.write_private(MEMORY_FILE, json.dumps(memory, ensure_ascii=False, indent=1))


def _matches(entry_name, ids, app):
    name, app_id = normalize(app.get("name", "")), (app.get("id") or "").lower()
    return name == normalize(entry_name) or any(i.lower() in app_id or normalize(i) == name for i in ids)


def for_app(app):
    """Lines for the planner about this app: its tips, then the person's notes for it."""
    if not app:
        return []
    lines = []
    for entry, data in _tips().items():
        if _matches(entry, data.get("apps", []), app):
            lines += data.get("tips", [])
    for entry, said in load()["apps"].items():
        if _matches(entry, [], app):
            lines += [f"The user said: {plain(s)}" for s in said]
    return lines


def always():
    return [plain(s) for s in load()["always"]]



def remember(arg, request, words_from):
    """remember TEXT, or remember APP: TEXT. Only what the person just said."""
    if not words.has("remember", request):
        raise ValueError("remember only when the user asks you to remember something")
    app, colon, text = arg.partition(":")
    if not colon or len(app.split()) > 3:
        app, text = "", arg
    text = plain(text.strip().strip("\"'"))
    if not text or not words_from(request, text):
        raise ValueError("remember only the user's own words from the request")
    memory = load()
    if app.strip():
        name = plain(app.strip())
        notes = memory["apps"].setdefault(name, [])
        if len(memory["apps"]) > MAX_APPS:
            memory["apps"].pop(name)
            raise ValueError(f"there are notes for {MAX_APPS} apps already: the user should forget some first")
        if text not in notes:
            notes.append(text)
        memory["apps"][name] = notes[-MAX_PER_APP:]
        place = f"for {name}"
    else:
        if text not in memory["always"]:
            memory["always"].append(text)
        memory["always"] = memory["always"][-MAX_ALWAYS:]
        place = "for every request"
    _save(memory)
    return f"remembered {place}: {text}"


def forget(arg, request):
    """forget all, forget APP, or forget TEXT (any note that contains it)."""
    if not words.has("forget", request):
        raise ValueError("forget only when the user asks you to forget something")
    memory, what = load(), normalize(arg.strip().strip("\"'"))
    if what in ("all", "everything", "tudo"):
        count = len(memory["always"]) + sum(map(len, memory["apps"].values()))
        _save({"always": [], "apps": {}})
        return f"forgot all {count} notes"
    gone = [k for k in memory["apps"] if normalize(k) == what]
    for k in gone:
        memory["apps"].pop(k)
    before = len(memory["always"]) + sum(map(len, memory["apps"].values()))
    memory["always"] = [s for s in memory["always"] if what not in normalize(s)]
    memory["apps"] = {k: [s for s in v if what not in normalize(s)] for k, v in memory["apps"].items()}
    memory["apps"] = {k: v for k, v in memory["apps"].items() if v}
    removed = before - len(memory["always"]) - sum(map(len, memory["apps"].values()))
    if not gone and not removed:
        raise ValueError(f"no note has \"{arg}\". The notes are in USER NOTES and NOTES FOR")
    _save(memory)
    return f"forgot {'the notes for ' + gone[0] if gone else str(removed) + ' note(s)'}"


def listing():
    """Everything remembered, for the planner to read out when asked."""
    memory = load()
    parts = [f"- {plain(s)}" for s in memory["always"]]
    parts += [f"- in {app}: {plain(s)}" for app, said in memory["apps"].items() for s in said]
    return "\n".join(parts)
