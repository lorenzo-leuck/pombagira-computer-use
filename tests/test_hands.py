from vla_protocol import Rect

from pombagira.hands import SAFE_TYPING, InputWatch, Streak, view_for, view_sizes

SCREEN = Rect(0, 0, 2560, 1080)
SECOND = Rect(396, 1080, 1920, 1080)


def inside(a, b):
    return b.x <= a.x and b.y <= a.y and a.x + a.w <= b.x + b.w and a.y + a.h <= b.y + b.h


def test_views_hold_the_window_and_stay_on_screen():
    for display in (SCREEN, SECOND):
        for w, h in ((200, 200), (890, 550), (display.w // 2, 1048), (1500, 900), (display.w, display.h)):
            for x in (0, display.w - w):
                for y in (0, display.h - h):
                    area = Rect(display.x + x, display.y + y, w, h)
                    view = view_for(area, display)
                    assert inside(area, view) and inside(view, display)
                    assert (view.w, view.h) in view_sizes(display)


def test_accents_and_layout_dependent_signs_are_pasted():
    assert SAFE_TYPING.match("weekend weather 31, ok")
    for text in ("ação", "~/Pictures", "a@b", "two\nlines", "x" * 200):
        assert not SAFE_TYPING.match(text)


def test_only_steady_movement_takes_over():
    steady = Streak()
    assert not any(steady.moved(n * 0.02) for n in range(5))
    assert steady.moved(0.1)
    twitches = Streak()
    assert not any(twitches.moved(t) for t in (0, 0.5, 1.0, 1.5))


def test_input_we_did_not_send_is_the_persons():
    seen, idle = [], {"ms": 5000}
    watch = InputWatch(seen.append, idle_ms=lambda: idle["ms"])
    assert watch.look(now=100) is None                  # five seconds ago, before we started
    with watch.ours():
        idle["ms"] = 0
        assert watch.look(now=200) is None              # while we send, it is ours
    idle["ms"] = 50
    assert watch.look(now=watch.sent + 0.08) is None    # ours, arriving a little late
    idle["ms"] = 0
    assert watch.look(now=watch.sent + 2) == watch.sent + 2    # nothing sent then: the person
    assert seen == [watch.sent + 2]
    assert watch.look(now=watch.sent + 2.01) is None    # the same input is reported once
