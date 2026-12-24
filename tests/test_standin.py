"""The session Pombagira was installed in, where GNOME does not have our extension yet. GNOME Shell is a stand-in here."""
import json
import os
import threading
import time
from types import SimpleNamespace

import pytest
from jeepney.low_level import HeaderFields

from pombagira import bridge as bridges
from pombagira import config, standin
from pombagira.bridge import BridgeError, BridgeMissing, BridgeOld, NotAllowed
from pombagira.conductor import ALLOW, REFUSE
from pombagira.helper import Helper
from pombagira.standin import StandIn, app_of, spot

APPS = {i: {"id": i, "name": n, "wm_class": c} for i, n, c in (
    ("org.gnome.TextEditor.desktop", "Text Editor", ""), ("firefox_firefox.desktop", "Firefox", "firefox"),
    ("code.desktop", "Visual Studio Code", "Code"), ("gnome-disks.desktop", "Disks", ""), ("my-tool.desktop", "My Tool", ""))}
AREA = (1600, 32, 1000, 800)


def window(number=1, name="", instance="", gtk="", sandbox="", **more):
    return {"id": number, "title": "t", "pid": 9, "wm_class": name, "wm_class_instance": instance, "gtk_application_id": gtk,
            "sandboxed_app_id": sandbox, "monitor_index": 0, "has_focus": False, "is_minimized": False, "is_skip_taskbar": False,
            "is_hidden": False, "has_been_shown": True, "frame_rect": {"x": 1, "y": 2, "width": 300, "height": 200}} | more


@pytest.mark.parametrize("found, app", [
    (window(gtk="org.gnome.TextEditor"), "org.gnome.TextEditor.desktop"),
    (window(sandbox="org.gnome.TextEditor", gtk="other"), "org.gnome.TextEditor.desktop"),
    (window(name="firefox", instance="Navigator"), "firefox_firefox.desktop"),      # StartupWMClass
    (window(name="Code", instance="code"), "code.desktop"),
    (window(name="org.gnome.TextEditor"), "org.gnome.TextEditor.desktop"),          # the file's own name
    (window(name="Disks", instance="disks"), "gnome-disks.desktop"),                # with a vendor before it
    (window(name="My Tool"), "my-tool.desktop"),
    (window(7, name="unheard of"), None),
])
def test_a_window_is_matched_to_its_app(found, app):
    assert app_of(found, APPS) == app


def test_pombagiras_own_window_is_known_even_without_its_icon():
    assert app_of(window(gtk=config.APP_ID), {}) == config.APP_ID + ".desktop"


class Shell(StandIn):
    """A StandIn whose GNOME Shell is this class: one window that takes sizes the way `answer` says."""

    def __init__(self, answer=lambda now, want: want, windows=None):
        self.answer, self.now = answer, (0, 0, 300, 200)
        self.windows, self.calls, self.locked = windows or [window()], [], False
        self.owner, self.note, self.asked, self.noting, self.notes = ":1.4", 0, False, threading.RLock(), 0

    def _ask(self, address, method, signature=None, *args, timeout=5):
        self.calls.append((method, *args))
        if method == "ListDetailed":
            return json.dumps(self.windows)
        if method == "GetWorkarea":
            return AREA if args[0] < 2 else (-1, -1, -1, -1)
        if method == "MoveResize":
            self.now = self.answer(self.now, args[1:])
        elif method == "Move":
            self.now = (*args[1:], *self.now[2:])
        elif method == "Notify":
            time.sleep(0.01)
            self.notes += 0 if args[1] else 1
            return args[1] or self.notes
        return self.now

    def did(self, *methods):
        return [c for c in self.calls if c[0] in methods]


def test_positions_are_parts_of_the_usable_area():
    assert spot("left", AREA) == (1600, 32, 500, 800)
    assert spot("right", AREA) == (2100, 32, 500, 800)
    assert spot("bottom", AREA) == (1600, 432, 1000, 400)


def test_a_window_that_obeys_is_asked_once():
    shell = Shell()
    placed = shell.place(1, "right", 1)
    assert placed["exact"] and placed["rect"] == {"x": 2100, "y": 32, "w": 500, "h": 800}
    assert len(shell.did("MoveResize", "Move")) == 1


def test_an_app_with_a_larger_minimum_size_stays_against_its_edge():
    shell = Shell(lambda now, want: (*want[:2], want[2], max(want[3], 616)))
    assert shell.place(1, "bottom")["exact"] is False
    assert shell.now == (1600, 32 + 800 - 616, 1000, 616)       # its bottom is the bottom of the screen


def test_a_window_kept_small_on_the_way_to_a_larger_screen_is_asked_again():
    answers = iter([(1600, 32, 700, 400), (1600, 32, 1000, 400)])
    shell = Shell(lambda now, want: next(answers))
    assert shell.place(1, "top")["exact"]


def test_a_window_that_does_not_move_is_an_error():
    shell = Shell(lambda now, want: now)
    shell._free = lambda *a: None
    with pytest.raises(BridgeError, match="did not move"):
        shell.place(1, "left")
    with pytest.raises(BridgeError, match="monitor does not exist"):
        shell.place(1, "left", 5)
    with pytest.raises(BridgeError, match="no longer open"):
        shell.place(99, "left")


