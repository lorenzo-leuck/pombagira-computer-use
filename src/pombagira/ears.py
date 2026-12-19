"""Runs the speech worker and passes on what it hears."""

import json
import os
import subprocess
import sys
import threading

from . import config


class Ears:
    """`on_event(dict)` is called from a background thread."""

    def __init__(self, on_event, language="auto", pause_ms=900):
        self.on_event = on_event
        self.ready = threading.Event()
        self.closing = False
        env = os.environ | {"HF_HOME": str(config.MODELS), "HF_HUB_OFFLINE": "1", "USE_HUB_KERNELS": "NO",
                            "PYTHONWARNINGS": "ignore"}
        ours, theirs = config.wire()
        self.process = subprocess.Popen(
            [config.ROOT / ".venvs/speech/bin/python", config.ROOT / "src/pombagira/ears_worker.py",
             "--language", language, "--pause-ms", str(pause_ms)],
            env=env, stdin=theirs, stdout=theirs, stderr=subprocess.PIPE, text=True)
        theirs.close()
        self.words = ours.makefile("r", encoding="utf-8")
        self.orders = ours.makefile("w", encoding="utf-8")
        ours.close()
        self.complaints = []
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._read_errors, daemon=True).start()

    def _read_errors(self):
        for line in self.process.stderr:
            print(f"speech model: {line.rstrip()}", file=sys.stderr, flush=True)
            self.complaints = (self.complaints + [line.rstrip()])[-15:]

    def _read(self):
        for line in self.words:
            event = json.loads(line)
            if event["event"] == "ready":
                self.ready.set()
            self.on_event(event)
        if not self.closing:
            self.on_event({"event": "died", "text": "\n".join(self.complaints[-4:])})

    def _send(self, **request):
        try:
            self.orders.write(json.dumps(request) + "\n")
            self.orders.flush()
        except (BrokenPipeError, ConnectionError, ValueError):
            pass

    def start(self, source="mic"):
        self._send(do="start", source=source)

    def stop(self):
        self._send(do="stop")

    def question(self, is_open):
        """While a question is open, a lone yes or no is heard too."""
        self._send(do="question", open=is_open)

    def close(self):
        self.closing = True
        self.process.terminate()
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            self.process.kill()
