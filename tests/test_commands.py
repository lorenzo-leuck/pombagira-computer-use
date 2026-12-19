import pytest

from pombagira.apps import Ambiguous, NotFound, resolve
from pombagira.commands import NotUnderstood, parse
from pombagira.runner import plan


def app(id, original, categories=(), dock=-1, usage=-1, name=None):
    return {"id": id + ".desktop", "name": name or original, "original": original, "generic": "", "keywords": [],
            "categories": list(categories), "dock": dock, "usage": usage, "running": False}


# Copied from the real desktop on 2026-12-17.
IDE = ("TextEditor", "Development", "IDE")
APPS = [
    app("vivaldi_vivaldi-stable", "Vivaldi", ["Network", "WebBrowser"], 0, 0),
    app("code-insiders", "Visual Studio Code - Insiders", IDE, 4, 1),
    app("vlc", "VLC media player", ["AudioVideo", "Player"], 18, 2),
    app("org.gnome.Terminal", "Terminal", ["System", "TerminalEmulator"], 12, 3),
    app("org.gnome.Nautilus", "Files", ["GNOME", "Utility"], 11, 4, name="Arquivos"),
    app("vivaldi-snapshot", "Vivaldi Snapshot", ["Network", "WebBrowser"], 1, 5),
    app("sublime-text_subl", "Sublime Text", ["TextEditor", "Development"], 9, 6),
    app("org.gnome.Calculator", "Calculator", ["Utility", "Calculator"], 16, 7, name="Calculadora"),
    app("google-chrome", "Google Chrome", ["Network", "WebBrowser"], 2, 10),
    app("code", "Visual Studio Code", IDE, 3),
    app("dev.zed.Zed", "Zed", IDE, 8),
    app("cursor", "Cursor", IDE, 7),
    app("foo-a", "Foo Reader"),
    app("foo-b", "Foo Writer"),
]
CONTEXT = {
    "apps": APPS,
    "defaults": {"text": "sublime-text_subl.desktop", "browser": "vivaldi_vivaldi-stable.desktop",
                 "files": "org.gnome.Nautilus.desktop", "video": "vlc.desktop"},
    "windows": [], "monitors": [{}, {}], "primary": 0, "current": 0,
}


@pytest.mark.parametrize("query, expected", [
    ("text", "sublime-text_subl"), ("texto", "sublime-text_subl"), ("editor de texto", "sublime-text_subl"),
    ("browser", "vivaldi_vivaldi-stable"), ("navegador", "vivaldi_vivaldi-stable"),
    ("code", "code-insiders"), ("código", "code-insiders"), ("visual studio code", "code"),
    ("chrome", "google-chrome"), ("vivaldi", "vivaldi_vivaldi-stable"), ("sublime", "sublime-text_subl"),
    ("files", "org.gnome.Nautilus"), ("arquivos", "org.gnome.Nautilus"), ("calculadora", "org.gnome.Calculator"),
    ("calculator", "org.gnome.Calculator"), ("terminal", "org.gnome.Terminal"), ("zed", "dev.zed.Zed"),
    ("vlc", "vlc"), ("video", "vlc"), ("vs code", "code-insiders"), ("vivaldy", "vivaldi_vivaldi-stable"),
])
def test_names_mean_the_users_own_apps(query, expected):
    assert resolve(query, CONTEXT)["id"] == expected + ".desktop"


def test_unknown_and_tied_names_are_not_guessed():
    with pytest.raises(NotFound):
        resolve("photoshop", CONTEXT)
    with pytest.raises(Ambiguous) as e:
        resolve("foo", CONTEXT)
    assert len(e.value.apps) == 2


def test_a_taught_word_wins():
    assert resolve("text", CONTEXT, {"text": "dev.zed.Zed.desktop"})["name"] == "Zed"


def short(text):
    out = []
    for s in plan(text, CONTEXT):
        words = [s.act or ("new" if s.new_window else "open"), s.app["id"].split(".desktop")[0]]
        out.append(" ".join(words + [w for w in (s.slot, "other" if s.other_monitor else None,
                                                 s.screen and f"screen{s.screen}") if w]))
    return out


