"""Knows which buttons and fields a window has, when the app says so."""

from .helper import Helper


class Eyes(Helper):
    def __init__(self):
        super().__init__("eyes_helper.py")

    def _ask(self, **question):
        if self.gone and question["do"] == "press":
            raise RuntimeError("the accessibility helper was restarted, so its numbers are old")
        return self.ask(**question)

    def controls(self, window):
        try:
            return self._ask(do="controls", pid=window["pid"], title=window["title"])
        except RuntimeError:
            return []

    def press(self, number):
        return self._ask(do="press", n=number)

    def at(self, window, x, y):
        """(name, whether a web page chose it) of the control at a screen point. No name when it is not known."""
        r = window["rect"]
        try:
            return tuple(self._ask(do="at", pid=window["pid"], title=window["title"], x=x - r["x"], y=y - r["y"],
                                   width=r["w"], height=r["h"]))
        except RuntimeError:
            return "", False

    def middle(self, window, number):
        """Where a control is on the screen, or None."""
        r = window["rect"]
        try:
            x, y = self._ask(do="middle", n=number, width=r["w"], height=r["h"])
        except RuntimeError:
            return None
        return r["x"] + x, r["y"] + y

    def read(self, window):
        try:
            return self._ask(do="read", pid=window["pid"], title=window["title"])
        except RuntimeError:
            return None

    def dialog(self, window):
        """The window that waits for an answer, with its buttons and fields, or None."""
        try:
            return self._ask(do="dialog", pid=window["pid"])
        except RuntimeError:
            return None
