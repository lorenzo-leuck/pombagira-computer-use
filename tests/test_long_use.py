"""Things that only go wrong after a while, and things the mouse must not do."""
import threading

import httpx
import pytest
from test_agent import Desk, fast, make  # noqa: F401

from pombagira import agent as agent_module, config, hands
from pombagira.agent import Refused
from pombagira.brain import Brain, BrainError, Hiccup
from pombagira.commands import Step
from pombagira.draw import BadDrawing, canvas, relative, shape
from pombagira.hands import Blocked, Hands, PreparedDesktop, SealedTokens, TakenOver

NOW = float("inf")


@pytest.fixture(autouse=True)
def no_ocr(monkeypatch):
    monkeypatch.setattr(agent_module, "words_at", lambda *a: [])
    monkeypatch.setattr(agent_module, "find_words", lambda *a: None)


# ---- the person and the mouse

def taking(agent, desk, since):
    real = desk.type
    desk.type = lambda text: (real(text), agent.mouse_taken(since))


def test_simple_commands_work_after_the_person_took_the_mouse():
    agent, desk = make("type hello\ntype more\ndone ok")
    taking(agent, desk, NOW)
    with pytest.raises(TakenOver):
        agent.think("type hello")
    for _ in range(3):
        agent.run_step(Step("editor", open=True))
    assert desk.did.count(("open", "ed.desktop")) == 3


def test_movement_that_began_before_we_touched_anything_does_not_stop_us():
    agent, desk = make("type hello\ntype more\ndone ok")
    taking(agent, desk, 0.0)
    assert agent.think("type hello") == "ok"


def test_moving_the_mouse_while_it_only_thinks_does_not_stop_it():
    agent, desk = make("open editor\ndone ok")
    real = desk.open
    desk.open = lambda *a: (agent.mouse_taken(NOW), real(*a))[1]
    assert agent.think("open the editor") == "ok"


def test_moving_the_mouse_while_it_asks_does_not_refuse():
    agent, desk = make("type hi\nclick Send\ndone Sent")
    desk.focus = "mail.desktop"
    agent.ask = lambda q: (agent.mouse_taken(NOW), True)[1]
    assert agent.think("send hi") == "Sent"


def test_it_waits_for_the_person_to_let_go_of_the_mouse():
    agent, desk = make("type hello\ndone ok")
    desk.busy = 5
    assert agent.think("type hello") == "ok"


# ---- what is really under the mouse

def blocked_desk(agent, desk, label):
    """The mouse model is about to press something called `label`."""
    def point(words, rect):
        from vla_client.screen import ScreenPoint
        desk.under = label
        if desk.before_press:
            found = desk.before_press(ScreenPoint(10, 10))
            if found:
                raise Blocked(found, ScreenPoint(10, 10))
        desk.did.append(("point", words))
    desk.point = point


def test_a_button_called_something_else_still_asks():
    agent, desk = make("mouse Click the blue button\ndone Clicked", "done Clicked", answer=False)
    blocked_desk(agent, desk, "Send message")
    with pytest.raises(Refused):
        agent.think("click the blue button")
    assert agent.questions == ['Click "Send message" in Editor?']
    assert not [d for d in desk.did if d[0] in ("point", "click at")]


def test_after_the_ok_it_presses_exactly_there():
    agent, desk = make("mouse Click the blue button\ndone Clicked", "done Clicked", answer=True)
    blocked_desk(agent, desk, "Delete all")
    agent.think("click the blue button")
    assert [d[0] for d in desk.did if d[0] in ("point", "click at")] == ["click at"]


def test_harmless_targets_do_not_ask_and_risky_ones_ask_once():
    agent, desk = make("mouse Click the blue button\ndone ok", "done ok", answer=True)
    blocked_desk(agent, desk, "Next page")
    agent.think("click it")
    assert agent.questions == []
    agent, desk = make("mouse Click Send\ndone ok", "done ok", answer=True)
    blocked_desk(agent, desk, "Send")
    agent.think("click send")
    assert len(agent.questions) == 1


