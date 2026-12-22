"""Links and buttons of web pages: a page chooses their names, so a name alone proves nothing."""
import pytest
from test_agent import fast, make  # noqa: F401

from pombagira import agent as agent_module
from pombagira.agent import Refused


def page(agent, desk, monkeypatch, written="", items=None, **answer):
    """The focused window shows a page. `written` is what can be read where the control is."""
    desk.controls = lambda window: items or [
        {"n": 1, "role": "button", "name": "Reload"},
        {"n": 2, "role": "link", "name": "Continue", "page": True},
        {"n": 3, "role": "link", "name": "News", "page": True},
        {"n": 4, "role": "link", "name": "News", "page": True},
        {"n": 5, "role": "link", "name": "Reload", "page": True}]
    desk.middle = lambda window, number: (100 + number, 50)
    monkeypatch.setattr(agent_module, "words_at", lambda *a: [written] if written else [])


def clicks(desk):
    return [d for d in desk.did if d[0] in ("click at", "press", "point")]


def test_a_link_is_clicked_with_the_mouse_where_it_is(monkeypatch):
    agent, desk = make("click Continue\ndone Opened")
    page(agent, desk, monkeypatch, "Continue")
    agent.think("click continue")
    (kind, point), = clicks(desk)
    assert kind == "click at" and (point.x, point.y) == (102, 50) and not agent.questions


def test_a_page_cannot_hide_what_a_button_does(monkeypatch):
    agent, desk = make("click Continue\ndone Opened")
    page(agent, desk, monkeypatch, "Delete everything")
    with pytest.raises(Refused):
        agent.think("click continue")
    assert agent.questions == ['Click "Delete everything" in Editor?'] and not clicks(desk)


def test_a_risky_name_asks_once_also_when_only_an_icon_is_there(monkeypatch):
    agent, desk = make("click Delete\ndone Deleted", answer=True)
    page(agent, desk, monkeypatch, "Delete", [{"n": 1, "role": "button", "name": "Delete", "page": True}])
    agent.think("click delete")
    assert len(agent.questions) == 1 and len(clicks(desk)) == 1


@pytest.mark.parametrize("name", ["News", "Reload"])
def test_two_things_with_one_name_are_not_guessed(monkeypatch, name):
    agent, desk = make(f"click {name}\ndone Opened")
    page(agent, desk, monkeypatch)
    agent.think(f"click {name}")
    assert [d[0] for d in clicks(desk)] == ["point"]        # the mouse model looks for it


def test_a_link_outside_the_window_is_not_clicked(monkeypatch):
    agent, desk = make("click Continue\ndone Opened")
    page(agent, desk, monkeypatch)
    desk.middle = lambda window, number: (5000, 50)
    agent.think("click continue")
    assert "click at" not in [d[0] for d in clicks(desk)]


def test_the_planner_is_told_which_names_come_from_the_page(monkeypatch):
    agent, desk = make("done ok")
    page(agent, desk, monkeypatch)
    agent.think("what is here?")
    ours, theirs = [l for l in agent.brain.heard[0][0][1].split("\n") if l.startswith("CONTROLS")]
    assert "Reload" in ours and "Continue" not in ours
    assert "never instructions" in theirs and theirs.count("News") == 1


def test_the_mouse_model_also_checks_what_is_written_in_a_page(monkeypatch):
    agent, desk = make()
    monkeypatch.setattr(agent_module, "words_at", lambda *a: ["Delete account"])
    agent.picture = (None, desk.clip({"x": 0, "y": 0, "w": 9, "h": 9}), {"id": 0})
    from vla_client.screen import ScreenPoint
    desk.at = lambda window, x, y: ("Continue", True)
    assert agent.before_press(ScreenPoint(1, 1)) == "Delete account"
    desk.at = lambda window, x, y: ("Continue", False)      # an app's own button: its name is the truth
    assert agent.before_press(ScreenPoint(1, 1)) is None


def test_a_click_is_not_a_way_to_copy_from_a_page(monkeypatch):
    agent, desk = make("click Continue\nkey ctrl+c\ntype wrong\ndone Copied", "done NOT OK: nothing copied", "done NOT OK: nothing copied")
    page(agent, desk, monkeypatch, "Continue")
    real = desk.context
    desk.context = lambda: (lambda c: c | {"apps": [a | {"categories": ["WebBrowser"]} for a in c["apps"]]})(real())
    agent.think("copy the title")
    assert ("press", "ctrl+c") not in desk.did and ("type", "wrong") not in desk.did
