"""Turns "circle 400 500 120" into the path the mouse follows.

Positions are thousandths of the picture the planner saw: 0 0 is the top left corner,
1000 1000 the bottom right. Sizes are thousandths of its width, so circles stay round.
"""

import math
import re
from collections import deque

import numpy as np
from PIL import ImageChops

STEP = 7          # pixels between two points of the path
LIMIT = 60        # points the planner may give for a free path


class BadDrawing(ValueError):
    pass


def along(corners):
    """Evenly spaced points on the straight lines between corners."""
    path = [corners[0]]
    for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
        n = max(1, round(math.hypot(x1 - x0, y1 - y0) / STEP))
        path += [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(1, n + 1)]
    return path


def sheet_pixels(sheet, display):
    """The canvas, (left, top, right, bottom) in the units of draw (0 to 1000 of the screen), as screen pixels.
    The screen may start anywhere on the desktop: x goes with its left and width, y with its top and height."""
    x0, y0, x1, y1 = sheet
    return (display.x + x0 * display.w / 1000, display.y + y0 * display.h / 1000,
            display.x + x1 * display.w / 1000, display.y + y1 * display.h / 1000)


def on_sheet(points, pixels, margin=3):
    """Every point of a stroke on the canvas: else part of it would not be drawn."""
    x0, y0, x1, y1 = pixels
    return all(x0 - margin <= x <= x1 + margin and y0 - margin <= y <= y1 + margin for x, y in points)


def shape(words, display):
    """Screen points for one stroke. `display` has x, y, w and h."""
    name, _, rest = words.strip().lower().partition(" ")
    try:
        numbers = [float(n) for n in rest.replace(",", " ").split()]
    except ValueError:
        raise BadDrawing("draw needs numbers, like: draw circle 400 500 120") from None
    if not all(math.isfinite(n) for n in numbers):
        raise BadDrawing("draw needs plain numbers")

    def at(x, y):
        return display.x + x / 1000 * display.w, display.y + y / 1000 * display.h

    if name in ("circle", "ellipse") and len(numbers) in (3, 4):
        (x, y), a = at(*numbers[:2]), numbers[2] / 1000 * display.w
        b = numbers[3] / 1000 * display.w if len(numbers) == 4 else a
        if min(a, b) < 3:
            raise BadDrawing("that circle is too small")
        n = max(24, round(math.tau * max(a, b) / STEP))
        # A little past the start, so the circle closes.
        path = [(x + a * math.cos(i * math.tau / n), y + b * math.sin(i * math.tau / n)) for i in range(n + 2)]
    elif name == "line" and len(numbers) == 4:
        path = along([at(*numbers[:2]), at(*numbers[2:])])
    elif name in ("rectangle", "square") and len(numbers) == 4:
        x0, y0, x1, y1 = numbers
        path = along([at(x0, y0), at(x1, y0), at(x1, y1), at(x0, y1), at(x0, y0)])
    elif name == "path" and len(numbers) >= 4 and len(numbers) % 2 == 0 and len(numbers) <= 2 * LIMIT:
        path = along([at(*numbers[i:i + 2]) for i in range(0, len(numbers), 2)])
    else:
        raise BadDrawing("use draw circle X Y RADIUS, draw line X1 Y1 X2 Y2, draw rectangle X1 Y1 X2 Y2 or draw path X1 Y1 X2 Y2 X3 Y3 ...")
    return [(round(x), round(y)) for x, y in path]


def inked(before, after, points, near=6):
    """Share of the path, 0 to 1, where something new appeared. `points` are pixels of these pictures.
    A stroke with a shape or selection tool, or beside the canvas, leaves most of its path empty."""
    if before.size != after.size:
        return 0.0
    bands = ImageChops.difference(before, after).split()
    new = bands[0]
    for band in bands[1:]:
        new = ImageChops.lighter(new, band)
    paper = max(before.convert("RGB").resize((64, 64)).getcolors(64 * 64))[1]
    hits = drawn = 0
    for x, y in points:
        box = (x - near, y - near, x + near + 1, y + near + 1)
        if new.crop(box).getextrema()[1] > 40:
            hits += 1
        elif _ink(before.crop(box), paper):
            drawn += 1
    # Where a stroke runs over lines already there, like a door on the floor of a house, nothing new can show.
    # Those parts count, but only once most of the rest clearly shows: a wrong tool leaves the rest empty too.
    return (hits + drawn) / len(points) if hits >= len(points) / 2 else hits / len(points)


def covered(before, points, near=2):
    """Share of the path, 0 to 1, that already had ink on it before the stroke."""
    paper = max(before.convert("RGB").resize((64, 64)).getcolors(64 * 64))[1]
    return sum(_ink(before.crop((x - near, y - near, x + near + 1, y + near + 1)), paper) for x, y in points) / len(points)


def _ink(patch, paper):
    """Something other than the paper in this patch."""
    return any(max(abs(a - b) for a, b in zip(color, paper)) > 40
               for _, color in patch.convert("RGB").getcolors(patch.width * patch.height))


CELL = 4


