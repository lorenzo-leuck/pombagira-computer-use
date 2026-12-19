"""Saves the windows as they are now, as a routine of plain sentences: "run work" puts them back.

The sentences are the same ones a person would say ("abre o VS Code na tela 1 na esquerda"), so the
routine can be read and checked in the app, and runs with no model. A window whose sentence would not
come back as the same app is left out instead of guessed.
"""

import re

from . import routines
from .apps import Ambiguous, NotFound, normalize
from .commands import NotUnderstood
from .runner import plan

SIDES = {
    True: {"left": "na esquerda", "right": "na direita", "top": "em cima", "bottom": "embaixo", "full": "em tela cheia"},
    False: {"left": "on the left", "right": "on the right", "top": "on the top", "bottom": "on the bottom", "full": "full screen"},
}
_kind = r"(?:o |esse |este |meu |a |essa |esta |minha )?(?:layout|arranjo|organizacao|disposicao)"
_now = r"(?: atual| das janelas| de janelas| de agora| que esta ai)?"
SAVE_RE = re.compile(
    rf"(?:salva|salve|salvar|guarda|guarde|guardar|grava|grave|gravar) {_kind}{_now}"
    rf" (?:como|com o nome(?: de)?|chamad[oa]|de nome) (?:o |a |rotina )?(?P<pt>.{{1,40}})"
    r"|(?:save|keep|store) (?:the |this |my )?(?:current )?(?:window )?(?:layout|arrangement)(?: of the windows)?"
    r" (?:as|called|named) (?:the )?(?P<en>.{1,40})")


def asked(text):
    """The name in "salva esse layout como trabalho" / "save this layout as work", or None."""
    found = SAVE_RE.fullmatch(normalize(text))
    return found and (found["pt"] or found["en"]).strip()


def side(rect, monitor):
    """left, right, top, bottom or full, from where the window is on its screen. None when it is free."""
    x, y = rect["x"] - monitor["x"], rect["y"] - monitor["y"]
    w, h, mw, mh = rect["w"], rect["h"], monitor["w"], monitor["h"]
    tall, wide = h >= 0.85 * mh, w >= 0.9 * mw
    if tall and wide:
        return "full"
    if tall and 0.35 * mw <= w <= 0.65 * mw:
        if x <= 0.1 * mw:
            return "left"
        if x + w >= 0.9 * mw:
            return "right"
    if wide and 0.35 * mh <= h <= 0.65 * mh:
        if y <= 0.15 * mh:
            return "top"
        if y + h >= 0.9 * mh:
            return "bottom"
    return None


def sentences(context, pt):
    """One sentence per window, screens from the left. Returns (sentences, names left out)."""
    monitors = context["monitors"]
    order = sorted(range(len(monitors)), key=lambda i: (monitors[i]["x"], monitors[i]["y"]))
    number = {index: n + 1 for n, index in enumerate(order)}
    names = {a["id"]: a["name"] for a in context["apps"]}
    windows = [w for w in context["windows"] if not w.get("minimized") and w.get("app") in names
               and w.get("monitor") in number]
    windows.sort(key=lambda w: (number[w["monitor"]], w["rect"]["x"], w["rect"]["y"]))
    seen, out, left_out = set(), [], []
    for window in windows:
        name, again = names[window["app"]], window["app"] in seen
        where = SIDES[pt].get(side(window["rect"], monitors[window["monitor"]]))
        screen = number[window["monitor"]]
        if pt:
            sentence = (f"abre uma nova janela do {name}" if again else f"abre o {name}") + f" na tela {screen}"
        else:
            sentence = (f"open a new {name} window" if again else f"open {name}") + f" on screen {screen}"
        sentence += f" {where}" if where else ""
        # It must come back as this very app, or the routine would open something else.
        try:
            steps = plan(sentence, context)
        except (NotUnderstood, NotFound, Ambiguous):
            steps = []
        if len(steps) != 1 or steps[0].app["id"] != window["app"] or steps[0].screen != screen:
            left_out.append(name)
            continue
        seen.add(window["app"])
        out.append(sentence)
    return out, left_out


def save(name, context, pt):
    """Saves the layout and returns the closing words."""
    steps, left_out = sentences(context, pt)
    if not steps:
        return "Não há janelas abertas para salvar." if pt else "There are no open windows to save."
    kept = routines.keep(name, steps)
    count = min(len(steps), routines.MAX_STEPS)
    call = kept if kept.startswith(("layout", "arranjo")) else f"layout {kept}"
    if pt:
        words = f'Layout "{kept}" salvo, com {count} janela{"s" * (count != 1)}. Para voltar a ele, diga: roda o {call}.'
        if left_out:
            words += f" Deixei de fora: {', '.join(left_out)}."
        if len(steps) > count:
            words += f" Só cabem {routines.MAX_STEPS} janelas numa rotina."
    else:
        words = f'Saved the layout "{kept}" with {count} window{"s" * (count != 1)}. To bring it back, say: run the {call}.'
        if left_out:
            words += f" Left out: {', '.join(left_out)}."
        if len(steps) > count:
            words += f" A routine holds at most {routines.MAX_STEPS} windows."
    return words
