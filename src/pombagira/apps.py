"""Works out which app the user means, from their own desktop: defaults, dock and usage."""

import difflib
import re
import unicodedata

# Words people use for a kind of app, not a name. "default:" asks the system for
# the user's default app. "category:" takes the one they use most.
CONCEPTS = {
    "default:text": "text|text editor|texto|editor de texto|bloco de notas|notepad|notes|notas",
    "default:browser": "browser|web browser|internet|web|navegador|navegador web",
    "default:files": "files|file manager|folder|folders|arquivos|pasta|pastas|gerenciador de arquivos",
    "default:music": "music|music player|musica|player de musica",
    "default:mail": "email|mail|e mail|correio",
    "category:IDE": "code|code editor|ide|codigo|editor de codigo",
    "category:TerminalEmulator": "terminal|console|shell|command line|linha de comando",
    "category:Player": "video|video player|videos|player de video|reprodutor de video",
    "category:Clock": "clock|clocks|relogio",
    "category:Calendar": "calendar|calendario|agenda",
    "category:Calculator": "calculator|calc|calculadora",
    "category:Settings": "settings|system settings|configuracoes|ajustes",
}
CONCEPT_OF = {word: rule for rule, words in CONCEPTS.items() for word in words.split("|")}

# Short names people say for apps that spell them differently.
NICKNAMES = {"vs code": "visual studio", "vscode": "visual studio", "task manager": "system monitor",
             "monitor do sistema": "system monitor", "gerenciador de tarefas": "system monitor"}


def normalize(text):
    """Lower case, no accents, no punctuation."""
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


class NotFound(Exception):
    pass


class Ambiguous(Exception):
    def __init__(self, query, apps):
        super().__init__(query)
        self.query, self.apps = query, apps


def _habit(app):
    """Sort key: most used first, then dock order, then name."""
    far = 10_000
    return (app["usage"] if app["usage"] >= 0 else far,
            app["dock"] if app["dock"] >= 0 else far,
            normalize(app["name"]))


def _known(app):
    return app["usage"] >= 0 or app["dock"] >= 0


def _match(query, app):
    """How well an app's name fits, 0 to 100."""
    names = {normalize(app["name"]), normalize(app.get("original") or "")} - {""}
    if query in names:
        return 100
    words = query.split()
    best = 0
    for name in names:
        tokens = name.split()
        if all(any(t == w for t in tokens) for w in words):
            best = max(best, 80)
        elif all(any(t.startswith(w) for t in tokens) for w in words) and len(query) >= 3:
            best = max(best, 70)
        elif difflib.SequenceMatcher(None, query, name).ratio() >= 0.8:
            best = max(best, 50)  # misheard or mistyped
    if best < 60:
        ident = normalize(app["id"].removesuffix(".desktop")).split()
        if all(w in ident for w in words):
            best = 60
    if best < 40:
        extra = {normalize(k) for k in [app.get("generic") or "", *app.get("keywords", [])]}
        if query in extra:
            best = 40
    return best


def resolve(query, context, aliases=None):
    """Returns the app the user means, or raises NotFound or Ambiguous."""
    query = normalize(query)
    apps = {a["id"]: a for a in context["apps"]}
    alias = (aliases or {}).get(query)
    if alias in apps:
        return apps[alias]
    query = NICKNAMES.get(query, query)

    rule = CONCEPT_OF.get(query)
    if rule:
        kind, _, value = rule.partition(":")
        if kind == "default":
            found = apps.get(context["defaults"].get(value))
            if found:
                return found
        else:
            group = sorted((a for a in apps.values() if value in a["categories"]), key=_habit)
            if group and (len(group) == 1 or _known(group[0])):
                return group[0]
            named = [a for a in group if normalize(a["name"]) == query]    # "terminal" is the app called Terminal
            if named:
                return named[0]
            if group:
                raise Ambiguous(query, group[:4])

    scored = [(s, a) for a in apps.values() if (s := _match(query, a))] if query else []
    if not scored:
        raise NotFound(query)
    top = max(s for s, _ in scored)
    group = sorted((a for s, a in scored if s == top), key=_habit)
    if len(group) > 1 and not _known(group[0]):
        raise Ambiguous(query, group[:4])
    return group[0]
