"""The voice assistant without a window. The app (window.py) starts it and talks to it.

One JSON object per line. Out: session, step, ready, mouse, pill, request, result, listening, fatal.
In: {"do": "listen" | "hush" | "stop" | "quit"}. The end of the input also means quit,
so the microphone never stays on after the window is gone.
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx
from dexter_client.errors import PermissionMissing

from . import config, spending
from .__main__ import load_aliases
from .bridge import Bridge, BridgeError, BridgeMissing, NotAllowed
from .conductor import Conductor
from .hands import HandsError, forget_listed_permissions

# Libraries may print. Keep the real output for our events, and send the rest to stderr.
# The window talks to us over a socket that our own helpers do not inherit.
orders, wire = config.own_wire()
lock = threading.Lock()


def emit(event, **data):
    if event != "pill" or data["state"] != "listening":   # the sound level alone would fill the log
        print(f"{time.strftime('%H:%M:%S')} {event} {json.dumps(data, ensure_ascii=False)}", file=sys.stderr, flush=True)
    with lock:
        try:
            wire.write(json.dumps({"event": event} | data, ensure_ascii=False) + "\n")
            wire.flush()
        except (BrokenPipeError, ValueError):
            pass


class Fatal(Exception):
    pass


class Show(Conductor):
    """The same conductor, which also tells the window what is going on."""

    ended = staticmethod(lambda why: None)   # set by main: ends everything and says why

    def show(self, state, text="", level=0.0):
        emit("pill", state=state, text=text, level=round(level, 3))
        super().show(state, text, level)

    def ask(self, question):
        emit("pill", state="ask", text=question, level=0)
        answer = super().ask(question)
        emit("pill", state="thinking", text="", level=0)
        return answer

    def listen(self, source="mic"):
        super().listen(source)
        emit("listening", on=self.listening)

    def hush(self):
        super().hush()
        emit("listening", on=False)

    def hear(self, event):
        if event["event"] in ("error", "died"):
            emit("listening", on=False)   # before the explanation, which must stay on the window
            print(f"speech: {event['text']}", file=sys.stderr, flush=True)
            if "no target node" in event["text"]:
                event = event | {"text": say("no microphone was found", "nenhum microfone foi encontrado")}
        super().hear(event)

    def carry_out(self, text, early=None, jobs=()):
        emit("request", text=text)
        self.hands.missed = False
        ok, words = super().carry_out(text, early, jobs)
        usage = self.agent.brain.usage
        emit("result", ok=ok, text=words, seconds=round(self.seconds, 1), tokens=usage.tokens - self.tokens_before,
             dollars=self.spent() if usage.priced else None)
        if self.hands.missed:
            self.ended("share-ended")   # the person stopped the sharing in GNOME's top bar: that means stop
        return ok, words


def check_planner(brain):
    """Finds a wrong key or a server that is off now, not in the middle of the show."""
    if not brain.available:
        raise Fatal("no-key")
    try:
        status = brain.client.get("models", timeout=10).status_code
    except httpx.HTTPError as e:
        raise Fatal(f"planner-offline: {e or type(e).__name__}") from e
    if status in (401, 403):
        raise Fatal("bad-key")


def say(en, pt):
    return pt if config.PORTUGUESE else en


def share(show):
    """GNOME's dialog, at every start: which screen to control.

    GNOME always shows "Allow Remote Interaction" off. A helper turns it on, once, so the person only
    clicks a monitor and presses Share. If the helper cannot, the pill asks for the switch too.
    """
    # The shortcut starts without the dialog when GNOME remembered the last choice. The play button always asks.
    again = os.environ.get("POMBA_REMEMBER") == "1" and show.hands.tokens.load() is not None
    if not again:
        show.hands.tokens.forget()
    emit("step", id="screen", state="wait")

    def instruct():
        if again:
            time.sleep(1.5)     # GNOME forgot the choice and asks after all
            if show.hands.session is not None:
                return
        show.bridge.pill("ask", say("Click the monitor to control, then press Share",
                                    "Clique no monitor que vou controlar e aperte Compartilhar"), "", 0.0)
    threading.Thread(target=instruct, daemon=True).start()
    helper = subprocess.Popen(["/usr/bin/python3", "-I", str(Path(__file__).with_name("switch_on.py")), "60"],
                              stdout=subprocess.PIPE, stderr=sys.stderr, text=True)

    def switched():
        if helper.stdout.read().strip() != "on" and show.hands.session is None:
            print("sharing: could not turn the switch on", file=sys.stderr, flush=True)
            show.bridge.pill("ask", say('Turn on "Allow Remote Interaction", click a monitor, press Share',
                                        'Ligue "Permitir interação remota", clique num monitor e aperte Compartilhar'), "", 0.0)
    threading.Thread(target=switched, daemon=True).start()
    try:
        with show.turn:
            show.hands.open(ask=True)
    except Exception as e:     # Dexter has several kinds of refusal, some not its PermissionMissing
        print(f"sharing: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        raise Fatal(reason(str(e))) from e
    finally:
        helper.kill()
        if not again:
            show.bridge.pill("idle")
    time.sleep(0.3)   # the fade-out must end before the next text can show
    emit("step", id="screen", state="ok")


def reason(error):
    if "did not grant both" in error:
        return "switch-off"
    if "cancelled" in error:
        return "share-cancelled"
    if "shared 0 streams" in error:
        return "no-monitor"     # Share works with only the switch on, and then no screen comes
    return "share-failed"


def connect_mouse(show):
    """The slowest part. Everything else already works while it loads."""
    if not show.mouse:
        return
    if show.hands.tokens.load() is None:
        # Connecting the model opens the screen again, which needs GNOME to remember the answer.
        show.mouse.close()
        show.mouse = show.hands.server = None
        emit("mouse", state="forgotten")
        return
    emit("mouse", state="wait")
    ready = show.mouse.ready.wait(120)
    if ready:
        try:
            with show.turn:
                show.hands.open()   # reconnects with the model, so never during a request
            ready = show.hands.wait_mouse()
        except (PermissionMissing, HandsError) as e:
            print(f"mouse: {e}", file=sys.stderr, flush=True)
            ready = False
    emit("mouse", state="ok" if ready else "fail")


def start(show):
    session = uuid.uuid4().hex[:12]
    show.agent.brain.usage.record = lambda *numbers: spending.record(session, *numbers)
    emit("session", id=session)
    emit("step", id="planner", state="wait")
    check_planner(show.agent.brain)
    emit("step", id="planner", state="ok")
    share(show)
    if not show.ears.ready.wait(180):
        raise Fatal("speech-failed")
    emit("step", id="speech", state="ok")
    show.grab()
    emit("ready")
    show.listen()
    connect_mouse(show)


def main():
    done = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: done.set())
    show, failed = None, []

    def end(why):
        if not done.is_set():
            failed.append(why)
            emit("fatal", text=why)
            done.set()

    def run():
        try:
            start(show)
        except Fatal as e:
            failed.append(str(e))
        except (HandsError, BridgeError) as e:
            failed.append(str(e))
        except Exception as e:
            failed.append(f"{type(e).__name__}: {e}")
        if failed:
            end(failed[0])

    def obey():
        for line in orders:
            message = json.loads(line)
            order = message.get("do")
            if order == "run" and message.get("text"):    # a routine started from the app's Routines tab
                show.requests.put((str(message["text"])[:200], None, []))   # what is being said now stays apart
            elif order == "listen" and not show.listening:
                show.listen()
            elif order == "hush" and show.listening:
                show.hush()
            elif order == "stop":
                show.stop()
            elif order == "quit":
                break
        done.set()

    try:
        Bridge(claim=False).close()     # finds an old extension before anything starts
        forget_listed_permissions()
        show = Show(config.load(), load_aliases(), say=lambda text: print(text, file=sys.stderr, flush=True))
    except BridgeMissing:
        emit("fatal", text="no-extension")
        return 1
    except NotAllowed as e:
        print(f"bridge: {e}", file=sys.stderr, flush=True)
        emit("fatal", text="not-allowed")
        return 1
    except BridgeError as e:
        print(f"bridge: {e}", file=sys.stderr, flush=True)
        emit("fatal", text="old-extension" if "old version" in str(e) else "bridge-taken")
        return 1
    show.ended = end
    threading.Thread(target=obey, daemon=True).start()
    threading.Thread(target=run, daemon=True).start()
    done.wait()
    # Never hang on the way out: the window is waiting, and the microphone must go off.
    threading.Timer(12, lambda: os._exit(1)).start()
    show.ears.close()      # first: closing the rest can wait on GNOME's permission dialog
    if show.mouse:
        show.mouse.close()
    threading.Timer(3, lambda: os._exit(bool(failed))).start()
    show.close()
    sys.stderr.flush()
    os._exit(1 if failed else 0)


if __name__ == "__main__":
    sys.exit(main())
