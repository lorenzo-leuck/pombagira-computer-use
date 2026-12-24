"""The request loop with a pretend desktop and a pretend model."""
import threading

import pytest
from PIL import Image
from vla_protocol import Rect

from pombagira import agent as agent_module
from pombagira.agent import Agent, GaveUp, Refused, Stopped, language
from pombagira.hands import HandsError
from pombagira.brain import BrainError, Usage, parse_line

EDITOR = {"id": "ed.desktop", "name": "Editor", "categories": ["TextEditor"], "dock": 0, "usage": 0, "keywords": []}
MAIL = {"id": "mail.desktop", "name": "Mail", "categories": ["Network", "Email"], "dock": 1, "usage": 1, "keywords": []}


class Desk:
    """Stands in for the bridge, the hands and the eyes, and remembers what was done."""

    def __init__(self):
        self.did, self.focus, self.session, self.picture = [], "ed.desktop", None, 0

    def context(self):
        windows = [{"id": n, "app": a["id"], "title": a["name"], "pid": n, "focused": a["id"] == self.focus, "minimized": False,
                    "rect": {"x": 0, "y": 0, "w": 900, "h": 700}} for n, a in enumerate((EDITOR, MAIL))]
        return {"apps": [EDITOR, MAIL], "windows": windows, "monitors": [{"x": 0, "y": 0}], "current": 0, "defaults": {}}

    def show_folder(self, uri):
        self.did.append(("folder", uri))

    def open(self, app, new):
        self.did.append(("open", app))
        self.focus = app
        return {"window": 1, "reused": True}

    def place(self, *a):
        self.did.append(("place", a[1]))

    def act(self, window, action):
        self.did.append((action, window))

    def clip(self, rect):
        return Rect(rect["x"], rect["y"], rect["w"], rect["h"])

    def image(self, rect=None):
        self.picture += 1
        return Image.new("RGB", (480, 270), (self.picture * 40 % 255, 0, 0))

    def press(self, what):
        self.did.append(("press", what))

    def type(self, text):
        self.did.append(("type", text))

    def point(self, text, rect):
        self.did.append(("point", text))

    def stop(self):
        self.did.append(("stop",))

    busy = 0

    def person_busy(self):
        self.busy -= 1
        return self.busy >= 0

    display = Rect(0, 0, 1000, 800)

    def stroke(self, points):
        self.did.append(("stroke", len(points)))

    def move_to(self, x, y):
        self.did.append(("move", x, y))

    def click_at(self, point):
        self.did.append(("click at", point))

    def at(self, window, x, y):
        return self.under, False

    under = ""

    def controls(self, window):
        return []

    def dialog(self, window):
        return None


class Model:
    """Replies with the given texts, one per turn."""

    def __init__(self, *replies):
        self.replies, self.heard, self.usage, self.settings = list(replies), [], Usage(), {"max_turns": 6}

    choice = "none"       # the answer to the second chance

    def once(self, system, text, cancelled):
        self.offers = [*getattr(self, "offers", []), text]
        return self.choice

    def lines(self, turns, cancelled):
        self.heard.append(turns)
        if not self.replies and "the picture shows the real result" in turns[-1][1]:
            # The check before done that every step which touched the screen gets: the same done again.
            self.proofs = getattr(self, "proofs", 0) + 1
            yield next(l for l in reversed(self.last.split("\n")) if l.startswith("done"))
            return
        self.last = self.replies.pop(0)
        yield from self.last.split("\n")


def make(*replies, answer=False):
    desk, questions = Desk(), []
    a = Agent(desk, desk, desk, Model(*replies), ask=lambda q: questions.append(q) or answer)
    a.questions = questions
    return a, desk


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(agent_module.time, "sleep", lambda s: None)
    monkeypatch.setattr(agent_module, "find_words", lambda *a: None)


def test_runs_each_line_and_closes():
    a, desk = make("open editor\nkey ctrl+n\ntype oi, Joãozinho\ndone Pronto")
    assert a.think("write oi") == "Pronto"
    assert desk.did == [("open", "ed.desktop"), ("press", "ctrl+n"), ("type", "oi, Joãozinho")]


def test_refusing_ends_the_request_without_another_try():
    a, desk = make("open mail\nclick Send\ndone Sent", "mouse Click the paper plane\ndone Sent")
    with pytest.raises(Refused):
        a.think("send it")
    assert a.questions == ["Click Send in Mail?"]
    assert not [d for d in desk.did if d[0] == "point"]
    assert len(a.brain.heard) == 1


