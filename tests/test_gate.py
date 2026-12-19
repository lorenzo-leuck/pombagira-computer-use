import pytest

from pombagira.gate import Gate

BROWSER = {"name": "Vivaldi", "categories": ["Network", "WebBrowser"]}
EDITOR = {"name": "Sublime Text", "categories": ["TextEditor", "Development"]}
TERMINAL = {"name": "Terminal", "categories": ["System", "TerminalEmulator"]}
MAIL = {"name": "Thunderbird", "categories": ["Network", "Email"]}


@pytest.mark.parametrize("name, arg, app", [
    ("close", "Calculator", None),
    ("click", "Send", MAIL), ("click", "Enviar", MAIL), ("click", "Delete forever", BROWSER),
    ("click", "Comprar agora", BROWSER), ("click", "Place order", BROWSER), ("click", "Excluir", BROWSER),
    ("click", "SEND", MAIL), ("click", "Log out", BROWSER),
    ("mouse", "Click the blue Pay button", BROWSER), ("mouse", "Drag the file to the Trash", None),
    ("key", "ctrl+enter", MAIL), ("key", "Enter+Ctrl", MAIL), ("key", "ctrl+Return", MAIL),
    ("key", "delete", {"name": "Files", "categories": ["FileManager"]}),
    ("key", "alt+F4", BROWSER), ("key", "ctrl+w", BROWSER), ("key", "ctrl+q", EDITOR),
    ("key", "enter", TERMINAL), ("key", "Return", TERMINAL), ("type", "rm -rf x\n", TERMINAL),
])
def test_asks(name, arg, app):
    assert Gate().review(name, arg, app)


@pytest.mark.parametrize("name, arg, app", [
    ("click", "Next", BROWSER), ("click", "Display settings", None), ("click", "Newspaper", BROWSER),
    ("mouse", 'Drag the "beach.jpg" icon onto the "Trip" folder', None),
    ("key", "ctrl+l", BROWSER), ("key", "ctrl+n", EDITOR), ("key", "enter", EDITOR), ("key", "delete", EDITOR),
    ("type", "send this to Ana", EDITOR), ("type", "ls", TERMINAL), ("scroll", "down 5", BROWSER),
])
def test_does_not_ask(name, arg, app):
    assert Gate().review(name, arg, app) is None


def test_search_in_the_address_bar_is_free():
    gate = Gate()
    for step in (("key", "ctrl+l"), ("type", "weather"), ("key", "enter")):
        assert gate.review(*step, BROWSER) is None


def test_enter_after_typing_elsewhere_asks():
    gate = Gate()
    gate.review("type", "hello", MAIL)
    assert gate.review("key", "enter", MAIL)


def test_address_bar_pass_is_used_once():
    gate = Gate()
    for step in (("key", "ctrl+l"), ("type", "x"), ("key", "enter"), ("type", "a message")):
        gate.review(*step, BROWSER)
    assert gate.review("key", "enter", BROWSER)


def test_address_bar_pass_does_not_follow_to_another_app():
    gate = Gate()
    gate.review("key", "ctrl+l", BROWSER)
    gate.review("type", "hello", MAIL)
    assert gate.review("key", "enter", MAIL)


def test_tab_then_enter_or_space_asks():
    for press in ("enter", "space"):
        gate = Gate()
        gate.review("key", "tab", MAIL)
        assert gate.review("key", press, MAIL)


def test_a_click_ends_the_address_bar_pass():
    gate = Gate()
    gate.review("key", "ctrl+l", BROWSER)
    gate.review("click", "Reply box", BROWSER)
    gate.review("type", "hi", BROWSER)
    assert gate.review("key", "enter", BROWSER)