def canvas(picture):
    """The sheet of a paint app, as (left, top, right, bottom) in pixels, or None: the biggest area of one colour,
    but rather one inside the window than one at its border, and rather a white one, because the empty space
    around a small sheet is bigger. Drawings do not matter: the paper around them still reaches the edges."""
    colors = cells(picture)
    flat = colors[..., 0] << 16 | colors[..., 1] << 8 | colors[..., 2]
    values, counts = np.unique(flat, return_counts=True)
    best = ((False, False, 0), None)
    for value in {0xffffff, *values[np.argsort(counts)[-3:]].tolist()}:
        around = []       # biggest first, so the inside of a drawn circle is not taken for the sheet
        for size, (top, left, bottom, right), (h, w) in sorted(patches(flat == value), key=lambda p: -p[0]):
            if any(t <= top and l <= left and bottom <= b and right <= r for t, l, b, r in around):
                continue
            if size > (right - left) * (bottom - top) / 2:
                around.append((top, left, bottom, right))
            rank = (top > 0 and left > 0 and bottom < h and right < w, value == 0xffffff, size)
            if size > h * w * 0.02 and size > (right - left) * (bottom - top) / 2 and rank > best[0]:
                best = rank, (left * CELL, top * CELL, right * CELL, bottom * CELL)
    return best[1]


def cells(picture):
    h, w = picture.height // CELL * CELL, picture.width // CELL * CELL
    return np.asarray(picture.convert("RGB"), np.int32)[:h, :w]


def patches(mask):
    """Connected areas of the mask, in cells of CELL pixels: (cells, (top, left, bottom, right), size of the grid)."""
    h, w = mask.shape[0] // CELL, mask.shape[1] // CELL
    free = mask.reshape(h, CELL, w, CELL).mean((1, 3)) > 0.5
    for start in np.flatnonzero(free).tolist():
        y, x = divmod(start, w)
        if not free[y, x]:
            continue
        free[y, x] = False
        todo, size = deque([(y, x)]), 0
        top, left, bottom, right = y, x, y, x
        while todo:
            y, x = todo.popleft()
            size += 1
            top, bottom, left, right = min(top, y), max(bottom, y), min(left, x), max(right, x)
            for j, i in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= j < h and 0 <= i < w and free[j, i]:
                    free[j, i] = False
                    todo.append((j, i))
        yield size, (top, left, bottom + 1, right + 1), (h, w)


COLORS = {"black": (0, 0, 0), "white": (255, 255, 255), "gray": (128, 128, 128), "grey": (128, 128, 128), "red": (255, 0, 0),
          "orange": (255, 128, 0), "yellow": (255, 255, 0), "green": (0, 255, 0), "cyan": (0, 255, 255), "blue": (0, 0, 255),
          "magenta": (255, 0, 255), "pink": (255, 128, 160), "purple": (128, 0, 128), "brown": (128, 64, 0)}


def swatch(picture, words, sheet=None):
    """Middle of the palette square of the colour named in the words, or None. `sheet` is the canvas in pixels."""
    words = words.lower()
    named = [c for c in COLORS if re.search(rf"\b{c}\b", words)]
    if len(named) != 1 or not re.search("colou?r|palette|swatch", words) or re.search(r"\b(dark|light)\b", words):
        return None
    colors, found = cells(picture), []
    near = np.abs(colors - np.array(COLORS[named[0]])).max(2) < 50
    for size, (top, left, bottom, right), _grid in patches(near):
        tall, wide = bottom - top, right - left
        x, y = (left + right) * CELL / 2, (top + bottom) * CELL / 2
        inside = sheet and sheet[0] <= x <= sheet[2] and sheet[1] <= y <= sheet[3]
        if 2 <= tall <= 16 and 2 <= wide <= 16 and 0.6 < wide / tall < 1.7 and size > 0.7 * tall * wide and not inside:
            found.append((size, round(x), round(y)))
    return max(found)[1:] if found else None


def relative(words, strokes, sheet, display):
    """Screen points for "copy right", "line under all" and "rectangle around all", or None for other shapes.
    Small models are bad at arithmetic, so places that depend on earlier strokes are worked out here.
    `strokes` are the earlier ones as lists of points, `sheet` is the canvas in screen pixels or None."""
    words = words.strip().lower()
    copy = re.fullmatch(r"copy (right|left|below|above)", words)
    where = re.fullmatch(r"(?:line )?(under|over)(?: all)?|(?:rectangle )?(around)(?: all)?", words)
    if not copy and not where:
        return None
    if not strokes:
        raise BadDrawing("nothing was drawn here yet, so give the position in numbers")
    xs, ys = zip(*(strokes[-1] if copy else [p for points in strokes for p in points]))
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if copy:
        gap = min(38, max(8, round((x1 - x0) * 0.15)))
        dx, dy = {"right": (x1 - x0 + gap, 0), "left": (x0 - x1 - gap, 0), "below": (0, y1 - y0 + gap), "above": (0, y0 - y1 - gap)}[copy[1]]
        points = [(x + dx, y + dy) for x, y in strokes[-1]]
    else:
        gap = round(display.h * 0.018)
        kind = where[1] or where[2]
        if kind == "around":
            a, b, c, d = x0 - gap, y0 - gap, x1 + gap, y1 + gap
            points = along([(a, b), (c, b), (c, d), (a, d), (a, b)])
        else:
            y = y1 + gap if kind == "under" else y0 - gap
            points = along([(x0, y), (x1, y)])
    if sheet and not all(sheet[0] <= x <= sheet[2] and sheet[1] <= y <= sheet[3] for x, y in points):
        raise BadDrawing("there is no room for that on the canvas. Tell the user, or use another side if they named none")
    return [(round(x), round(y)) for x, y in points]
