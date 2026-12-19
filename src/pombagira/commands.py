"""Turns simple English or Portuguese commands into steps, with no AI.

If any part is not understood, the whole command is refused. Running half of a
sentence is worse than asking.
"""

import re
from dataclasses import dataclass, field

from .apps import normalize

VERBS = {
    "open": "open|launch|start|run|abra|abre|abrir|abri|inicia|inicie|iniciar",
    "close": "close|quit|exit|fecha|facia|fexa|feixa|feche|fechar|encerra|encerre",
    "minimize": "minimize|hide|minimiza|minimize|minimizar|esconde|esconda",
    "focus": "switch to|go to|focus on|focus|show me|show|vai para|va para|vai pro|foca em|foca|mostra|mostre",
    "place": "put|move|place|snap|bota|bote|coloca|coloque|poe|ponha|move|mova|mover|joga|jogue",
    "full": "maximize|maximiza|maximizar|maximise",
}
SLOTS = {
    "left": "left|esquerda|esquerdo",
    "right": "right|direita|direito",
    "top": "top|em cima|cima|topo",
    "bottom": "bottom|embaixo|em baixo|baixo",
    "center": "center|centre|middle|centro|meio",
    "full": "full screen|fullscreen|tela cheia|tela inteira",
}
ARTICLES = r"(?:(?:the|my|a|an|o|os|as|um|uma|meu|minha)\s+)*"
PRONOUNS = {"it", "that", "this", "ele", "ela", "isso", "este", "esse", "esta", "essa"}
POLITE = r"\b(?:please|por favor|can you|could you|voce pode|pode|now|agora|just)\b"

_alt = lambda table: "|".join(sorted({w for ws in table.values() for w in ws.split("|")}, key=len, reverse=True))
_word = lambda table: {w: k for k, ws in table.items() for w in ws.split("|")}
VERB_OF, SLOT_OF = _word(VERBS), _word(SLOTS)
VERB_RE = re.compile(rf"^({_alt(VERBS)})\b\s*(.*)$")
MONITOR_RE = re.compile(
    r"\s*\b(?:(?:on|to|in)\s+(?:the\s+)?)?(?:other\s+(?:monitor|screen|display))$"
    r"|\s*\b(?:(?:no|na|pro|pra|para o|para a)\s+)?(?:(?:outro|outra)\s+(?:monitor|tela))$")
# Screens are counted from the left, the way the person sees them. -1 is the rightmost one.
NUMBERS = {
    1: "1|one|first|um|uma|primeiro|primeira|left|esquerda|esquerdo",
    2: "2|two|second|dois|duas|segundo|segunda",
    3: "3|three|third|tres|terceiro|terceira",
    4: "4|four|fourth|quatro|quarto|quarta",
    -1: "right|direita|direito",
}
NUMBER_OF = _word(NUMBERS)
_screen = r"(?:monitor|screen|display|tela)"
_on = r"(?:(?:on|to|in|of|no|na|pro|pra|para o|para a|do|da|em)\s+)?(?:(?:the|o|a)\s+)?"
SCREEN_RE = re.compile(
    rf"\s*\b{_on}(?:{_screen}\s+(?:(?:number|numero|d[aeo])\s+)?(?P<after>{_alt(NUMBERS)})"
    rf"|(?P<before>{_alt(NUMBERS)})\s+{_screen})$")
SLOT_RE = re.compile(
    rf"^(.*?)\s*\b(?:(?:on|to|at|in|into|no|na|do|da|a|ao|em|pra|para|pro)\s+)?(?:(?:the|a|o)\s+)?"
    rf"(?:(?:lado|metade|parte|canto)\s+(?:d[aeo]\s+)?)?({_alt(SLOTS)})"
    rf"(?:\s+(?:side|half|part|lado))?(?:\s+(?:of the screen|da tela))?$")
SPLIT_RE = re.compile(
    r"^(?:split|divide|divida|dividir)\s+(?:the\s+|a\s+)?(?:screen|tela)(?:\s+(?:with|between|em|entre|com))?\s+"
    r"(.+?)\s+(?:and|e)\s+(.+)$")
JOIN_RE = re.compile(r"\s*(?:[,;]|\.(?=\s|$)|\b(?:and then|then|and|e depois|depois|e)\b)\s*")


_screens = r"(?:monitor|monitors|monitores|screen|screens|display|displays|tela|telas)"
_numbers = r"(?:number|numbers|numero|numeros)"
SCREENS_RE = re.compile(
    rf"(?:show|show me|mostra|mostre|mostrar|identify|identifica|identifique|numera|numere|enumera)"
    rf"(?: (?:the|me|os|as|o|a|me os|me as))?"
    rf" (?:{_screens}(?: {_numbers})?|{_numbers} (?:of the |on the |das |dos |nas |nos |de |)?{_screens})"
    rf"|(?:which|qual|quais)(?: is| are| e| sao)?(?: the| a| o| as| os)?"
    rf" (?:{_screens} (?:is which|e qual|e cada uma|e cada um|e quem)|{_screens} (?:number |numero )?(?:\d|one|two|three|um|dois|tres)"
    rf"|{_numbers} (?:of the |das |dos )?{_screens})")


