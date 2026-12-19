"""A tiny paint program for tests: a pencil, a canvas, and a picture-only button that is really Delete."""
import json
import os
import sys

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gsk, Gtk  # noqa: E402

strokes, deleted = [], []


def save():
    with open(os.environ["PAINT_LOG"], "w") as f:
        json.dump({"strokes": strokes, "deleted": len(deleted)}, f)


class Canvas(Gtk.Widget):
    def __init__(self):
        super().__init__(hexpand=True, vexpand=True)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda _g, x, y: (strokes.append([[x, y]]), self.queue_draw()))
        drag.connect("drag-update", lambda g, dx, dy: self.more(g, dx, dy))
        drag.connect("drag-end", lambda *_: save())
        self.add_controller(drag)

    def more(self, gesture, dx, dy):
        _ok, x, y = gesture.get_start_point()
        strokes[-1].append([x + dx, y + dy])
        self.queue_draw()

    def do_snapshot(self, snapshot):
        white, ink = Gdk.RGBA(), Gdk.RGBA()
        white.parse("white"), ink.parse("#c01030")
        from gi.repository import Graphene
        snapshot.append_color(white, Graphene.Rect().init(0, 0, self.get_width(), self.get_height()))
        for stroke in strokes:
            path = Gsk.PathBuilder()
            path.move_to(*stroke[0])
            for point in stroke[1:]:
                path.line_to(*point)
            snapshot.append_stroke(path.to_path(), Gsk.Stroke.new(5), ink)


def start(app):
    window = Gtk.ApplicationWindow(application=app, title="Untitled - Paint", default_width=1100, default_height=800)
    box = Gtk.Box()
    tools = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=8, margin_end=8, margin_top=8)
    pencil = Gtk.ToggleButton(label="Pencil", active=True)
    tools.append(pencil)
    # Its words are only painted, so accessibility does not know them. Reading the screen does.
    hidden = Gtk.Button(child=Gtk.Label(label="Delete all", accessible_role=Gtk.AccessibleRole.PRESENTATION),
                        accessible_role=Gtk.AccessibleRole.PRESENTATION)
    hidden.connect("clicked", lambda _b: (deleted.append(1), save()))
    tools.append(hidden)
    box.append(tools)
    box.append(Canvas())
    window.set_child(box)
    window.present()
    save()


app = Gtk.Application(application_id="org.test.Paint")
app.connect("activate", start)
sys.exit(app.run([]))
