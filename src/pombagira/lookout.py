"""Watches the screen on this computer, for "when the download ends, open it".

It compares what is written in the window, and the picture, with what was judged last. A model is asked only about changes
that may matter: a clock beside them is ignored, and a number that is waited for counts when it passes the one named.
"""

import re
from collections import Counter, deque

from PIL import Image, ImageChops

from . import words
from .apps import normalize

TILES = (64, 36)
STRONG = 40             # how much brighter or darker a pixel must be. JPEG noise stays below it
SHARE = 2               # of 255: about 1% of a tile, a few letters
RESTLESS = 8.0          # seconds. A tile that changed three times in them is a clock, a video or a spinner
EVERY, LATER = 3.0, 10.0      # seconds between questions when only clocks, videos and other numbers change
PATIENT = 300.0         # seconds after which it asks about those less often
NUMBER = re.compile(r"\d+(?::\d\d)+|\d[\d.,]*")


def tiles(before, after, hidden=None):
    """The tiles where two pictures differ. `hidden` is a box in pixels that does not count."""
    if before.size != after.size:
        return set(range(TILES[0] * TILES[1]))
    mask = ImageChops.difference(before, after).convert("L").point(lambda v: 255 if v > STRONG else 0)
    if hidden:
        mask.paste(0, hidden)
    return {n for n, v in enumerate(mask.resize(TILES, Image.Resampling.BOX).tobytes()) if v >= SHARE}


class Lookout:
    """The picture. feed() takes pictures as they come and says when one is worth a question."""

    def __init__(self, seen, now, hidden=None):
        self.moves, self.hidden, self.began = {}, hidden, now
        self.saw(seen, now)

    def saw(self, picture, now):
        """This picture has been judged."""
        self.seen = self.last = picture
        self.looked = now

    def feed(self, picture, now, read=False):
        """`read`: the text of the window is read too, so what only keeps moving needs no picture."""
        for tile in tiles(self.last, picture, self.hidden):
            self.moves.setdefault(tile, deque(maxlen=3)).append(now)
        self.last = picture
        news = tiles(self.seen, picture, self.hidden)
        if any(not self.restless(tile, now) for tile in news):
            return True
        return bool(news) and not read and now - self.looked >= (EVERY if now - self.began < PATIENT else LATER)

    def restless(self, tile, now):
        """Also when it touches such a tile: a clock's digits push the text beside them, and can lie on two rows."""
        x, y = tile % TILES[0], tile // TILES[0]
        near = (v * TILES[0] + u for v in (y - 1, y, y + 1) for u in (x - 1, x, x + 1) if 0 <= u < TILES[0])
        return any(len(times := self.moves.get(n, ())) == 3 and now - times[0] < RESTLESS for n in near)


# ---- what is written

def numbers(text):
    """The numbers in a text. 1:02:05 counts as seconds; 1,234.50 and 1.234,50 are the same."""
    found = []
    for word in NUMBER.findall(text):
        if ":" in word:
            value = 0
            for part in word.split(":"):
                value = value * 60 + int(part)
        else:
            word = word.rstrip(".,")
            tail = re.search(r"[.,](\d+)$", word)
            cents = tail and (len(tail[1]) != 3 or word.startswith("0"))
            digits = re.sub(r"[.,]", "", word)
            value = int(digits) / 10 ** len(tail[1]) if cents else int(digits)
        found.append((":" in word, value))
    return found


def shape(line):
    """The line without its numbers: a clock and a price keep it when they change."""
    return NUMBER.sub("#", line)


class Reading:
    """What is written. news() says which lines changed, and whether that is worth a question."""

    def __init__(self, what, lines, now):
        self.what, self.began, self.asked = what, now, now
        self.limits = numbers(what)
        self.names = {w for w in normalize(what).split() if len(w) > 2 and not w.isdigit()} - words.common()
        self.lines = lines

    def judged(self, lines, now):
        self.lines, self.asked = lines, now

    def news(self, lines, now):
        """(new lines, gone lines, whether to ask now)."""
        before, after = Counter(self.lines), Counter(lines)
        new, gone = list((after - before).elements()), list((before - after).elements())
        old = {}
        for line in gone:
            old.setdefault(shape(line), []).append(line)
        urgent = False
        for line in new:
            same = old.get(shape(line))
            urgent = urgent or not same or self.passed(same.pop(0), line)
        shapes = Counter(map(shape, new))
        urgent = urgent or any(shapes[shape(line)] == 0 for line in gone)       # something went away
        # Only numbers changed. In a line that has nothing to do with it, that is a clock or a counter.
        about = any(self.names & set(normalize(line).split()) for line in new) or any(clock for clock, _ in self.limits)
        late = about and now - self.asked >= (EVERY if now - self.began < PATIENT else LATER)
        return new, gone, bool(new or gone) and (urgent or late)

    def passed(self, before, after):
        """Only numbers changed. True when one passed a number that is waited for, in a line that can be about it."""
        named = self.names & set(normalize(after).split())
        for (clock, was), (_, is_) in zip(numbers(before), numbers(after)):
            for time, limit in self.limits:
                if time == clock and was != is_ and (named or clock) and ((was < limit) != (is_ < limit) or (was > limit) != (is_ > limit)):
                    return True
        return False
