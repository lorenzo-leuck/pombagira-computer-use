import time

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
    # The clock of the input we send is the real one, which starts near 0 on a fresh machine (the CI's): times here
    # must come from it too, not from made-up numbers that may be later than it.
    start = time.monotonic() - 10
    assert watch.look(now=start) is None                # five seconds ago, before we started
    with watch.ours():
        idle["ms"] = 0
        assert watch.look(now=start + 1) is None        # while we send, it is ours
    idle["ms"] = 50
    assert watch.look(now=watch.sent + 0.08) is None    # ours, arriving a little late
    idle["ms"] = 0
    assert watch.look(now=watch.sent + 2) == watch.sent + 2    # nothing sent then: the person
    assert seen == [watch.sent + 2]
    assert watch.look(now=watch.sent + 2.01) is None    # the same input is reported once


def test_a_stroke_over_lines_already_drawn_still_counts():
    from PIL import Image, ImageDraw
    from pombagira.draw import inked
    before = Image.new("RGB", (200, 200), "white")
    ImageDraw.Draw(before).line((20, 150, 180, 150), fill="black", width=3)          # the floor of a house
    door = [(80, 150), (80, 110), (120, 110), (120, 150), (100, 150)]                  # its bottom runs on the floor
    points = [(80, y) for y in range(110, 151, 4)] + [(x, 110) for x in range(80, 121, 4)] + \
             [(120, y) for y in range(110, 151, 4)] + [(x, 150) for x in range(80, 121, 4)]
    after = before.copy()
    ImageDraw.Draw(after).line(door, fill="black", width=3)
    assert inked(before, after, points) == 1.0
    empty = before.copy()            # a wrong tool: nothing new, and the floor alone must not pass for the door
    assert inked(before, empty, points) < 0.5


def test_a_line_drawn_again_over_itself_is_already_there():
    from PIL import Image, ImageDraw
    from pombagira.draw import covered
    before = Image.new("RGB", (200, 200), "white")
    ImageDraw.Draw(before).line((20, 150, 180, 150), fill="black", width=3)
    assert covered(before, [(x, 150) for x in range(30, 171, 5)]) == 1.0
    assert covered(before, [(x, 100) for x in range(30, 171, 5)]) == 0.0


def test_the_canvas_check_works_on_a_screen_that_does_not_start_at_the_left():
    # The person's second monitor: 1920 pixels to the right of the first. x and y must not mix.
    from types import SimpleNamespace
    from pombagira.draw import on_sheet, shape, sheet_pixels
    for display in (SimpleNamespace(x=0, y=0, w=2560, h=1080), SimpleNamespace(x=1920, y=0, w=2560, h=1080),
                    SimpleNamespace(x=0, y=1080, w=1920, h=1080)):
        sheet = sheet_pixels((38, 126, 992, 833), display)
        assert on_sheet(shape("rectangle 350 480 650 720", display), sheet)
        assert not on_sheet(shape("rectangle 350 480 650 900", display), sheet)
        assert not on_sheet(shape("rectangle 10 480 650 720", display), sheet)