def test_a_maximized_window_is_set_free_first():
    shell, ask = Shell(), Shell._ask
    full = [True]

    def gnome(address, method, signature=None, *args, timeout=5):
        if method == "Unmaximize":
            full.clear()
        if method == "MoveResize" and full:
            raise BridgeError("org.gnome.Shell.Extensions.WindowControl.Refused: ('the window is maximized; unmaximize it first',)")
        return ask(shell, address, method, signature, *args)
    shell._ask = gnome
    assert shell.place(1, "left")["exact"] and not full


def test_the_window_in_use_comes_first_then_the_pile_from_the_top():
    shell = Shell(windows=[window(1), window(2, has_focus=True), window(3), window(4, is_skip_taskbar=True)])
    assert [w["id"] for w in shell._windows()] == [2, 3, 1]


def test_nothing_moves_while_the_screen_is_locked():
    shell = Shell()
    shell.locked = True
    with pytest.raises(BridgeMissing, match="locked"):
        shell.act(1, "close")
    assert not shell.calls


def click(shell, number, button, sender=":1.4"):
    """A signal as it comes from the bus. Returns the keys it counted as."""
    heard, keys = [], []
    shell._listen = lambda rule, name, listener: heard.append(listener)
    shell.on_key(keys.append)
    heard[0](SimpleNamespace(header=SimpleNamespace(fields={HeaderFields.sender: sender}), body=(number, button)))
    return keys


def test_a_question_is_answered_with_its_buttons_and_only_by_gnome():
    shell = Shell()
    shell.pill("ask", "Close <Text Editor>?", "Super+Enter · Esc")
    (_, _, _, _, _, body, buttons, hints, _), = shell.did("Notify")
    assert body == "Close &lt;Text Editor&gt;?" and buttons[::2] == ["yes", "no"] and hints["urgency"] == ("y", 2)
    assert click(shell, shell.note, "yes") == [ALLOW] and click(shell, shell.note, "no") == [REFUSE]
    assert click(shell, shell.note, "yes", sender=":1.99") == []        # another program
    assert click(shell, shell.note, "default") == []
    old = shell.note
    shell.pill("ask", "Close the other one?", "Super+Enter · Esc")
    assert shell.note != old and click(shell, old, "yes") == []         # a late click on the question before
    shell.keys(["<Super>k", "Escape", "<Super>Return"])
    assert shell.asked
    shell.keys(["<Super>k", "Escape"])          # answered by voice
    assert not shell.note and click(shell, old + 1, "yes") == []


def test_an_instruction_is_no_question():
    shell = Shell()
    shell.pill("ask", 'Turn on "Allow Remote Interaction"')
    assert shell.did("Notify")[0][6] == [] and click(shell, shell.note, "yes") == []


def test_the_last_answer_stays_while_it_listens_and_goes_when_it_works():
    shell = Shell()
    shell.pill("done", "It is 3 pm")
    shell.pill("listening", "Listening…", level=0.4)
    assert shell.note and not shell.did("CloseNotification")
    shell.pill("thinking", "")
    assert not shell.note and len(shell.did("CloseNotification")) == 1


def test_two_parts_of_the_app_speaking_at_once_make_one_notification():
    shell = Shell()
    both = [threading.Thread(target=shell.pill, args=("error", "Stopped")) for _ in range(2)]
    for t in both:
        t.start()
    for t in both:
        t.join()
    assert shell.notes == 1


def test_the_apps_it_opens_get_none_of_our_settings_or_keys(monkeypatch, tmp_path):
    for name in ("POMBA_X", "PYTHONPATH", "OPENAI_API_KEY", "THEIRS"):
        monkeypatch.setenv(name, "x")
    script = tmp_path / "tell.py"
    script.write_text("import json, os, sys\n"
                      "for _ in sys.stdin: print(json.dumps({'ok': True, 'result': [dict(os.environ), os.getpgid(0)]}), flush=True)\n")
    for apart in (True, False):
        helper = Helper(script.name, apart)
        helper.command[-1] = str(script)
        env, group = helper.ask()
        helper.close()
        assert (group != os.getpgid(0)) == apart and "THEIRS" in env
        assert {"POMBA_X", "PYTHONPATH", "OPENAI_API_KEY"} & set(env) == (set() if apart else {"POMBA_X", "PYTHONPATH", "OPENAI_API_KEY"})


@pytest.mark.parametrize("ours, stand_in, wanted", [
    (None, None, "ours"), (BridgeMissing, None, "stand-in"), (BridgeOld, None, "stand-in"),
    (BridgeMissing, BridgeMissing, BridgeMissing), (BridgeOld, BridgeMissing, BridgeOld),
    (NotAllowed, None, NotAllowed), (BridgeError, None, BridgeError),       # refused, or a program in its place: no way around
])
def test_the_stand_in_is_only_for_an_extension_that_is_not_there(monkeypatch, ours, stand_in, wanted):
    def made(name, error):
        def make(*_):
            if error:
                raise error(name)
            return name
        return make
    monkeypatch.setattr(bridges, "Bridge", made("ours", ours))
    monkeypatch.setattr(standin, "StandIn", made("stand-in", stand_in))
    if isinstance(wanted, str):
        assert bridges.connect() == wanted
    else:
        with pytest.raises(wanted) as e:
            bridges.connect()
        assert e.type is wanted
