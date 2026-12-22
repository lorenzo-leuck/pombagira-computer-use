"""Knows which buttons and fields a window has, when the app says so."""

import json
import select
import subprocess
import threading
from pathlib import Path

from . import config

PATIENCE = 6      # seconds


class Eyes:
    def __init__(self):
        self.process = None
        self.socket = None
        self.lock = threading.Lock()

    def _ask(self, **question):
        gone = self.process is not None and self.process.poll() is not None
        if gone and question["do"] == "press":
            raise RuntimeError("the accessibility helper was restarted, so its numbers are old")
        with self.lock:
            if self.process is None or self.process.poll() is not None:
                if self.socket:
                    self.socket.close()
                ours, theirs = config.wire()     # a socket: nobody else can write answers into it
                self.process = subprocess.Popen(
                    ["/usr/bin/python3", "-I", str(Path(__file__).with_name("eyes_helper.py"))],
                    stdin=theirs, stdout=theirs, stderr=subprocess.DEVNULL)
                theirs.close()
                self.answers = ours.makefile("r", encoding="utf-8")
                self.questions = ours.makefile("w", encoding="utf-8")
                self.socket = ours
            try:
                self.questions.write(json.dumps(question) + "\n")
                self.questions.flush()
                # One hung app must not freeze the assistant.
                answered = select.select([self.socket], [], [], PATIENCE)[0]
                line = self.answers.readline() if answered else ""
                if not answered:
                    self.process.kill()
                    self.process.wait()
            except (BrokenPipeError, ConnectionError, ValueError):
                line = ""
            if not line:
                self.process = None
                raise RuntimeError("the accessibility helper stopped")
        answer = json.loads(line)
        if not answer["ok"]:
            raise RuntimeError(answer["error"])
        return answer["result"]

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

    def close(self):
        if self.process:
            self.process.terminate()
