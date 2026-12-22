"""The person speaks again while a request is still running."""
import queue
import threading

import pytest
from test_agent import Desk, Model, fast, make  # noqa: F401

from pombagira.agent import Agent, Stopped
from pombagira.conductor import Conductor


def says(agent, desk, words, after):
    """The person says `words` while the step `after` is running."""
    real = desk.type
    desk.type = lambda text: (real(text), text == after and agent.add(words))


def test_a_correction_drops_the_rest_and_reaches_the_planner_at_once():
    agent, desk = make("type cats\ntype more cats\ndone Cats", "type dogs\ndone Dogs")
    says(agent, desk, "no, dogs", "cats")
    assert agent.think("write cats") == "Dogs"
    assert [d[1] for d in desk.did if d[0] == "type"] == ["cats", "dogs"]
    news = agent.brain.heard[1][-1][1]
    assert "THE USER SPOKE AGAIN" in news and "no, dogs" in news and "type cats ->" in news
    assert agent.added == ["no, dogs"]


def test_it_does_not_wait_for_a_slow_model():
    started, release = threading.Event(), threading.Event()

    class Slow(Model):
        def lines(self, turns, cancelled):
            self.heard.append(turns)
            if len(self.heard) == 1:
                started.set()
                release.wait(5)         # still thinking about the first request
                self.dropped = cancelled.is_set()
                yield "open mail"
                return
            yield from super().lines(turns, cancelled)

    desk = Desk()
    agent = Agent(desk, desk, desk, Slow("open editor\ndone Editor"))
    out = []
    job = threading.Thread(target=lambda: out.append(agent.think("open the mail")))
    job.start()
    assert started.wait(5) and agent.add("no, the editor")
    job.join(5)
    assert out == ["Editor"] and ("open", "mail.desktop") not in desk.did
    release.set()


def test_words_that_come_with_the_last_step_are_not_lost():
    agent, desk = make("open editor\ndone Opened", "open mail\ndone Both")
    real = desk.open
    desk.open = lambda app, new: (agent.add("and the mail") if app == "ed.desktop" else None, real(app, new))[1]
    assert agent.think("open the editor") == "Both"


def test_after_the_end_it_is_a_new_request():
    agent, _ = make("open editor\ndone ok")
    assert not agent.add("too early")
    agent.think("open the editor")
    assert not agent.add("too late")


def test_stop_still_stops():
    agent, desk = make("type a\ntype b\ndone ok")
    real = desk.type
    desk.type = lambda text: (real(text), agent.add("and more"), agent.stop())
    with pytest.raises(Stopped):
        agent.think("type a")
    assert agent.leftover() == ["and more"] and agent.added == []
    assert not agent.add("after the stop")


def test_a_dropped_drawing_is_not_asked_for_again():
    agent, desk = make("type x\ndone ok", "open mail\ndone Mail")
    says(agent, desk, "forget the drawing, open the mail", "x")
    assert agent.think("draw a house") == "Mail"


class Helper:
    def __init__(self, takes):
        self.takes, self.got = takes, []

    def add(self, text):
        self.got.append(text)
        return self.takes


def conductor(takes, asking=None):
    c = Conductor.__new__(Conductor)
    c.agent, c.requests, c.aliases = Helper(takes), queue.Queue(), {}
    c.asking, c.unrelated, c.early, c.early_jobs, c.say = asking, False, None, [], lambda text: None
    return c


def test_the_conductor_offers_it_to_the_running_request_first():
    c = conductor(True)
    c.sentence("no, the other folder")
    assert c.agent.got == ["no, the other folder"] and c.requests.empty()
    c = conductor(False)
    c.sentence("open the browser")
    assert c.requests.get_nowait()[0] == "open the browser"


@pytest.mark.parametrize("text", ["save this as a routine called mornings", "save this layout as work"])
def test_what_the_planner_cannot_do_waits_for_its_turn(text):
    c = conductor(True)
    c.sentence(text)
    assert not c.agent.got and c.requests.qsize() == 1


def test_requests_keep_their_order():
    c = conductor(True)
    c.requests.put(("first", None, []))
    c.sentence("second one please")
    assert not c.agent.got and c.requests.qsize() == 2


@pytest.mark.parametrize("before, told", [("Write cats.", True), ("write dogs", False)])
def test_a_repeated_request_is_done_again(before, told):
    agent, _ = make("type cats\ndone ok")
    agent.history = [(before, "ok")]
    agent.think("write cats")
    assert ("same thing again" in agent.brain.heard[0][0][1]) is told
