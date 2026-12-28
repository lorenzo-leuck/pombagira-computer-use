"""What wakes the watch, and what does not."""
from PIL import Image, ImageDraw

from pombagira.lookout import EVERY, Lookout, Reading, numbers, shape, tiles


def picture(*boxes):
    image = Image.new("RGB", (640, 360), "white")
    for box in boxes:
        ImageDraw.Draw(image).rectangle(box, fill="black")
    return image


CLOCK, NEWS = (10, 10, 40, 20), (300, 200, 340, 215)


def test_tiles_see_a_small_change_and_not_noise():
    assert tiles(picture(), picture(NEWS))
    assert not tiles(picture(), Image.new("RGB", (640, 360), (240, 240, 240)))
    assert not tiles(picture(), picture(NEWS), hidden=(290, 190, 350, 230))


def test_a_new_change_is_worth_a_question_at_once_and_a_clock_is_not():
    look, now = Lookout(picture(), 0.0), 0.0
    for n in range(6):                       # a clock that blinks every second
        now += 1
        look.feed(picture(CLOCK) if n % 2 == 0 else picture(), now)
        look.saw(look.last, now)
    now += 0.5
    assert not look.feed(picture(CLOCK), now)
    assert look.feed(picture(CLOCK, NEWS), now + 0.1)
    look.saw(look.last, now + 0.1)
    assert look.feed(picture(NEWS), now + 0.1 + EVERY)      # the clock alone, after a while


def test_nothing_new_is_never_worth_a_question():
    look = Lookout(picture(NEWS), 0.0)
    assert not any(look.feed(picture(NEWS), t) for t in (1, 50, 4000))


def test_numbers_are_read_the_way_people_write_them():
    assert numbers("28.90 or 5,20") == [(False, 28.9), (False, 5.2)]
    assert numbers("1,234.50 and 1.234,50 and 12,000") == [(False, 1234.5), (False, 1234.5), (False, 12000)]
    assert numbers("at 2:00:00, 1:05 left.") == [(True, 7200), (True, 65)]
    assert shape("Dollar | 5.21 | 10:00:01") == shape("Dollar | 5.19 | 10:00:02")


def ask(what, before, after, now=1.0):
    return Reading(what, before, 0.0).news(after, now)[2]


def test_new_words_are_asked_about_at_once():
    assert ask("report.pdf is complete", ["report.pdf | downloading"], ["report.pdf | complete"])
    assert ask("Ana answers", ["You: hi"], ["You: hi", "Ana: hello"])
    assert ask("the dialog closes", ["Wait", "Close"], ["Wait"])
    assert not ask("Ana answers", ["You: hi"], ["You: hi"], now=500)


def test_a_number_counts_when_it_passes_the_one_that_is_waited_for():
    what = "the Dollar rate is below 5.20"
    assert not ask(what, ["Dollar | 5.31"], ["Dollar | 5.25"])
    assert ask(what, ["Dollar | 5.21"], ["Dollar | 5.19"])
    assert not ask(what, ["Euro | 5.21"], ["Euro | 5.19"])            # another row
    assert ask(what, ["Dollar | 5.31"], ["Dollar | 5.25"], now=EVERY)       # now and then anyway
    assert ask("the stream timer reaches 2:00:00", ["Live 1:59:59"], ["Live 2:00:00"])
    assert not ask("the stream timer reaches 2:00:00", ["Live 1:59:58"], ["Live 1:59:59"])


def test_a_number_without_a_limit_counts_now_and_then():
    assert not ask("the song ends", ["Song 1:02"], ["Song 1:03"])
    assert ask("the song ends", ["Song 1:02"], ["Song 1:05"], now=EVERY)
    assert not ask("the song ends", ["10:01:02 Studio"], ["10:01:05 Studio"], now=500)        # a clock beside it


def test_a_change_seen_while_the_planner_was_thinking_is_not_missed():
    reading = Reading("report.pdf is complete", ["report.pdf | downloading"], 0.0)
    assert reading.news(["report.pdf | complete"], 0.1)[2]
    reading.judged(["report.pdf | complete"], 0.2)
    assert not reading.news(["report.pdf | complete"], 90)[2]
