"""Planning during the pause that may end a sentence."""
import queue
import threading
import time

import pytest
from test_agent import fast, make  # noqa: F401

from pombagira import learned
from pombagira.conductor import Conductor


def ready(*replies):
    agent, desk = make(*replies)
    agent.brain.available = True
    return agent, desk


def heard(agent, times):
    end = time.monotonic() + 3
    while len(agent.brain.heard) < times and time.monotonic() < end:
        threading.Event().wait(0.01)
    return len(agent.brain.heard)


def test_the_plan_is_used_when_nothing_changed():
    agent, desk = ready("type cats\ndone Cats")
    agent.guess("write cats", lambda: True)
    assert heard(agent, 1) == 1
    assert not desk.did                         # nothing runs before the sentence is over
    assert agent.think("write cats") == "Cats"
    assert [d for d in desk.did if d[0] == "type"] == [("type", "cats")]
    assert agent.brain.heard[0][0][1].startswith("REQUEST: write cats")
    assert len([h for h in agent.brain.heard if h[-1][1].startswith("REQUEST")]) == 1


@pytest.mark.parametrize("change", ["words", "window", "stop"])
def test_the_plan_is_thrown_away_when_something_changed(change):
    agent, desk = ready("type wrong\ndone Wrong", "type right\ndone Right")
    agent.guess("write cats", lambda: True)
    heard(agent, 1)
    if change == "window":
        desk.focus = "mail.desktop"
    if change == "stop":
        agent.stop()
        agent.cancelled.clear()
    assert agent.think("write cats and dogs" if change == "words" else "write cats") == "Right"
    assert ("type", "wrong") not in desk.did


def test_the_same_pause_asks_only_once():
    agent, _ = ready("done ok", "done again")
    agent.guess("write cats", lambda: True)
    agent.guess("write cats", lambda: True)
    assert heard(agent, 1) == 1


def test_no_plan_when_it_is_not_wanted_any_more():
    agent, _ = ready("done ok")
    agent.guess("write cats", lambda: False)
    assert agent.guessed is None and not agent.brain.heard


@pytest.mark.parametrize("text, needed", [
    ("open the editor", False), ("stop", False), ("go back", False), ("minimize everything", False),
    ("save this layout as work", False), ("save this as a routine called mornings", False),
    ("write a letter to my aunt", True), ("open the editor, actually, the mail", True)])
def test_only_what_the_planner_will_get(text, needed):
    agent, desk = ready()
    c = Conductor.__new__(Conductor)
    c.agent, c.bridge, c.aliases, c.requests = agent, desk, {}, queue.Queue()
    assert c.needs_planner(text) is needed


def test_what_was_learned_needs_no_plan(monkeypatch):
    agent, desk = ready()
    agent.settings_learn = True
    monkeypatch.setattr(learned, "ready", lambda name: {"steps": []})
    c = Conductor.__new__(Conductor)
    c.agent, c.bridge, c.aliases = agent, desk, {}
    assert not c.needs_planner("write a letter to my aunt")
