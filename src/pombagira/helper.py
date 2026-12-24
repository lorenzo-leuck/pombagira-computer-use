"""A script of ours that keeps running under the system's Python, the only one with GNOME's bindings.

It reads one JSON question per line and writes one JSON answer per line.
"""

import json
import os
import select
import subprocess
import threading
from pathlib import Path

from . import config

PATIENCE = 6      # seconds


class Helper:
    def __init__(self, script, apart=False):
        """`apart`: the apps this script opens must outlive Pombagira and not get its settings or the planner's key."""
        self.command = ["/usr/bin/python3", "-I", str(Path(__file__).with_name(script))]
        self.apart = apart
        self.process = None
        self.socket = None
        self.lock = threading.Lock()

    @property
    def gone(self):
        """True when it ran and ended."""
        return self.process is not None and self.process.poll() is not None

    def ask(self, **question):
        with self.lock:
            if self.process is None or self.gone:
                if self.socket:
                    self.socket.close()
                key = config.load()["brain"].get("key_env")
                env = {k: v for k, v in os.environ.items() if not (self.apart and (k == key or k.startswith(("PYTHON", "POMBA_"))))}
                ours, theirs = config.wire()     # a socket: nobody else can write answers into it
                self.process = subprocess.Popen(self.command, stdin=theirs, stdout=theirs, stderr=subprocess.DEVNULL,
                                                env=env, start_new_session=self.apart)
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
                raise RuntimeError(f"{Path(self.command[-1]).stem} stopped")
        answer = json.loads(line)
        if not answer["ok"]:
            raise RuntimeError(answer["error"])
        return answer["result"]

    def close(self):
        if self.process:
            self.process.terminate()
