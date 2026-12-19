"""Reads what is written under a point of the screen, when the app does not say what is there."""

import csv
import difflib
import io
import subprocess
from concurrent.futures import ThreadPoolExecutor

from PIL import ImageChops, ImageFilter, ImageOps

from .apps import normalize

REACH_X, REACH_Y = 150, 26      # pixels around the point


def read(image, mode, seconds=4):
    """Words with their boxes: [(text, confidence, left, top, width, height, line)]."""
    data = io.BytesIO()
    image.save(data, "PNG", compress_level=1)
    try:
        out = subprocess.run(["tesseract", "-", "-", "--psm", str(mode), "-l", "eng+por", "tsv"], input=data.getvalue(),
                             capture_output=True, timeout=seconds, env={"OMP_THREAD_LIMIT": "2", "PATH": "/usr/bin:/bin"}).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    words = []
    for row in csv.DictReader(io.StringIO(out.decode(errors="replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            text = (row["text"] or "").strip()
            box = [int(row[k]) for k in ("left", "top", "width", "height")]
            if text and float(row["conf"]) > 40:
                words.append((text, *box, (row["block_num"], row["par_num"], row["line_num"])))
        except (TypeError, ValueError, KeyError):
            continue
    return words


def dark_on_light(image):
    """Tesseract reads dark text on a light background better."""
    image = image.convert("L")
    pixels = image.histogram()
    return image.point(lambda v: 255 - v) if sum(i * n for i, n in enumerate(pixels)) < 110 * sum(pixels) else image


def only_marks(image):
    """Dark marks on white, whatever the background: buttons, hover shades and gradients disappear."""
    grey = image.convert("L")
    back = grey.resize((max(1, grey.width // 4), max(1, grey.height // 4))).filter(ImageFilter.MedianFilter(9)).resize(grey.size)
    return ImageOps.invert(ImageChops.difference(grey, back).point(lambda v: min(255, int(v * 1.6))))


def words_at(picture, x, y):
    """Readings of the button or line at that point. Two ways of reading, because a missed "Delete" is
    the costly mistake. Takes about 0.1 s."""
    left, top = max(0, round(x) - REACH_X), max(0, round(y) - REACH_Y)
    right, bottom = min(picture.width, round(x) + REACH_X), min(picture.height, round(y) + REACH_Y)
    if right - left < 8 or bottom - top < 8:    # the point is outside the picture
        return []
    crop = picture.crop((left, top, right, bottom))
    if crop.width < 8 or crop.height < 8:
        return []
    crop = crop.resize((crop.width * 3, crop.height * 3))
    px, py = (x - left) * 3, (y - top) * 3

    def near(work):
        prepare, mode = work
        # The same line, and close enough sideways to be the same button.
        return " ".join(text for _, text in sorted(
            (l, text) for text, l, t, w, h, _line in read(prepare(crop), mode)
            if t - h * 0.8 <= py <= t + h * 1.8 and l - 110 <= px <= l + w + 110))
    with ThreadPoolExecutor(3) as pool:
        return [text for text in pool.map(near, ((only_marks, 6), (dark_on_light, 11), (only_marks, 11))) if text]


def find_words(picture, label, ours=None):
    """Middle of the only place where the label is written, or None. Two places would be a guess.
    `ours(x, y)` is True where our own pill floats: it often repeats the label."""
    wanted = normalize(label).split()
    if not wanted or len("".join(wanted)) < 2:
        return None
    for scale, mode in ((2, 11), (3, 6)):     # the second way is slower and finds what the first one missed
        places = find_once(picture, wanted, scale, mode)
        if places:
            break
    if len(places) > 1 and ours:
        places = [p for p in places if not ours(*p)]
    return (round(places[0][0]), round(places[0][1])) if len(places) == 1 else None


def find_once(picture, wanted, scale, mode):
    # Strips in parallel: one pass over a whole screen takes seconds.
    strips, size, places = [], max(160, picture.height // 6 + 1), []
    for top in range(0, picture.height, size):
        for left in range(0, picture.width, 900):
            strips.append((left, top, min(picture.width, left + 1100), min(picture.height, top + size + 40)))

    def page(box):
        return read(only_marks(picture.crop(box).resize(((box[2] - box[0]) * scale, (box[3] - box[1]) * scale))), mode)
    with ThreadPoolExecutor(8) as pool:
        for (left, top, _r, _b), words in zip(strips, pool.map(page, strips)):
            words = [(normalize(w[0]), *w[1:5]) for w in words]
            for i in range(len(words) - len(wanted) + 1):
                run = words[i:i + len(wanted)]
                if [w[0] for w in run] != wanted or max(w[2] for w in run) - min(w[2] for w in run) > run[0][4]:
                    continue
                x = (run[0][1] + run[-1][1] + run[-1][3]) / 2 / scale + left
                y = sum(w[2] + w[4] / 2 for w in run) / len(run) / scale + top
                if not any(abs(x - a) < 12 and abs(y - b) < 12 for a, b in places):
                    places.append((x, y))
    return places


def page_words(picture, scale=1.5):
    """Every word of a window in reading order: [(word, left, top, width, height)] in picture pixels.
    One pass over the whole window keeps paragraphs in order. Takes one to three seconds."""
    big = dark_on_light(picture).resize((round(picture.width * scale), round(picture.height * scale)))
    return [(w[0], w[1] / scale, w[2] / scale, w[3] / scale, w[4] / scale) for w in read(big, 3, seconds=12)]


def _similar(words, phrase):
    return difflib.SequenceMatcher(None, " ".join(normalize(w[0]) for w in words), phrase).ratio()


def locate(words, first, last=""):
    """Indexes (start, end) of the text that begins with `first` and ends with `last`, or a reason it was not found.
    OCR makes small mistakes, so close matches count."""
    first, last = normalize(first), normalize(last)
    if not first:
        return "no words to look for"
    size = len(first.split())
    starts = sorted(((_similar(words[i:i + size], first), i) for i in range(len(words) - size + 1)), reverse=True)
    if not starts or starts[0][0] < 0.75:
        return f"\"{first}\" is not on the screen"
    if len(starts) > 1 and starts[1][0] >= starts[0][0] - 0.02 and not last:
        return f"\"{first}\" is written in more than one place. Give more words"
    start = starts[0][1]
    if not last:
        return start, start + size - 1
    size = len(last.split())
    ends = [(_similar(words[j - size + 1:j + 1], last), -j, j) for j in range(start + size - 1, len(words))]
    best = max(ends, default=(0, 0, 0))
    if best[0] < 0.75:
        return f"the end, \"{last}\", is not on the screen after the beginning"
    return start, best[2]