MINIMIZE_ALL_RE = re.compile(
    r"(?:minimiz ?a|minimize|minimizar|esconde|esconda|hide)"     # speech sometimes splits "minimiz a"
    r" (?:tudo|todos|todas|everything|all)(?: (?:os|as|the))?(?: (?:programas|janelas|apps|aplicativos|windows|programs))?"
    r"|(?:mostra|mostre|show|go to|vai para|vai pra)(?: me)?(?: a| o| the)? (?:area de trabalho|desktop)")


BACK_RE = re.compile(
    r"(?P<back>volta|voltar|volte|go back|back|previous page|pagina anterior"
    r"|(?:volta|voltar|volte|go back)(?: uma| a| pra| para a| to the)? (?:pagina|page)(?: anterior)?)"
    r"|(?P<forward>avanca|avancar|avance|go forward|forward|next page)")


def asks_back(text):
    """"volta" / "go back" -> "back", "avança" -> "forward", else None. The browser's history, with no model."""
    found = BACK_RE.fullmatch(re.sub(r"\s+", " ", re.sub(POLITE, " ", normalize(text))).strip())
    return found and ("back" if found["back"] else "forward")


def asks_minimize_all(text):
    """"Minimiza tudo", "minimize all windows", "mostra a área de trabalho": done with no model."""
    text = re.sub(r"\s+", " ", re.sub(POLITE, " ", normalize(text))).strip()
    return bool(MINIMIZE_ALL_RE.fullmatch(text))


def asks_screens(text):
    """"Show the screen numbers", "mostra as telas", "qual é a tela 1": answered by showing them, with no model."""
    text = re.sub(r"\s+", " ", re.sub(POLITE, " ", normalize(text))).strip()
    return bool(SCREENS_RE.fullmatch(text))


class NotUnderstood(Exception):
    pass


@dataclass
class Step:
    query: str                    # what the user called the app
    open: bool = False
    new_window: bool = False
    slot: str | None = None       # left, right, top, bottom, center, full
    other_monitor: bool = False
    screen: int | None = None     # counted from the left, from 1; -1 is the rightmost
    act: str | None = None        # close, minimize, focus
    app: dict | None = field(default=None, repr=False)


def _clean(text):
    """Like normalize, but keeps the separators that split a sentence."""
    parts = re.split(r"([,;]|\.(?=\s|$))", text)
    return re.sub(r"\s+", " ", " ".join(p if p in ",;." else normalize(p) for p in parts if p)).strip()


def parse(text):
    """Returns a list of Steps. Raises NotUnderstood with the part that failed."""
    text = re.sub(r"\s+", " ", re.sub(POLITE, " ", _clean(text))).strip(" ,;.")
    if not text:
        raise NotUnderstood(text)
    steps, verb, last = [], None, None

    whole = SPLIT_RE.match(text)
    if whole:
        return [Step(_name(q), open=True, slot=s) for q, s in zip(whole.groups(), ("left", "right"))]

    for clause in JOIN_RE.split(text):
        if not clause:
            continue
        found = VERB_RE.match(clause)
        rest = clause
        if found:
            verb, rest = VERB_OF[found[1]], found[2]

        rest, other, screen = _monitor(rest)
        slot = None
        placed = SLOT_RE.match(rest)
        if placed:
            rest, slot = placed[1], SLOT_OF[placed[2]]
        if not (other or screen):      # "browser on screen 2 on the left"
            rest, other, screen = _monitor(rest)
        new = bool(re.search(r"\b(?:new|another|nova|novo|outra|outro)\b", rest))
        rest = re.sub(r"\b(?:new|another|nova|novo|outra|outro)\b|\b(?:window|janela)\b(?:\s+(?:of|do|da|de))?", " ", rest)
        name = _name(rest)

        if not name or name in PRONOUNS:
            if last is None:
                raise NotUnderstood(clause)
            name = last
        if not found and not (slot or other or screen) and verb not in ("open", "close", "minimize"):
            raise NotUnderstood(clause)
        last = name

        if verb in ("close", "minimize", "focus") and not (slot or other or screen):
            steps.append(Step(name, act=verb))
            continue
        if verb == "full":
            slot = "full"
        if verb == "place" and found and not (slot or other or screen):
            raise NotUnderstood(clause)
        # "open text and the browser, text on the left": one step per app.
        step = next((s for s in steps if s.query == name and not s.act and not new), None)
        if step is None:
            step = Step(name, open=True, new_window=new)
            steps.append(step)
        step.slot = slot or step.slot
        step.other_monitor = step.other_monitor or other
        step.screen = screen or step.screen
    if not steps:
        raise NotUnderstood(text)
    return steps


def _monitor(text):
    """Takes "on the other monitor" or "on screen 2" off the end. Returns (rest, other, screen)."""
    if MONITOR_RE.search(text):
        return MONITOR_RE.sub("", text), True, None
    found = SCREEN_RE.search(text)
    if found:
        return text[:found.start()], False, NUMBER_OF[found["after"] or found["before"]]
    return text, False, None


def _name(text):
    # Speech often hears "abre o navegador" as "abri or navegador": no app name starts with "or".
    return re.sub(rf"^(?:or\s+)?{ARTICLES}", "", re.sub(r"\s+", " ", text).strip()).strip()
