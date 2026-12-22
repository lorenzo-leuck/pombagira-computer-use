"""Requests that worked twice the same way run again with no model."""
import pytest
from test_agent import fast, make  # noqa: F401

from pombagira import learned
from pombagira.agent import Stopped

PLAN = "open editor\nkey ctrl+n\ntype milk and eggs\ndone Written"
ASK = "write milk and eggs in a new document"


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(learned, "FILE", tmp_path / "learned.json")


def times(agent, ask, *plans):
    """Asks once for each plan, which the pretend model answers with."""
    for plan in plans:
        agent.brain.replies = plan.split("\n\n")
        agent.think(ask)


def taught(*plans, ask=ASK, **more):
    """An agent that has carried out the request with each of these plans."""
    agent, desk = make(**more)
    agent.settings_learn = True
    times(agent, ask, *plans)
    desk.did.clear()
    agent.brain.heard.clear()
    return agent, desk


def test_the_third_time_needs_no_model():
    agent, desk = taught(PLAN, PLAN)
    assert agent.think(ASK) == "Written"
    assert not agent.brain.heard
    assert [d[0] for d in desk.did] == ["open", "press", "type"]


def test_once_is_not_enough_and_two_different_plans_neither():
    for replies in ([PLAN], [PLAN, PLAN.replace("key ctrl+n\n", "")]):
        learned.clear()
        agent, _ = taught(*replies)
        times(agent, ASK, PLAN)
        assert agent.brain.heard


def test_off_in_the_settings():
    agent, _ = make()
    times(agent, ASK, PLAN, PLAN, PLAN)
    assert not learned.load()


@pytest.mark.parametrize("ask, plan", [
    ("write a poem in the editor", "open editor\ntype Roses are red\ndone ok"),       # the planner's own words
    ("put it in the editor", "open editor\ndone ok"),                                 # depends on what came before
    ("coloca isso no editor", "open editor\ndone ok"),
    ("make a folder Taxes", "file folder ~/Taxes\ndone ok"),                          # files
    ("open the report", "find report\n\nopen editor\ndone ok"),                         # depends on what was found
])
def test_never_learned(ask, plan, monkeypatch):
    from pombagira import system
    monkeypatch.setattr(system, "file", lambda arg: "made")
    agent, _ = taught()
    agent.locate = lambda words: "~/report"
    times(agent, ask, plan, plan)
    assert not learned.load()


def test_a_step_decided_from_the_picture_is_not_learned():
    agent, _ = taught()
    times(agent, "open the mail", *["look\n\nopen mail\ndone ok"] * 2)
    assert not learned.load()


def test_what_needs_the_persons_ok_is_not_learned():
    agent, _ = taught(*["key alt+f4\ndone Closed"] * 2, ask="quit the editor", answer=True)
    assert len(agent.questions) == 2 and not learned.load()


def test_another_document_is_never_typed_into():
    plan = "type milk and eggs\ndone Written"
    agent, desk = taught(plan, plan)
    real = desk.context
    desk.context = lambda: (lambda c: ([w.update(title="thesis.odt") for w in c["windows"]], c)[1])(real())
    agent.there = lambda step, seconds=0: type(agent).there(agent, step, 0)
    agent.brain.replies = ["key ctrl+n\ntype milk and eggs\ndone New one"]
    assert agent.think(ASK) == "New one"
    assert [d[0] for d in desk.did] == ["press", "type"]      # nothing before the planner had decided
    assert learned.ready(learned.key(ASK)) is None


def test_when_a_step_fails_the_planner_goes_on_from_there():
    agent, desk = taught(PLAN, PLAN)
    real, fails = desk.press, [True]

    def press(what):
        if fails.pop() if fails else False:
            raise RuntimeError("no such key")
        real(what)
    desk.press = press
    agent.brain.replies = ["key ctrl+t\ntype milk and eggs\ndone Fixed"]
    assert agent.think(ASK) == "Fixed"
    assert "ALREADY DONE: open editor" in agent.brain.heard[0][0][1]


def test_stopping_it_forgets_the_plan():
    agent, desk = taught(PLAN, PLAN)
    desk.press = lambda what: agent.stop()
    with pytest.raises(Stopped):
        agent.think(ASK)
    assert not learned.load()


def test_speaking_over_it_brings_the_planner_in():
    agent, desk = taught(PLAN, PLAN)
    real = desk.press
    desk.press = lambda what: (real(what), agent.add("no, bread"))
    agent.brain.replies = ["type bread\ndone Bread"]
    assert agent.think(ASK) == "Bread"
    assert "no, bread" in agent.brain.heard[0][0][1] and ("type", "milk and eggs") not in desk.did


def test_new_notes_clear_what_was_learned(tmp_path, monkeypatch):
    from pombagira import notes
    monkeypatch.setattr(notes, "MEMORY_FILE", tmp_path / "memory.json")
    agent, _ = taught(PLAN, PLAN)
    agent.brain.replies = ["remember always use mail\ndone ok"]
    agent.think("remember always use mail")
    assert not learned.load()


def test_only_the_persons_words_or_a_site_they_named():
    assert learned.own_words("search for cheap flights", "cheap flights")
    assert learned.own_words("open you tube", "youtube.com")
    assert not learned.own_words("open youtube", "evil.com")
    assert not learned.own_words("search for flights", "cheap flights")


def test_waiting_or_opening_what_is_open_already_makes_no_difference():
    agent, desk = taught(PLAN, PLAN.replace("open editor\n", "").replace("type", "wait 0\ntype"))
    assert agent.think(ASK) == "Written" and not agent.brain.heard
    assert desk.did[0][0] == "open"      # the longer one is kept: it works from any app


def test_a_search_brings_the_browser_to_the_front(monkeypatch):
    import test_agent
    monkeypatch.setitem(test_agent.MAIL, "categories", ["Network", "WebBrowser"])
    agent, desk = make()
    agent.settings_learn, desk.focus = True, "mail.desktop"
    times(agent, "search for shoes", *["key ctrl+l\ntype shoes\ndone Shoes"] * 2)
    desk.focus = "ed.desktop"
    desk.did.clear()
    assert agent.think("search for shoes") == "Shoes"
    assert desk.did[0] == ("open", "mail.desktop")


def test_a_request_that_did_not_work_out_is_not_learned():
    agent, _ = taught(*[PLAN.replace("done Written", "done NOT OK: the page did not load")] * 2)
    assert not learned.load()
    agent.brain.replies = ["open editor\ndone NOT OK: it is empty"]
    assert agent.think("open the editor") == "It is empty"


def test_what_it_read_on_the_screen_is_never_said_again():
    plan = "open editor\ntype weather\ndone Here is the weather"
    agent, _ = taught()
    times(agent, "write weather", *[plan + "\n\ndone Here is the weather, sunny in Recife"] * 2)
    assert agent.think("write weather") == "Here is the weather"


@pytest.mark.parametrize("ask, plan", [
    ("write weather", "type weather\ndone Here it is\n\ndone It is 31 degrees"),     # the answer was on the screen
    ("write weather", "type weather\nlook\n\ndone It is sunny"),
    ("can you write weather?", "type weather\ndone Yes"),
])
def test_answers_are_not_learned(ask, plan):
    agent, _ = taught()
    times(agent, ask, plan, plan)
    assert not learned.load()
