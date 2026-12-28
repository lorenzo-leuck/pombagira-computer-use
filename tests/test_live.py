"""Requests that wait: when they are chosen, what runs when it happens, and what never does."""
import threading

import pytest

from pombagira import agent as agent_module
from pombagira import live
from pombagira.agent import Agent, GaveUp
from pombagira.brain import parse_line
from pombagira.live import CHECK, GLUED, JUDGE, NEEDS, NOT_YET, PLAN, Live, compared, shortened, verdict, written
from test_agent import Desk, Model

REQUEST = "when the report is ready, press Open"


def button(n, name, state="", kind="button"):
    return [n, kind, name, state, []]


def row(*parts, seen=True):
    return [seen, [p if isinstance(p, list) else [0, "", p, "", []] for p in parts]]


class Page(Desk):
    """A window whose text changes: every read() shows the next page, and the last one stays."""

    def __init__(self, *pages):
        super().__init__()
        self.pages, self.reads, self.answers = list(pages), 0, True

    def page(self, window, again=False, mark=None):
        now = self.pages[0]
        if len(self.pages) > 1 and self.watching():
            now = self.pages.pop(0)
        if mark == str(now):
            return None
        return {"mark": str(now), "lines": now}

    watching = staticmethod(lambda: False)

    def push(self, number):
        self.did.append(("push", number))
        if self.answers:
            self.pages = [[*self.pages[0], row(f"done {number}")]]

    def value(self, number):
        return self.did[-1][1]


class Planner(Model):
    """The planner, and the small questions beside it."""

    def __init__(self, *replies, needs="live", judge=lambda text: "nothing => no", plan=lambda text: "fine => ok"):
        super().__init__(*replies)
        self.plan, self.needs, self.judge, self.asked, self.settings = plan, needs, judge, [], {"max_turns": 6, "effort": "none"}
        self.efforts = []

    def once(self, system, text, cancelled, image=None):
        self.asked.append((system, text))
        return self.needs if system == NEEDS else self.judge(text) if system == JUDGE else self.plan(text) if system == PLAN else "none"

    def lines(self, turns, cancelled, effort=None, more=""):
        self.heard.append(turns)
        self.rules = [*getattr(self, "rules", []), more]
        self.efforts.append(effort)
        yield from self.replies.pop(0).split("\n")


WAITING = [row("Report", "being written"), row(button(3, "Open")), row(button(4, "Delete all"))]
READY = [row("Report", "ready"), row(button(3, "Open")), row(button(4, "Delete all"))]
is_ready = lambda text: "Report ready => yes" if "NEW: Report | ready" in text else "still being written => no"


def make(pages, *replies, **how):
    desk, questions = Page(*pages), []
    if how.get("needs") != "now":
        replies = ("key ctrl+n\ndone OK", *replies)       # what the ordinary planner wrote meanwhile: none of it may run
    a = Agent(desk, desk, desk, Planner(*replies, **how), ask=lambda q: questions.append(q) or True)
    desk.watching = lambda: a.watching
    a.questions = questions
    return a, desk


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(agent_module.time, "sleep", lambda s: None)
    monkeypatch.setattr(agent_module, "find_words", lambda *a: None)
    monkeypatch.setattr(live, "GLANCE", 0.001)


def pushes(desk):
    return [d[1] for d in desk.did if d[0] == "push"]


def test_the_prepared_step_runs_when_it_happens_and_not_before():
    a, desk = make([WAITING, WAITING, READY], "note open it when ready\nwatch the Report says ready\nclick 3", "done Opened", judge=is_ready)
    assert a.think(REQUEST) == "Opened"
    assert pushes(desk) == [3]
    assert len([1 for system, _ in a.brain.asked if system == JUDGE]) == 2      # a yes is asked twice, and nothing while nothing changes


def test_an_ordinary_request_with_a_waiting_word_goes_the_ordinary_way():
    a, desk = make([WAITING], "key ctrl+n\ndone OK", "done OK", needs="now")
    assert a.think("when you open the editor, press ctrl+n") == "OK"
    assert ("press", "ctrl+n") in desk.did
    assert set(a.brain.rules) == {""} and set(a.brain.efforts) == {None}


def test_a_request_without_a_waiting_word_asks_nothing_extra():
    a, _ = make([WAITING], "key ctrl+n\ndone OK", "done OK", needs="now")
    a.think("press ctrl+n")
    assert a.brain.asked == [] and a.deciding is None


def test_nothing_of_the_ordinary_reply_runs_when_the_request_has_to_wait():
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3", "done Opened", judge=is_ready)
    assert a.think(REQUEST) == "Opened"
    assert ("press", "ctrl+n") not in desk.did


