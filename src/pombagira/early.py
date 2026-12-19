"""Starts safe steps while the person is still talking.

A step is released only when the next part of the sentence has clearly begun and is
not a correction. Only opening, placing and focusing can start early: never closing,
typing or clicking.
"""

import re

from .apps import Ambiguous, NotFound
from .commands import JOIN_RE, SLOTS, VERBS, NotUnderstood, _clean
from .runner import plan

CORRECTIONS = [
    "actually", "no wait", "wait", "no", "not", "sorry", "i mean", "rather", "instead", "scratch that", "never mind",
    "nevermind", "make that", "or", "forget it", "cancel", "stop", "hold on", "oops", "but", "except", "unless", "if", "when",
    "na verdade", "nao", "espera", "pera", "perai", "quer dizer", "alias", "melhor", "desculpa", "ou", "ou melhor",
    "esquece", "cancela", "deixa", "para", "ops", "digo", "mas", "exceto", "menos", "se", "quando",
]
CORRECTION_RE = re.compile(r"\b(?:" + "|".join(
    ["actually", "no wait", "i mean", "scratch that", "never ?mind", "make that", "forget it", "hold on", "instead",
     "na verdade", "quer dizer", "pera(?:i)?", "espera", "ou melhor", "esquece", "cancela", "alias"]) + r")\b")
STARTERS = {w for table in (VERBS, SLOTS) for words in table.values() for w in words.split("|")}


def corrects(text):
    return bool(CORRECTION_RE.search(_clean(text)))


def _may_correct(tail):
    """True when the words heard so far could be the start of a correction."""
    return any(c.startswith(tail) or tail == c or tail.startswith(c + " ") for c in CORRECTIONS)


def settled(partial):
    """The part of an unfinished sentence that will not change its meaning any more, or ''."""
    text = _clean(partial)
    if CORRECTION_RE.search(text):
        return ""
    cut = ""
    for join in JOIN_RE.finditer(text):
        tail = text[join.end():]
        tail, *more = JOIN_RE.split(tail, maxsplit=1)
        words = tail.split()
        # The last word may still be growing, so wait for a few words or the next pause.
        ready = words and (more or len(words) >= 3 or (words[0] in STARTERS and len(words) >= 2))
        if not ready or _may_correct(tail):
            break
        cut = text[:join.start()]
    return cut


class Early:
    """Feeds on partial text and gives back the steps that can start now."""

    def __init__(self, aliases=None):
        self.aliases = aliases or {}
        self.released = []     # steps already started
        self.seen = ""

    @staticmethod
    def key(step):
        return step.app["id"], step.slot, step.other_monitor, step.screen, step.act, step.new_window

    def feed(self, partial, context, paused=False):
        """`paused` means the person has stopped for a moment, so the last words count too."""
        ready = settled(partial)
        if paused and not corrects(partial) and not JOIN_RE.search(_clean(partial)[-4:]):
            ready = _clean(partial)
        if not ready or ready == self.seen:
            return []
        self.seen = ready
        try:
            steps = plan(ready, context, self.aliases)
        except (NotUnderstood, NotFound, Ambiguous):
            return []
        return self.remaining(steps, release=True)

    def remaining(self, steps, release=False):
        """The steps not started yet. With release, marks the safe ones as started."""
        done = {self.key(s) for s in self.released}
        opened = {s.app["id"] for s in self.released if not s.act}
        left = []
        for step in steps:
            plain = not step.act and not step.slot and not step.other_monitor and not step.screen and not step.new_window
            if self.key(step) in done or (plain and step.app["id"] in opened):
                continue
            if release and (step.act in ("close", "minimize") or step.new_window):
                continue
            left.append(step)
        if release:
            self.released += left
        return left