def test_allowed_actions_run():
    a, desk = make("open mail\nclick Send\ndone Sent", answer=True)
    assert a.think("send it") == "Sent"
    assert ("point", 'Click "Send"') in desk.did


def test_long_text_needs_a_look_first():
    made_up = "type " + "The weekend will be lovely. " * 5
    a, desk = make(made_up + "\ndone Written", "look", "type Saturday 31 degrees\ndone Written")
    assert a.think("write a summary") == "Written"
    assert [d for d in desk.did if d[0] == "type"] == [("type", "Saturday 31 degrees")]


def test_dictated_long_text_passes_the_second_time():
    long = "type " + "dictated words " * 8
    a, desk = make(long, long + "\ndone ok")
    a.think("write dictated words")
    assert len([d for d in desk.did if d[0] == "type"]) == 1


def test_a_failed_line_drops_the_rest():
    a, desk = make("open nonexistent thing\ntype hello\ndone ok", "done I have no such app")
    assert a.think("open it") == "I have no such app"
    assert desk.did == []
    assert "FAILED" in a.brain.heard[1][-1][1]


def test_only_the_newest_picture_is_sent():
    a, _ = make("look", "look", "done ok")
    a.think("read")
    assert [t[2] is not None for t in a.brain.heard[2]] == [False, False, False, False, True]


def test_giving_up_without_trying_is_sent_back_once():
    a, _ = make("done I cannot", "look", "done There is no photo")
    assert a.think("drag the photo") == "There is no photo"


def test_plain_questions_are_answered_at_once():
    a, _ = make("done Four")
    assert a.think("what is two plus two?") == "Four"


def test_no_claim_of_success_after_a_failure_without_looking():
    a, desk = make("open editor\nmouse Drag a onto b\ndone Moved", "key ctrl+x\ndone Moved", "done It did not move")

    def broken(text, rect):
        raise HandsError("timed out")
    desk.point = broken
    assert a.think("drag a onto b") == "It did not move"
    assert a.brain.heard[2][-1][2] is not None   # the picture was sent before the last answer


def test_stop_ends_it_between_lines():
    a, desk = make("key a\nkey b\ndone ok")
    press = desk.press
    desk.press = lambda k: (press(k), a.cancelled.set())
    with pytest.raises(Stopped):
        a.think("x")
    assert desk.did == [("press", "a")]


def test_gives_up_after_the_limit():
    a, _ = make(*["look"] * 6)
    with pytest.raises(GaveUp):
        a.think("loop")