def test_something_else_goes_back_to_the_planner_without_the_prepared_step():
    failed = [row("Report", "failed"), row(button(3, "Open"))]
    a, desk = make([WAITING, failed], "watch the Report says ready\nclick 3", "done NOT OK: it failed", "done NOT OK: it failed",
                   "done NOT OK: it failed", judge=lambda text: "the report failed => look")
    assert a.think(REQUEST) == "It failed"
    assert pushes(desk) == []


def test_not_yet_is_sent_back():
    a, desk = make([WAITING, READY], "done It is not ready yet", "watch the Report says ready\nclick 3", "done Opened", judge=is_ready)
    assert a.think(REQUEST) == "Opened"
    assert NOT_YET in a.brain.heard[-2][-1][1]


def test_done_right_after_a_step_is_checked_with_the_new_text():
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3\ndone Opened", "done Opened", judge=is_ready)
    assert a.think(REQUEST) == "Opened"
    assert CHECK in a.brain.heard[-1][-1][1] and "done 3" in a.brain.heard[-1][-1][1]


def test_a_button_that_confirmed_nothing_is_never_pressed_twice():
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3", "click 3", "done No confirmation", judge=is_ready)
    desk.answers = False
    assert a.think(REQUEST) == "No confirmation"
    assert pushes(desk) == [3]


def test_a_number_that_is_not_there_is_never_clicked():
    a, desk = make([WAITING, READY], "click 9", "fill 3 Ana", "watch the Report says ready\nclick 3", "done Opened", judge=is_ready)
    assert a.think(REQUEST) == "Opened"
    assert pushes(desk) == [3] and not [d for d in desk.did if d[0] in ("point", "type")]


def test_a_risky_button_still_asks_the_person():
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 4", "done Deleted", judge=is_ready)
    a.think(REQUEST)
    assert a.questions == ["Click Delete all in Editor?"]


def test_a_screen_that_never_changes_gives_the_planner_the_word_again(monkeypatch):
    monkeypatch.setattr(live, "REMIND", (0.02, 0.05))
    a, desk = make([WAITING], "watch the Report says ready", "watch the Report says ready", "done NOT OK: x", "done NOT OK: x", "done NOT OK: x")
    a.think(REQUEST)
    assert "Is this the place where it will show" in a.brain.heard[2][-1][1]


def test_watching_ends_after_an_hour(monkeypatch):
    monkeypatch.setattr(live, "WATCHING", 0)
    a, _ = make([WAITING], "watch the Report says ready")
    with pytest.raises(GaveUp):
        a.think(REQUEST)


def test_the_person_can_speak_while_it_watches():
    a, desk = make([WAITING], "watch the Report says ready\nclick 3", "done OK, I stopped")
    threading.Timer(0.3, lambda: a.add("forget it")).start()
    assert a.think(REQUEST) == "OK, I stopped"
    assert "forget it" in a.brain.heard[-1][-1][1] and pushes(desk) == []


def test_only_notes_and_named_steps_are_kept_between_turns():
    a, _ = make([WAITING, READY], "note the owner is Ana Lima\nwatch the Report says ready\nclick 3", "key ctrl+l", "done Opened", judge=is_ready)
    a.think(REQUEST)
    [(role, text, _)] = a.brain.heard[-1]
    assert text.count("SCREEN TEXT of") == 1 and "- the owner is Ana Lima" in text and 'click 3 "Open" -> clicked' in text
    assert a.brain.rules[-1] == live.RULES and a.brain.efforts[-1] == "low"


def test_a_button_that_did_something_can_be_pressed_again():
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3", "click 3", "done Opened twice", judge=is_ready)
    a.think(REQUEST)
    assert pushes(desk) == [3, 3]


def test_two_commands_glued_into_one_line_are_two():
    assert GLUED.split("note until it ends.watch the row ends", maxsplit=1) == ["note until it ends.", "watch the row ends"]
    assert GLUED.split('watch the row "x" is free.click 12', maxsplit=1)[1] == "click 12"
    assert GLUED.split('watch the row "Front row" says available', maxsplit=1) == ['watch the row "Front row" says available']


def test_a_thought_is_kept_as_a_note():
    assert Live.parse("The page shows two rows.") == ("note", "The page shows two rows.")
    assert Live.parse("\\watch the row") == ("watch", "the row")
    assert Live.parse("key ctrl+l") == parse_line("key ctrl+l")