T, B, C = "sublime-text_subl", "vivaldi_vivaldi-stable", "org.gnome.Calculator"


@pytest.mark.parametrize("text, expected", [
    ("open text", [f"open {T}"]),
    ("Open text and the browser.", [f"open {T}", f"open {B}"]),
    ("open text and the browser, text on the left, browser on the right", [f"open {T} left", f"open {B} right"]),
    ("text on the left, browser on the right", [f"open {T} left", f"open {B} right"]),
    ("text left and browser right", [f"open {T} left", f"open {B} right"]),
    ("split the screen with text and the browser", [f"open {T} left", f"open {B} right"]),
    ("put the browser on the left side and the calculator on the right half", [f"open {B} left", f"open {C} right"]),
    ("open sublime and put it on the right", [f"open {T} right"]),
    ("open text, sublime on the left", [f"open {T} left"]),
    ("open text on the other monitor", [f"open {T} other"]),
    ("move the browser to the left on the other screen", [f"open {B} left other"]),
    ("open a new browser window", [f"new {B}"]),
    ("maximize the browser", [f"open {B} full"]),
    ("please switch to the terminal", ["focus org.gnome.Terminal"]),
    ("close the calculator and the terminal", [f"close {C}", "close org.gnome.Terminal"]),
    ("abra o texto e o navegador", [f"open {T}", f"open {B}"]),
    ("abre o editor de texto e o navegador, texto na esquerda, navegador na direita", [f"open {T} left", f"open {B} right"]),
    ("coloca o navegador à esquerda e a calculadora à direita", [f"open {B} left", f"open {C} right"]),
    ("texto do lado esquerdo e navegador no lado direito", [f"open {T} left", f"open {B} right"]),
    ("divide a tela entre o texto e o navegador", [f"open {T} left", f"open {B} right"]),
    ("feche a calculadora", [f"close {C}"]),
    ("minimiza o navegador por favor", [f"minimize {B}"]),
    ("abre a calculadora no outro monitor", [f"open {C} other"]),
    ("open the browser on screen 2", [f"open {B} screen2"]),
    ("open the browser on screen two on the left", [f"open {B} left screen2"]),
    ("put the calculator on the right of screen 1", [f"open {C} right screen1"]),
    ("open text on the second monitor and the browser on the first screen", [f"open {T} screen2", f"open {B} screen1"]),
    ("move the browser to the right screen", [f"open {B} screen-1"]),
    ("abre o navegador na tela 2", [f"open {B} screen2"]),
    ("abre o navegador na tela dois", [f"open {B} screen2"]),
    ("abre o texto na esquerda da tela 1 e o navegador na tela 2", [f"open {T} left screen1", f"open {B} screen2"]),
    ("abre o navegador na tela 2 na direita", [f"open {B} right screen2"]),
    ("coloca a calculadora na segunda tela", [f"open {C} screen2"]),
    ("joga o navegador pra tela da direita", [f"open {B} screen-1"]),
    ("abre o texto na tela da esquerda em tela cheia", [f"open {T} full screen1"]),
    ("abre uma nova janela do navegador no monitor 2", [f"new {B} screen2"]),
    ("abre o navegador na direita da tela", [f"open {B} right"]),
    ("open the browser full screen", [f"open {B} full"]),
])
def test_commands(text, expected):
    assert short(text) == expected


@pytest.mark.parametrize("text", ["", "hello there", "put it on the left", "put the browser", "open",
                                  "what is the weather", "on the left"])
def test_unclear_commands_are_refused(text):
    with pytest.raises(NotUnderstood):
        parse(text)


def test_a_glued_confirm_is_read():
    from pombagira.brain import parse_line
    assert parse_line("confirmDid you mean: erase this drawing?") == ("confirm", "Did you mean: erase this drawing?")
    assert parse_line("confirm erase it?") == ("confirm", "erase it?")
    assert parse_line("confirm\tDraw a sun?") == ("confirm", "Draw a sun?")