def test_the_button_is_never_pressed_when_blocked():
    from vla_client.screen import MouseCommand, ScreenPoint
    sent = []

    class Real:
        left_down = False

        def apply(self, command):
            sent.append(command.left_down)
            self.left_down = command.left_down
    h = Hands()
    h.before_press = lambda point: "Delete"
    desktop = PreparedDesktop(Real(), None, h)
    for down in (False, True, True, True, False):
        desktop.apply(MouseCommand(ScreenPoint(1, 1), down, False, 0))
    assert sent == [False] * 5 and h.blocked.label == "Delete"
    h.before_press = lambda point: None
    desktop.apply(MouseCommand(ScreenPoint(1, 1), True, False, 0))
    assert sent[-1] is True


# ---- drawing

def test_shapes():
    circle = shape("circle 500 500 100", Desk.display)
    assert all(98 <= ((x - 500) ** 2 + (y - 400) ** 2) ** 0.5 <= 102 for x, y in circle)
    assert shape("line 0 0 1000 1000", Desk.display)[-1] == (1000, 800)
    assert len(shape("path 100,100 200,200 300,100", Desk.display)) > 20
    for bad in ("circle", "circle a b c", "blob 1 2 3", "circle 500 500 nan", "line 1 2 3", "circle 5 5 0"):
        with pytest.raises(BadDrawing):
            shape(bad, Desk.display)


def test_drawing_needs_a_look_and_is_checked_before_claiming_success():
    agent, desk = make("draw circle 500 500 100\ndone Drawn", "draw circle 500 500 100\ndone Drawn", "done It looks right")
    assert agent.think("draw a circle") == "It looks right"
    assert [d[0] for d in desk.did] == ["stroke"]
    assert agent.brain.heard[-1][-1][2] is not None


def test_drawing_stays_inside_the_window():
    agent, desk = make("look", "draw circle 890 500 100\ndone Drawn", "done No", "done It does not fit")
    agent.think("draw a circle")
    assert not desk.did


# ---- language

def test_an_unclear_sentence_keeps_the_language_of_the_last_one():
    agent, _ = make("done ok", "done ok")
    agent.think("what is on the screen?")
    agent.think("Clovesgimp?")
    assert "LANGUAGE: English" in agent.brain.heard[-1][-1][1]


# ---- losing things

def test_the_permission_survives_a_screen_lock_but_not_a_refusal():
    from test_security import FakeStore
    for locked in (True, False):
        store = FakeStore({"abc": "data"})
        tokens = SealedTokens(locked=lambda: locked, patience=0.3, store=store)
        tokens.replace("abc")
        tokens.clear()
        threading.Event().wait(0.6)   # time.sleep is switched off in these tests
        assert tokens.load() == ("abc" if locked else None)