def test_verdicts():
    assert verdict("report.pdf is complete => yes") == ("yes", "report.pdf is complete")
    assert verdict("only photos.zip => no")[0] == "no" and verdict("refused => look")[0] == "look"
    assert verdict("yes")[0] == "no"            # without the words that decide it, it does not count
    assert verdict("a => b => yes")[0] == "yes"


def test_numbers_are_compared_here():
    assert "5.16 is below 5.2" in compared("the dollar is below 5.20", "Dollar | 5.16")
    assert "5.21 is above 5.2" in compared("the dollar is below 5.20", "Dollar | 5.21")
    assert compared("Ana answers", "Ana: at 8") == ""


def test_long_pages_keep_what_is_in_sight_and_what_the_request_names():
    lines = [row(f"row {n} filler text to make it long") for n in range(30)]
    lines += [row(f"hidden {n} filler text to make it long", seen=False) for n in range(300)] + [row("Friday swimming", button(7, "Sign up"), seen=False)]
    text = shortened(lines, "sign Julia up for the swimming on Friday", 3000)
    assert "row 29" in text and "~ Friday swimming | [7 button Sign up]" in text and "more lines are left out" in text and len(text) < 3200


def test_choices_stand_with_their_list():
    assert written(row([5, "list", "Level = Choose", "", ["Choose", "Beginner"]])) == "[5 list Level = Choose; choices: Choose, Beginner]"


def test_a_note_that_says_the_same_replaces_the_older_one():
    a, _ = make([WAITING], "done OK")
    mode = Live(a, REQUEST, "REQUEST", "English")
    mode.remember("Buy 100 shares only above 28.90, limit 29.12. The old order TM-1 has to be cancelled")
    mode.remember("Rosa Lima is on duty until six")
    mode.remember("Buy 100 shares only above 28.90, limit 29.12. The old order TM-1 is cancelled now")
    assert mode.notes == ["Rosa Lima is on duty until six", "Buy 100 shares only above 28.90, limit 29.12. The old order TM-1 is cancelled now"]


def test_a_step_is_kept_with_what_the_screen_said_after_it():
    a, _ = make([WAITING], "done OK")
    mode = Live(a, "open the report", "REQUEST", "English")
    mode.steps = ['click 3 "Open" -> clicked']
    assert mode.outcome("+ Clock 10:01\n+ Report | open now\n- Report | ready") == " | then: Clock 10:01 / Report | open now"


def test_a_wrong_plan_goes_back_to_the_planner_while_it_waits():
    seen = []

    def plan(text):
        seen.append(text)
        return "Open belongs to the Letter => wrong" if "the Report says ready" in text else "right => ok"
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3", "watch the Report is ready\nclick 3", "done Opened",
                   judge=is_ready, plan=plan)
    desk.watching = lambda: a.watching and "the Report is ready" in seen[-1] if seen else False
    a.think(REQUEST)
    assert 'STEP: press "Open"' in seen[0] and "the plan may be wrong: Open belongs to the Letter" in a.brain.heard[1 + 1][0][1]
    assert pushes(desk) == [3]


def test_the_same_plan_is_not_refused_twice():
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3", "watch the Report says ready\nclick 3", "done Opened",
                   judge=is_ready, plan=lambda text: "odd => wrong")
    desk.watching = lambda: a.watching and len(a.brain.heard) > 2
    a.think(REQUEST)
    assert pushes(desk) == [3] and sum(system == PLAN for system, _ in a.brain.asked) == 2      # both for the first time


def test_a_clock_in_another_time_zone_is_converted():
    page = "Sat, Aug 22, 2026 · PT\n18:58:23 | UTC | Search"
    assert "18:58:23 UTC is 11:58:23 (11:58 AM) PT" in live.clocks("by our check-in at 12:00:00 p.m. Pacific", page)
    assert live.clocks("by noon", page) == "" and live.clocks("by noon Pacific", "11:58:23 PT") == ""
    assert "03:30:00 PM" not in live.clocks("before 5 pm ET", "3:30 PM PT") and "18:30:00 (06:30 PM) ET" in live.clocks("before 5 pm ET", "3:30 PM PT")


def test_a_button_that_wakes_up_after_a_change_is_pressed():
    asleep = [row(button(3, "Night (off)")), row(button(4, "Save", "disabled"))]
    awake = [row(button(3, "Night (on)")), row(button(4, "Save"))]
    a, desk = make([asleep], "click 3\nclick 4", "done Saved")
    push = desk.push
    desk.push = lambda n: (push(n), setattr(desk, "pages", [awake] if n == 3 else [[*awake, row("Saved")]]))
    a.think(REQUEST)
    assert pushes(desk) == [3, 4]