def test_a_kind_of_app_with_several_unused_ones_takes_the_one_called_so():
    # A new computer: no usage, nothing in the dock. "terminal" is the app called Terminal.
    apps = [app("org.gnome.Terminal", "Terminal", ["TerminalEmulator"]), app("org.gnome.Ptyxis", "Ptyxis", ["TerminalEmulator"])]
    context = {"apps": apps, "defaults": {}}
    assert resolve("terminal", context)["name"] == "Terminal"
    with pytest.raises(Ambiguous):
        resolve("console", context)


def test_screens_are_counted_from_the_left():
    from pombagira.bridge import BridgeError
    from pombagira.runner import screen_index
    # GNOME's own order is not where the screens stand.
    context = {"monitors": [{"x": 1920, "y": 0}, {"x": 0, "y": 0}, {"x": 3840, "y": 0}]}
    assert [screen_index(context, n) for n in (1, 2, 3, -1)] == [1, 0, 2, 2]
    with pytest.raises(BridgeError):
        screen_index(context, 4)
    assert screen_index({"monitors": [{"x": 0, "y": 0}]}, 1) == 0


@pytest.mark.parametrize("text", ["mostra os números das telas", "mostra as telas", "Mostre os monitores, por favor",
                                  "qual é a tela 1?", "quais são os números das telas", "qual tela é qual",
                                  "show the screen numbers", "show me the screens", "which screen is which",
                                  "identifica as telas"])
def test_asking_for_screen_numbers(text):
    from pombagira.commands import asks_screens
    assert asks_screens(text)


@pytest.mark.parametrize("text", ["abre o navegador na tela 2", "escreve os números na tela", "mostra o navegador",
                                  "qual tela tem o navegador aberto", "show the browser on screen 2",
                                  "tira um print da tela"])
def test_other_requests_about_screens_are_not_taken(text):
    from pombagira.commands import asks_screens
    assert not asks_screens(text)


def test_one_apps_steps_run_in_order_and_apps_at_once():
    import threading
    import time
    from pombagira.runner import run
    steps = plan("abre o navegador na tela 1, abre uma nova janela do navegador na tela 2 e a calculadora", CONTEXT)
    order, lock = [], threading.Lock()

    class Bridge:
        def open(self, app, new):
            time.sleep(0.05 if not new else 0)       # the plain open is slower: it must still come first
            with lock:
                order.append((app.split(".")[0], new))
            return {"window": 1, "reused": not new, "started_ms": 0, "ready_ms": 0}

        def place(self, window, slot, monitor):
            return {"ms": 0}

    results, _ = run(Bridge(), steps, {**CONTEXT, "monitors": [{"x": 0}, {"x": 1920}]})
    assert [ok for _s, ok, _n in results] == [True, True, True]
    browser = [new for app, new in order if app == "vivaldi_vivaldi-stable"]
    assert browser == [False, True]


@pytest.mark.parametrize("text, wanted", [
    ("minimiza tudo", True), ("Minimiza todos os programas", True), ("minimize todas as janelas", True),
    ("mostra a área de trabalho", True), ("minimize everything", True), ("show the desktop", True),
    ("hide all windows", True), ("minimiza o navegador", False), ("abre a área de trabalho", False),
    ("salva na área de trabalho", False),
])
def test_minimizing_everything(text, wanted):
    from pombagira.commands import asks_minimize_all
    assert asks_minimize_all(text) == wanted


@pytest.mark.parametrize("text, way", [
    ("volta", "back"), ("Volta.", "back"), ("voltar", "back"), ("volta pra página anterior", "back"),
    ("página anterior", "back"), ("go back", "back"), ("avança", "forward"), ("go forward", "forward"),
    ("volta pro navegador", None), ("volta pro editor de texto", None), ("volta o arquivo", None),
])
def test_back_and_forward_in_the_browser(text, way):
    from pombagira.commands import asks_back
    assert (asks_back(text) or None) == way


def test_or_heard_for_the_portuguese_article_is_not_part_of_the_name():
    assert [s.query for s in parse("abre or color paint")] == ["color paint"]
    assert [s.query for s in parse("Abri o navegador")] == ["navegador"]