def brain_with(monkeypatch, *answers):
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    asked = []

    def reply(request):
        asked.append(request)
        answer = answers[len(asked) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer
    brain = Brain(config.DEFAULTS["brain"])
    brain.client = httpx.Client(base_url="http://x/", transport=httpx.MockTransport(reply))
    return brain, asked


GOOD = httpx.Response(200, text='data: {"type":"response.output_text.delta","delta":"done ok"}\n\n')


def test_a_lost_connection_is_tried_again(monkeypatch):
    brain, asked = brain_with(monkeypatch, httpx.ReadTimeout("slow"), httpx.Response(503, text="busy"), GOOD)
    assert list(brain.lines([("user", "x", None)], threading.Event())) == ["done ok"]
    assert len(asked) == 3


def test_a_refused_key_is_not_tried_again(monkeypatch):
    brain, asked = brain_with(monkeypatch, httpx.Response(401, json={"error": {"message": "bad key"}}))
    with pytest.raises(BrainError) as e:
        list(brain.lines([("user", "x", None)], threading.Event()))
    assert not isinstance(e.value, Hiccup) and len(asked) == 1


def test_a_crashed_mouse_model_is_started_again(monkeypatch):
    import io
    started = []
    monkeypatch.setattr(hands, "listener_of", lambda port: 7)          # the fake server owns its port
    monkeypatch.setattr(hands, "owns_socket", lambda pid, inode: True)

    class Process:
        stderr = io.StringIO("serving on x\n")
        dead = None
        pid = 12345

        def poll(self):
            return self.dead
    monkeypatch.setattr(hands.subprocess, "Popen", lambda *a, **k: started.append(Process()) or started[-1])
    server = hands.MouseServer()
    server.ready.set()
    assert server.address()
    started[0].dead = 1
    assert server.address() is None
    server.ensure()
    assert len(started) == 2


def test_a_label_written_once_is_clicked_exactly_there(monkeypatch):
    monkeypatch.setattr(agent_module, "find_words", lambda picture, label, ours: (40, 50) if label == "Next" else None)
    agent, desk = make('click Next\nmouse Click the "Next" button\nclick Other\ndone ok', "done ok")
    agent.think("go on")
    assert [d[0] for d in desk.did] == ["click at", "click at", "point"]
    assert desk.did[0][1].x == 40


def test_reading_labels():
    from PIL import Image, ImageDraw, ImageFont
    from pombagira.target import find_words, words_at
    font = ImageFont.load_default(18)
    for back, ink in (("white", "black"), ("#222222", "#eeeeee")):
        picture = Image.new("RGB", (1200, 700), back)
        draw = ImageDraw.Draw(picture)
        for text, spot in (("Delete all", (60, 80)), ("Next page", (700, 500)), ("Twice", (100, 300)), ("Twice", (900, 300))):
            draw.text(spot, text, ink, font)
        x, y = find_words(picture, "next page")
        assert 700 < x < 800 and 495 < y < 525
        assert find_words(picture, "Twice") is None and find_words(picture, "Banana") is None
        assert find_words(picture, "Twice", lambda x, y: x < 500)[0] > 800
        assert "Delete all" in words_at(picture, 90, 92)


def test_another_shape_beside_the_last_one_needs_no_new_picture():
    agent, desk = make("look", "draw circle 300 500 60\ndone Drawn", "done Drawn",
                       "draw copy right\ndone Beside it", "done")
    agent.think("draw a circle")
    assert agent.think("another one beside it") == "Beside it"
    assert "YOU DREW so far: circle 300 500 60." in agent.brain.heard[3][0][1]
    assert [d[0] for d in desk.did] == ["stroke", "stroke"]


def test_ink_must_follow_the_path():
    from PIL import Image, ImageDraw
    from pombagira.draw import inked, shape
    points = shape("circle 500 500 100", Desk.display)
    blank = Image.new("RGB", (1000, 800), "white")
    drawn, speck = blank.copy(), blank.copy()
    ImageDraw.Draw(drawn).line(points, "#ffff00", 1)
    ImageDraw.Draw(speck).ellipse((596, 396, 600, 404), outline="black")   # what an ellipse tool makes of it
    assert inked(blank, drawn, points) > 0.98
    assert inked(blank, speck, points) < 0.1 and inked(blank, blank, points) == 0


def test_a_speck_is_not_a_circle(monkeypatch):
    agent, desk = make("look", "draw circle 500 500 100\ndone Drawn", "done It did not work", "done It did not work")
    monkeypatch.setattr(agent_module, "inked", lambda *a: 0.04)
    assert agent.think("draw a circle") == "It did not work"
    assert any("NOT there: only 4%" in t[1] for turns in agent.brain.heard for t in turns) and agent.drawn == []


def test_finding_the_canvas():
    from PIL import Image, ImageDraw
    window = Image.new("RGB", (640, 520), "#fafafa")
    draw = ImageDraw.Draw(window)
    draw.rectangle((0, 0, 639, 40), fill="white")       # a title bar of the same colour
    draw.rectangle((72, 100, 471, 379), fill="white")
    draw.ellipse((150, 150, 350, 350), outline="black", width=6)
    box = canvas(window)
    assert all(abs(a - b) <= 4 for a, b in zip(box, (72, 100, 472, 380)))


def test_places_that_depend_on_earlier_strokes():
    d, circle = Desk.display, shape("circle 300 500 50", Desk.display)
    xs = [x for x, _ in relative("copy right", [circle], None, d)]
    assert min(xs) > 350 and max(xs) - min(xs) == 100
    line = relative("line under all", [circle, relative("copy right", [circle], None, d)], None, d)
    assert line[0][0] == 250 and line[-1][0] == max(xs) and line[0][1] > 450
    box = relative("rectangle around all", [circle], None, d)
    assert min(x for x, _ in box) < 250 and max(y for _, y in box) > 450
    with pytest.raises(BadDrawing, match="no room"):
        relative("copy right", [circle], (200, 200, 400, 600), d)
    with pytest.raises(BadDrawing, match="nothing was drawn"):
        relative("copy right", [], None, d)
    assert relative("circle 1 2 3", [circle], None, d) is None


def test_shape_tools_are_not_for_drawing():
    agent, desk = make("look", "click Ellipse\ndraw circle 500 500 100\ndone ok", "click Brush\nmouse Click the red color square\ndraw circle 500 500 100\ndone ok", "done ok")
    assert agent.think("draw a circle") == "ok"
    assert [d[0] for d in desk.did].count("stroke") == 1


def test_undo_forgets_the_last_shape():
    agent, desk = make("look", "draw circle 300 500 60\ndraw circle 500 500 60\ndone ok", "done ok", "key ctrl+z\ndone Undone")
    agent.think("draw two circles")
    assert "circle 300 500 60; circle 500 500 60. Together they cover X 240 to 560" in agent.drawing()
    agent.think("undo that")
    assert [a for a, _ in agent.drawn] == ["circle 300 500 60"]


def test_finding_a_color():
    from PIL import Image, ImageDraw
    from pombagira.draw import swatch
    window = Image.new("RGB", (1200, 800), "#fafafa")
    draw = ImageDraw.Draw(window)
    for i, c in enumerate(("black", "gray", "red", "#800000", "blue")):
        draw.rectangle((300 + 26 * i, 700, 325 + 26 * i, 725), fill=c)
    draw.polygon([(600, 700), (640, 700), (620, 725)], fill="red")
    draw.rectangle((100, 100, 150, 150), fill="red")     # part of the drawing
    sheet = (80, 80, 500, 400)
    x, y = swatch(window, "Click the red color square in the palette", sheet)
    assert 354 < x < 376 and 702 < y < 724
    assert swatch(window, "Click the red button", sheet) is None
    assert swatch(window, "Click the green color", sheet) is None


def test_a_dialog_does_not_end_everything(monkeypatch):
    from pombagira.bridge import Bridge
    agent, desk = make("key esc\ndone Closed")
    plain = desk.context
    desk.focus = None
    bridge = Bridge.__new__(Bridge)
    bridge._call = lambda *a, **k: plain()
    monkeypatch.setattr(agent.bridge, "context", lambda: Bridge.context(bridge))
    agent.think("close that dialog")
    assert desk.did == [("focus", 0), ("press", "esc")]


def test_the_inside_of_a_circle_is_not_the_canvas():
    from PIL import Image, ImageDraw
    window = Image.new("RGB", (1200, 600), "#f6f5f4")
    draw = ImageDraw.Draw(window)
    draw.rectangle((100, 40, 1199, 599), fill="white")      # reaches the window's edge
    draw.ellipse((400, 100, 800, 500), outline="red", width=5)
    assert canvas(window) == (100, 40, 1200, 600)


def test_a_point_outside_the_picture_has_no_words():
    from PIL import Image
    from pombagira.target import words_at
    assert words_at(Image.new("RGB", (400, 300), "white"), 200, -50) == []
    assert words_at(Image.new("RGB", (400, 300), "white"), 900, 100) == []


def test_a_local_planner_costs_nothing_and_gets_its_own_fields(monkeypatch):
    from pombagira import brain, config
    monkeypatch.setenv("POMBA_BRAIN", '{"api": "chat", "base_url": "http://127.0.0.1:8080/v1", "model": "local", '
                       '"tier": "", "key_env": "", "extra": {"chat_template_kwargs": {"enable_thinking": false}}}')
    planner = brain.Brain(config.load()["brain"])
    assert planner.available
    planner.usage.add("local", "", 1000, 0, 50)
    assert planner.usage.dollars == 0 and planner.usage.priced
    _path, body = planner._chat([("user", "hi", None)])
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and "service_tier" not in body