def test_the_words_on_a_button_count_more_than_the_label_beside_it(monkeypatch):
    monkeypatch.setattr(live, "words_on", lambda crop: {40: "BUY", 60: "LMT"}[crop.width])
    lines = [row(button(3, "Action SELL", "on", "switch"), button(4, "SELL", "off", "switch")), row(button(5, "Order Type"))]
    a, desk = make([lines], "done OK")
    desk.boxes = lambda window, numbers: {3: (100, 100, 140, 120), 5: (100, 200, 160, 220)}
    mode = Live(a, REQUEST, "REQUEST", "English")
    mode.uncover(desk.context()["windows"][0], [3, 5], lines)
    assert [part[2] for line in lines for part in line[1]] == ["Action = BUY", "SELL", "Order Type = LMT"]


def test_a_confirmation_that_never_comes_ends_the_wait_soon(monkeypatch):
    monkeypatch.setattr(live, "CONFIRM", 0.05)
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3", "watch a confirmation is shown", "done Opened, the screen shows no confirmation",
                   judge=is_ready)
    assert "no confirmation" in a.think(REQUEST)
    assert "nothing came" in a.brain.heard[-1][0][1] and pushes(desk) == [3]


def test_a_button_that_does_something_else_meanwhile_goes_back_to_the_planner():
    page = lambda door, cue: [row("Door", door), row(button(2, "Go"), cue)]
    a, desk = make([page("closed", "S18 Rain"), page("closed", "S17 Wind")], "watch the Door opens\nclick 2", "done NOT OK: somebody changed it",
                   "done Somebody changed it", judge=lambda text: "closed => no")
    a.think(REQUEST)
    assert 'changed from "Go | S18 Rain" to "Go | S17 Wind"' in a.brain.heard[2][0][1] and pushes(desk) == []


def test_a_price_beside_a_prepared_button_may_change():
    a, _ = make([WAITING], "done OK")
    mode = Live(a, REQUEST, "REQUEST", "English")
    says = lambda *parts: mode.beside(2, [row(button(2, "Go"), *parts)])
    assert says("28.85", "12MB") == says("29.04", "13MB") and says("S18") != says("S17") and says("TM-1") != says("TM-2")


def test_when_the_two_judgements_disagree_the_planner_decides():
    answers = iter(["the Report is ready => yes", "it is the wrong report => no"])
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3", "done It was another report", judge=lambda text: next(answers))
    a.think(REQUEST)
    assert "something else happened" in a.brain.heard[2][0][1] and pushes(desk) == []


def test_paying_is_checked_before_it_is_pressed():
    page = [row("Order", "Saturday"), row(button(6, "Delete all"))]
    a, desk = make([page], "click 6", "click 6", "done Deleted", plan=lambda text: "the order is for Saturday => wrong")
    a.think("when it is time, delete Sunday")
    assert "it may be wrong: the order is for Saturday" in a.brain.heard[2][0][1] and pushes(desk) == [6]


def test_a_number_that_comes_up_later_is_never_pressed():
    later = [*READY, row(button(9, "Delete the message of Ana"))]
    a, desk = make([WAITING, later], "watch the Report says ready\nclick 9", "watch the Report says ready", "done It is ready", judge=is_ready)
    a.think(REQUEST)
    assert "there is no control 9" in a.brain.heard[2][0][1] and pushes(desk) == []


def test_a_prepared_step_waits_for_its_check():
    slow = threading.Event()
    a, desk = make([WAITING, READY], "watch the Report says ready\nclick 3", "done Somebody else has to open it", judge=lambda text: (slow.set(), is_ready(text))[1],
                   plan=lambda text: (slow.wait(2), "Open belongs to the Letter => wrong")[1])
    a.think(REQUEST)
    assert "IT HAPPENED" in a.brain.heard[2][0][1] and "not done, it may be wrong" in a.brain.heard[2][0][1] and pushes(desk) == []


def test_a_changed_button_names_the_step_that_had_put_it_right():
    page = lambda cue: [row("Door", "closed"), row(button(2, "Go"), cue), row(button(5, "Next is S18"))]
    a, desk = make([page("S17 Wind")], "click 5", "watch the Door opens\nclick 2", "done NOT OK: somebody changed it", "done Somebody changed it",
                   judge=lambda text: "closed => no")
    desk.push = lambda n: (desk.did.append(("push", n)), setattr(desk, "pages", [page("S18 Rain"), page("S18 Rain"), page("S17 Wind")]))
    a.think(REQUEST)
    assert 'it said the first after your step click 5 "Next is S18"' in a.brain.heard[3][0][1] and pushes(desk) == [5]