def test_one_app_never_opens_twice_at_once():
    a, desk = make()
    running, most = [0], [0]
    real = desk.open

    def slow(app, new):
        running[0] += 1
        most[0] = max(most[0], running[0])
        threading.Event().wait(0.02)
        running[0] -= 1
        return real(app, new)

    desk.open = slow
    from pombagira.commands import Step
    threads = [threading.Thread(target=a.run_step, args=(Step("editor", open=True),)) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert most[0] == 1


@pytest.mark.parametrize("line, want", [
    ("type a\\nb", ("type", "a\nb")), ("  look", ("look", "")), ("", None), ("```", None),
    ("place text editor left", ("place", "text editor left")), ("Done: ok", ("done", "ok")),
])
def test_parse_line(line, want):
    assert parse_line(line) == want


@pytest.mark.parametrize("line", ["I will open the app", "rm -rf /", "open", "type"])
def test_parse_line_refuses(line):
    with pytest.raises(BrainError):
        parse_line(line)


@pytest.mark.parametrize("text, pt", [
    ("Write a short summary in the text file.", False), ("Escreve um resumo curto no arquivo de texto", True),
    ("Search for the weather in Recife", False), ("arrasta a foto beach para a pasta Trip", True), ("Drag a photo to Trip", False),
    ("Pesquisa a previsão do tempo de amanhã. Na verdade, do fim de semana.", True),
])
def test_language(text, pt):
    assert language(text).startswith("Portuguese") is pt


def test_a_misheard_name_leads_to_the_folder_of_the_other_one(monkeypatch):
    monkeypatch.setattr(agent_module, "find", lambda words, limit=8: ["~/Pictures/Trip/"] if words == "trip" else [])
    a, _ = make()
    a.request = "Arrasta a fotobit para pasta trip"
    assert "folder ~/Pictures and then look" in a.locate("fotobit")


def test_done_after_touching_the_screen_looks_first():
    a, desk = make("open editor\ntype oi\ndone Pronto")
    assert a.think("write oi") == "Pronto"
    assert a.brain.proofs == 1          # one look at the result before saying it is done


def test_a_question_needs_no_look():
    a, desk = make("done Editor and Mail are open")
    assert a.think("what is open?") == "Editor and Mail are open"
    assert getattr(a.brain, "proofs", 0) == 0


def test_a_question_answered_in_plain_words_is_the_answer():
    a, desk = make("The second paragraph says the protest was peaceful.")
    assert a.think("what does the second paragraph say?") == "The second paragraph says the protest was peaceful."


def test_plain_words_for_a_task_are_still_refused():
    a, desk = make("I will open the editor for you now.", "open editor\ndone OK")
    assert a.think("open the editor") == "OK"
    assert "every line starts with a command" in a.brain.heard[1][-1][1].lower()


def test_the_model_can_place_an_app_on_a_numbered_screen():
    a, desk = make()
    two = lambda: {**Desk.context(desk), "monitors": [{"x": 1920, "y": 0}, {"x": 0, "y": 0}]}
    desk.context = two
    placed = []
    desk.place = lambda window, slot, monitor: placed.append((slot, monitor))
    assert "on screen 1" in a.do_app("place", "mail left screen 1")
    assert "on screen 2" in a.do_app("place", "mail screen 2")
    assert placed == [("left", 1), ("keep", 0)]       # screen 1 is the one on the left
    with pytest.raises(BrainError):
        a.do_app("place", "mail")


def test_a_file_opens_in_its_usual_app_but_never_a_program(tmp_path, monkeypatch):
    from pombagira import system
    a, desk = make()
    home = tmp_path
    monkeypatch.setattr(system, "inside_home", lambda arg, home=home: home / arg.removeprefix("~/"))
    opened = []
    monkeypatch.setattr(system, "open_with_default", lambda path: opened.append(path.name))
    (home / "casa.png").write_bytes(b"png")
    (home / "run.sh").write_text("echo hi")
    (home / "tool").write_text("x")
    (home / "tool").chmod(0o755)
    shown = {"id": 9, "app": "loupe.desktop", "title": "casa.png", "pid": 9, "focused": True, "minimized": False,
             "rect": {"x": 0, "y": 0, "w": 900, "h": 700}}
    plain = desk.context
    desk.context = lambda: {**plain(), "windows": plain()["windows"] + ([shown] if opened else [])}
    assert a.do("open", "~/casa.png") == "opened casa.png in casa.png"
    for name in ("run.sh", "tool"):
        with pytest.raises(HandsError, match="never opened"):
            a.do("open", f"~/{name}")
    assert opened == ["casa.png"]
    with pytest.raises(HandsError, match="no file"):
        a.do("open", "~/nothing.png")


def test_minimize_all_hides_every_window():
    a, desk = make()
    assert a.do("minimize", "all") == "minimized 2 windows"
    assert [d for d in desk.did if d[0] == "minimize"] == [("minimize", 0), ("minimize", 1)]


def test_back_brings_the_browser_forward_before_the_keys():
    a, desk = make()
    browser = {"id": 7, "app": "web.desktop", "title": "Article - Browser", "pid": 7, "focused": False,
               "minimized": False, "rect": {"x": 0, "y": 0, "w": 900, "h": 700}}
    web = {"id": "web.desktop", "name": "Browser", "categories": ["WebBrowser"], "dock": 2, "usage": 2, "keywords": []}
    plain = desk.context
    desk.context = lambda: {**plain(), "apps": plain()["apps"] + [web], "defaults": {"browser": "web.desktop"},
                            "windows": plain()["windows"] + [browser]}
    desk.press = lambda combo: (desk.did.append(("press", combo)), browser.update(title="Results - Browser"))
    assert a.browse("back") == "Results - Browser"
    assert desk.did == [("open", "web.desktop"), ("press", "alt+left")]


def test_enter_after_point_is_refused_because_it_presses_the_focus_not_the_mouse():
    a, desk = make()
    a.pointed = True
    assert a.do("key", "enter").startswith("NOT DONE")
    assert ("press", "enter") not in desk.did


def test_a_drawing_request_that_drew_nothing_is_sent_back_once():
    a, desk = make("look", "done Não achei a tela", "done Não consegui desenhar")
    assert a.think("desenha uma casa") == "Não consegui desenhar"
    assert any("nothing is drawn yet" in text for turns in a.brain.heard for _, text, *_ in turns)


def test_saving_the_drawing_is_not_a_drawing_request():
    a, desk = make("done Não há janela de pintura", "done Não há janela de pintura")
    assert a.think("salva esse desenho") == "Não há janela de pintura"
    assert not any("nothing is drawn yet" in text for turns in a.brain.heard for _, text, *_ in turns)
