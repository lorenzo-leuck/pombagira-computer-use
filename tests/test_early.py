import pytest

from pombagira.early import Early, corrects, settled

APPS = [
    {"id": "sublime.desktop", "name": "Sublime Text", "categories": ["TextEditor"], "dock": 0, "usage": 9},
    {"id": "vivaldi.desktop", "name": "Vivaldi", "categories": ["WebBrowser"], "dock": 0, "usage": 99},
    {"id": "calc.desktop", "name": "Calculator", "categories": ["Calculator"], "dock": 0, "usage": 1},
    {"id": "files.desktop", "name": "Files", "categories": ["FileManager"], "dock": 0, "usage": 5},
]


@pytest.mark.parametrize("partial, ready", [
    ("open text", ""),
    ("open text and", ""),
    ("open text and the", ""),
    ("open text and the browser", ""),                       # "browser" may still be growing
    ("open text and the browser on", "open text"),
    ("open text, put it", "open text"),
    ("open text, no", ""),
    ("open text, no wait", ""),
    ("open text, actually the calculator", ""),
    ("open text, open the browser, no wait the", ""),
    ("abre o texto e na", ""),
    ("abre o texto e na verdade a calculadora", ""),
    ("abre o texto, abre o navegador", "abre o texto"),
    ("open text if you can", ""),
    ("open text, if it is closed", ""),
    ("open text, but not now please", ""),
])
def test_settled(partial, ready):
    assert settled(partial) == ready


@pytest.mark.parametrize("text, yes", [
    ("search for tomorrow's weather, actually the weekend's", True),
    ("Na verdade, do fim de semana", True),
    ("open text and the browser", False),
    ("open the calculator", False),
])
def test_corrects(text, yes):
    assert corrects(text) is yes


def grow(text, monkeypatch, context):
    """Feeds a sentence word by word, as the speech model does."""
    early, log = Early(), []
    words = text.split()
    for n in range(1, len(words) + 1):
        log += [(s.app["name"], s.slot, n) for s in early.feed(" ".join(words[:n]), context)]
    return early, log


@pytest.fixture
def context():
    return {"apps": [dict(a) for a in APPS], "windows": [], "monitors": [{}], "current": 0, "defaults": {}}


def test_each_step_starts_once(monkeypatch, context):
    early, log = grow("open sublime, the calculator, and then files on the left", monkeypatch, context)
    names = [name for name, _, _ in log]
    assert names.count("Sublime Text") == 1
    assert len(names) == len(set(names))


def test_a_short_breath_releases_the_last_step(context):
    early = Early()
    assert early.feed("open text and the browser", context) == []
    assert [s.app["name"] for s in early.feed("open sublime and the calculator", context, paused=True)] == ["Sublime Text", "Calculator"]
    assert early.feed("open sublime and the calculator", context, paused=True) == []


@pytest.mark.parametrize("text", ["open sublime, no wait", "close the calculator", "open sublime and", "search for cats"])
def test_a_breath_does_not_release_unsafe_or_open_ended(text, context):
    assert Early().feed(text, context, paused=True) == []


def test_closing_never_starts_early(monkeypatch, context):
    _, log = grow("close the calculator and open files on the left", monkeypatch, context)
    assert log == []


def test_the_rest_runs_at_the_end(monkeypatch, context):
    from pombagira.runner import plan
    text = "open sublime, open the calculator on the left, files on the right"
    early, _ = grow(text, monkeypatch, context)
    left = early.remaining(plan(text, context))
    assert [(s.app["name"], s.slot) for s in left] == [("Files", "right")]


def test_a_later_place_is_not_lost(monkeypatch, context):
    from pombagira.runner import plan
    text = "open sublime and the calculator, sublime on the left"
    early, log = grow(text, monkeypatch, context)
    assert ("Sublime Text", None) in [(a, b) for a, b, _ in log]
    left = early.remaining(plan(text, context))
    assert ("Sublime Text", "left") in [(s.app["name"], s.slot) for s in left]
