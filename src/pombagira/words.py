"""Words in every language Pombagira knows, read from data/languages/*.json.

All languages count together, so a person can mix them and a new language is only a new file.
Compare with normalize()d text: lower case, no accents, no punctuation.
"""

import json
import re
from functools import cache

from . import config
from .apps import normalize

FOLDER = config.ROOT / "data" / "languages"


@cache
def table():
    merged = {}
    for path in sorted(FOLDER.glob("*.json")):
        for key, words in json.loads(path.read_text()).items():
            merged.setdefault(key, []).extend(words)
    return merged


def _entry(text):
    """One word or phrase as a regex. A * at a word's end is any ending."""
    parts = []
    for token in text.split():
        star = token.endswith("*")
        token = normalize(token.rstrip("*"))
        if token:
            parts.append(r"\s+".join(map(re.escape, token.split())) + (r"\w*" if star else ""))
    return r"\s+".join(parts)


def alternatives(*keys):
    entries = {_entry(w) for key in keys for w in table().get(key, [])} - {""}
    return "(?:" + "|".join(sorted(entries, key=len, reverse=True)) + ")"


@cache
def pattern(*keys):
    return re.compile(r"\b" + alternatives(*keys) + r"\b")


def starts_with(key, text):
    return bool(re.match(alternatives(key) + r"\b", normalize(text or "")))


def has(key, text):
    return bool(pattern(key).search(normalize(text or "")))


@cache
def _languages():
    out = []
    for path in sorted(FOLDER.glob("*.json")):
        data = json.loads(path.read_text())
        out.append((data["name"], {normalize(w) for w in data.get("common", [])}))
    return out


def language(text, before=None):
    """The language with the most of its common words in the text, or None. A tie goes to `before`, the
    language of the person's previous request ("cola no editor" is Portuguese and Spanish alike), and
    English loses ties: its short words (a, no, on) are also words in other languages."""
    said = normalize(text or "").split()
    scores = sorted(((sum(w in common for w in said), name == before, name != "English", name)
                     for name, common in _languages()), reverse=True)
    return scores[0][3] if scores and scores[0][0] else None


def common():
    """Everyday words of every language: never names of files or apps."""
    return set().union(*(c for _, c in _languages()))


def words(key):
    return {normalize(w) for w in table().get(key, [])}
