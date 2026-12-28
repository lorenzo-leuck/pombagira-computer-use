"""The show: listens, acts while you talk, asks before risky things, and stops at once."""

import queue
import threading
import time

from . import config, layout, learned, routines
from .agent import Agent, GaveUp, Refused, Stopped, language
from .apps import Ambiguous, NotFound, normalize
from .brain import BrainError
from .bridge import BridgeError, BridgeMissing, connect
from .commands import NotUnderstood, asks_back, asks_minimize_all, asks_screens
from .ears import Ears
from .early import Early, corrects
from .eyes import Eyes
from .hands import Hands, HandsError, MouseServer, SealedTokens, TakenOver
from .runner import by_app, describe, plan
from .words import has as has_word

STOP, ALLOW = "Escape", "<Super>Return"
REFUSE = "no"       # not a key: the "No" button of the stand-in's question. Unlike Esc, it leaves the microphone on
STOP_WORDS = {"stop", "cancel", "cancel that", "never mind", "nevermind", "stop it",
              "para", "pare", "cancela", "parar", "para tudo", "esquece"}
YES = {"yes", "yeah", "yep", "sim", "confirm", "confirma", "confirmo", "allow", "pode"}
NO = {"no", "nope", "nao", "don t", "dont"}
DOUBT = NO | {"but", "mas", "wait", "espera", "not", "nem", "stop", "para", "cancel", "cancela"}
ASK_SECONDS = 30
LONGEST = 150           # seconds one request may take, without the time spent asking. Then something hangs
LIVE = 600              # the same for one that waits for something, without the time spent watching
BREATH = 0.4            # no new words for this long: the last step of the sentence may start


def verdict(text):
    """What a sentence answers to a question: True, False or None. Only a short, plain yes counts."""
    words = normalize(text).split()
    if not words:
        return None
    if words[0] in NO or " ".join(words[:2]) in NO:
        return False
    return True if words[0] in YES and len(words) <= 4 and not DOUBT & set(words) else None


class Conductor:
    def __init__(self, settings=None, aliases=None, say=print, voice=True, mouse=None):
        self.settings = settings or config.load()
        self.aliases = aliases or {}
        self.say = say
        self.bridge = connect()
        wanted = (self.settings["mouse_model"] and config.nvidia()) if mouse is None else mouse   # no card: no mouse model
        self.mouse = MouseServer() if wanted else None
        self.hands = Hands(self.mouse, SealedTokens(self.bridge))
        self.eyes = Eyes()
        self.agent = Agent(self.bridge, self.hands, self.eyes, ask=self.ask, show=self.show, aliases=self.aliases,
                           log=lambda text: say(f"    {text}"), learn=self.settings["learn"])
        self.agent.esc_released = lambda: self.grab(stop=False)
        self.agent.esc_restored = lambda: self.grab()
        self.requests = queue.Queue()
        self.listening = False
        self.busy = False
        self.asking = None            # threading.Event while a question is open
        self.request = ""
        self.unrelated = False        # the person was already talking when the question came
        self.answer = False
        self.early = None
        self.early_jobs = []
        self.heard_at = time.monotonic()
        self.started = 0.0
        self.last_pill = 0.0
        self.partial = ""
        self.before = None            # what was spent before planning ahead for the sentence being said
        self.state = threading.RLock()
        self.turn = threading.Lock()  # held while a request runs, so the screen session is not replaced under it
        self.grabbed = None
        self.context = None
        self.voice, self.closed, self.away, self.resume = voice, False, False, False
        self.falls = []               # when the speech model crashed
        self.ears = self.new_ears() if voice else None
        self.bridge.on_key(self.key)
        self.bridge.on_presence(lambda here: threading.Thread(target=self.presence, args=(here,), daemon=True).start())
        threading.Thread(target=self.work, daemon=True).start()
        threading.Thread(target=self.watch, daemon=True).start()

    def new_ears(self):
        return Ears(self.hear, self.settings["language"], self.settings["pause_ms"])

    # ---- staying alive for hours

    def presence(self, here):
        """The screen was locked or unlocked. While locked, nothing listens and nothing runs."""
        with self.state:
            if here != self.away:
                return
            self.away, self.grabbed = not here, None
            was_listening = self.listening
        if not here:
            self.say("(the screen was locked, so I stopped listening)")
            self.resume = was_listening
            self.agent.stop()
            self.reply(False)
            if was_listening:
                self.hush()
        elif not self.closed:
            self.say("(the screen was unlocked)")
            self.grab()
            if self.resume:
                self.listen()

    def restart_ears(self):
        """After a crash of the speech model. Gives up when it keeps crashing."""
        now, was_listening = time.monotonic(), self.listening
        self.falls = [t for t in self.falls if now - t < 600] + [now]
        self.listening = False
        if self.closed or len(self.falls) > 3:
            return False
        self.say("(the speech model crashed, starting it again)")
        self.show("thinking", "One moment, I am starting my hearing again…")
        self.ears = self.new_ears()

        def back():
            if self.ears.ready.wait(120) and was_listening and not self.closed and not self.away:
                self.listen()
        threading.Thread(target=back, daemon=True).start()
        return True

    def watch(self):
        """Ends a request that hangs, so the next one can run."""
        while not self.closed:
            time.sleep(1)
            if self.asking or self.agent.watching:
                self.started_work = time.monotonic()
            elif self.busy and time.monotonic() - max(self.started, self.started_work) > (LIVE if self.agent.live else LONGEST):
                self.say("(this took too long, so I stopped it)")
                self.agent.stop()
                self.started_work = time.monotonic()

    started_work = 0.0

    # ---- shortcuts

    def grab(self, stop=True):
        """Takes the Esc key only while there is something to stop."""
        with self.state:
            if self.away:
                return
            keys = [self.settings["talk_key"]] if self.ears else []
            if stop and (self.listening or self.busy or self.asking):
                keys.append(STOP)
            if self.asking:
                keys.append(ALLOW)
            if keys != self.grabbed:
                try:
                    self.bridge.keys(keys)
                    self.grabbed = keys
                except (BridgeError, BridgeMissing):
                    self.grabbed = None   # tried again at the next change

    def key(self, accelerator):
        # Runs on the D-Bus reader's queue thread: answer fast, do the work elsewhere.
        threading.Thread(target=self._key, args=(accelerator,), daemon=True).start()

    def _key(self, accelerator):
        if accelerator == ALLOW:
            self.reply(True)
        elif accelerator == REFUSE:
            self.reply(False)
        elif accelerator == STOP:
            self.stop()
        elif accelerator == self.settings["talk_key"]:
            self.hush() if self.listening else self.listen()

    # ---- pill

    def show(self, state, text="", level=0.0):
        detail = []
        if self.busy:
            detail.append(f"{time.monotonic() - self.started:.1f} s")
            if self.spent():
                detail.append(f"${self.spent():.4f}")
        try:
            self.bridge.pill(state, text, " · ".join(detail), level)
        except (BridgeError, BridgeMissing):
            pass

    def spent(self):
        return self.agent.brain.usage.dollars - getattr(self, "dollars_before", 0.0)

    # ---- listening

    def listen(self, source="mic"):
        if not self.ears.ready.is_set():
            self.show("thinking", "Still loading the speech model…")
            return
        with self.state:
            self.listening, self.heard_at, self.partial = True, time.monotonic(), ""
            self.early, self.early_jobs = Early(self.aliases), []
            self.context = self.bridge.context()
        self.agent.brain.warm()
        self.ears.start(source)
        self.grab()
        self.show("listening", "Listening…")

    def hush(self):
        """Stops listening. A sentence in progress is still carried out."""
        self.listening = False
        self.ears.stop()
        self.grab()
        if not self.busy and not self.asking:
            self.show("idle")

    def hear(self, event):
        kind = event["event"]
        if kind == "level":
            if self.listening and not self.busy and not self.asking and time.monotonic() - self.last_pill > 0.08:
                self.last_pill = time.monotonic()
                self.show("listening", self.partial or "Listening…", event["value"])
            idle = self.settings["idle_seconds"]   # 0 means never
            if idle and self.listening and not self.busy and not self.asking and time.monotonic() - self.heard_at > idle:
                self.say("(silence, so I stopped listening)")
                self.hush()
        elif kind == "partial":
            self.heard_at = time.monotonic()
            self.partial = event["text"]
            if not self.busy and not self.asking:
                self.show("listening", self.partial, 0.3)
                self.start_early(self.partial)
                said = self.partial
                timer = threading.Timer(BREATH, lambda: self.partial == said and self.start_early(said, paused=True))
                timer.daemon = True
                timer.start()
        elif kind == "pause":
            if self.settings["think_ahead"]:
                threading.Thread(target=self.think_ahead, args=(event["text"],), daemon=True).start()
        elif kind == "final":
            self.heard_at = time.monotonic()
            self.partial = ""
            self.sentence(event["text"])
        elif kind == "died" and self.restart_ears():
            pass
        elif kind in ("error", "died"):
            self.listening = False
            self.grab()
            self.say(f"Speech problem: {event['text']}")
            self.show("error", "I cannot hear you: " + event["text"].splitlines()[-1][:80] if event["text"] else "Speech stopped")

    def start_early(self, partial, paused=False):
        with self.state:
            if self.busy or self.asking or not self.listening:
                return
            self.agent.cancelled.clear()   # nothing is running, so an earlier Stop is over
            steps = self.early.feed(partial, self.context, paused)
        for step in steps:
            self.say(f"    early: {describe(step)}")
            job = {"step": step, "error": None}

            def run(job=job):
                try:
                    self.agent.run_step(job["step"])
                except Exception as e:   # carried out again, or explained, with the whole sentence
                    job["error"] = str(e) or "stopped"

            job["thread"] = threading.Thread(target=run, daemon=True)
            job["thread"].start()
            self.early_jobs.append(job)

    def think_ahead(self, text):
        """The person paused and may be done: asks the planner now, about 0.4 s earlier. Nothing runs until they are."""
        def wanted():
            return (self.listening and not self.busy and not self.asking and not self.early_jobs and self.requests.empty()
                    and self.needs_planner(text) and not self.agent.waiting())
        with self.state:
            if self.busy or self.asking or not self.listening:
                return
            self.agent.cancelled.clear()   # nothing is running, so an earlier Stop is over
        usage = self.agent.brain.usage
        self.before = self.before or (usage.dollars, usage.tokens, usage.calls)
        try:
            self.agent.guess(text, wanted)
        except Exception as e:             # only a head start: the request itself will tell what is wrong
            self.say(f"    (could not plan ahead: {type(e).__name__}: {e})")

    def needs_planner(self, text):
        """False for what plain code answers, or what was learned."""
        words = normalize(text)
        if words in STOP_WORDS or len(words.split()) < 2 or self.apart(text) or asks_back(text) or asks_minimize_all(text):
            return False
        if self.agent.settings_learn and learned.ready(learned.key(text)):
            return False
        try:
            plan(text, self.bridge.context(), self.aliases)
            return corrects(text)
        except (NotUnderstood, NotFound, Ambiguous):
            return True

    def sentence(self, text):
        words = normalize(text)
        early, jobs = self.early, self.early_jobs
        self.early, self.early_jobs = Early(self.aliases), []
        if words in STOP_WORDS:
            self.stop(keep_listening=True)
            return
        if self.asking:
            answer, self.unrelated = None if self.unrelated else verdict(text), False
            if answer is not None:
                self.say(f"    (heard: {text})")
                self.reply(answer)
                if answer or len(words.split()) <= 4:
                    return   # after a longer no comes what to do instead
        elif not jobs and self.requests.empty() and not self.apart(text) and self.agent.add(text):
            self.started_work = time.monotonic()
            return
        self.requests.put((text, early, jobs))

    @staticmethod
    def apart(text):
        """Requests the planner does not know. They wait for their turn."""
        return bool(layout.asked(text) or asks_screens(text) or routines.steps_of(text) or has_word("routine", text))

    # ---- stopping and asking

    def stop(self, keep_listening=False):
        self.agent.stop()
        while not self.requests.empty():
            try:
                self.requests.get_nowait()
            except queue.Empty:
                break
        self.reply(False)
        if self.listening and not keep_listening:
            self.hush()
        self.say("Stopped.")
        self.show("error", "Stopped")

    def reply(self, yes):
        with self.state:
            if self.asking:
                self.answer = yes
                self.asking.set()

    def ask(self, question):
        with self.state:
            self.asking, self.answer = threading.Event(), False
            self.unrelated = bool(self.partial)
            waiting = self.asking
        self.grab()
        self.say(f"  ? {question}  [yes or no]")
        if self.ears:
            self.ears.question(True)
        try:
            hint = "Super+Enter · Esc"
            if self.listening:
                hint = ('Diga "sim" ou "não"' if "Portuguese" in language(self.request) or self.settings["language"].startswith("pt") else 'Say "yes" or "no"') + " · " + hint
            self.bridge.pill("ask", question, hint, 0.0)
            waiting.wait(ASK_SECONDS)
            return self.answer
        finally:
            with self.state:
                self.asking = None
            if self.ears:
                self.ears.question(False)
            self.grab()

    # ---- doing

    def work(self):
        while True:
            request = self.requests.get()
            if request is None:
                return
            self.carry_out(*request)

    def carry_out(self, text, early=None, jobs=()):
        """Runs one sentence. Returns (ok, closing words)."""
        with self.turn:
            return self._carry_out(text, early, jobs)

    def _carry_out(self, text, early, jobs):
        self.agent.cancelled.clear()
        self.agent.added = []
        self.request = text
        self.busy, self.started = True, time.monotonic()
        usage = self.agent.brain.usage
        self.dollars_before, self.tokens_before, calls_before = self.before or (usage.dollars, usage.tokens, usage.calls)
        self.before = None
        with self.agent.guessing:
            pass        # a guess that still reads the windows finishes first, and no other starts while busy
        self.say(f"> {text}")
        ok, words = False, ""
        try:
            self.grab()
            for job in jobs:
                job["thread"].join(20)
            done = [describe(j["step"]) for j in jobs if not j["error"]]
            # A window waiting for an answer comes first: "my drawing" is a file name there, not a drawing.
            answered = None if done else self.agent.answer(text)
            if answered is not None:
                words = answered
            elif not done and (way := asks_back(text)):
                page = self.agent.browse(way)
                pt = self.agent.portuguese(text)
                page = page and page.rsplit(" - ", 1)[0]      # without " - Google Chrome"
                if pt:
                    words = (f"{'Voltei' if way == 'back' else 'Avancei'} para: {page}" if page else
                             f"O navegador não tinha página {'anterior' if way == 'back' else 'seguinte'}")
                else:
                    words = f"{'Back' if way == 'back' else 'Forward'} to: {page}" if page else f"There was no page to go {way} to"
            elif not done and asks_minimize_all(text):
                count = self.agent.minimize_all()
                pt = self.agent.portuguese(text)
                words = (f"{count} janela{'s' * (count != 1)} minimizada{'s' * (count != 1)}" if pt else
                         f"Minimized {count} window{'s' * (count != 1)}")
            elif not done and (name := layout.asked(text)):
                words = layout.save(name, self.bridge.context(), self.agent.portuguese(text))
            elif not done and asks_screens(text):
                count = self.bridge.show_screens()
                pt = self.agent.portuguese(text)
                words = (f"Mostrando os números das {count} telas, da esquerda para a direita" if pt and count > 1 else
                         "Só há uma tela" if pt else
                         f"Showing the numbers of the {count} screens, from the left" if count > 1 else "There is only one screen")
            else:
                try:
                    if corrects(text):
                        raise NotUnderstood(text)   # the brain sorts out what was meant
                    context = self.bridge.context()
                    routine = None if jobs else routines.steps_of(text)
                    if routine:     # a layout like "VS Code on screen 1, the browser on screen 2" needs no model
                        steps = [s for part in routine for s in plan(part, context, self.aliases)]
                    else:
                        steps = plan(text, context, self.aliases)
                    failed = {id(j["step"]) for j in jobs if j["error"]}
                    if early:
                        early.released = [s for s in early.released if id(s) not in failed]
                        steps = early.remaining(steps)
                except (NotUnderstood, NotFound, Ambiguous):
                    self.show("thinking", text)
                    words = self.agent.think(text, done)
                else:
                    self.run_steps(steps)
                    words = ", ".join(done + [describe(s) for s in steps]) or "Done"
                    words = words[0].upper() + words[1:]
            ok = True
        except Stopped:
            words = "Stopped"
        except (TakenOver, Refused, GaveUp) as e:
            words = str(e)
        except (BrainError, BridgeError, BridgeMissing, HandsError) as e:
            words = str(e)
        except Exception as e:   # one bad request must not end the show
            words = f"unexpected problem: {type(e).__name__}: {e}"
        finally:
            left = self.agent.leftover()       # said when the request was already ending
            if words != "Stopped":
                for more in left:
                    self.requests.put((more, None, []))
            text = ". ".join([text, *self.agent.added])
            if words != "Stopped" and not self.agent.taken:
                try:
                    waiting = self.agent.note(text)
                except Exception:
                    waiting = None
                if waiting and waiting not in words:
                    # Closing an app that asks to save is not a failure: the person answers next.
                    words, ok = (waiting, True) if "still open" in words else (f"{words} {waiting}", ok)
            self.agent.history = (self.agent.history + [(text, words)])[-3:]
            seconds = self.seconds = time.monotonic() - self.started
            calls = self.agent.brain.usage.calls - calls_before
            self.say(f"  {'=' if ok else 'x'} {words}  ({seconds:.1f} s, {calls} model call{'s' * (calls != 1)}, ${self.spent():.5f})")
            self.show("done" if ok else "error", words)
            self.busy = False
            self.heard_at = time.monotonic()
            self.grab()
        return ok, words

    def run_steps(self, steps):
        errors = []

        def run(group):
            for step in group:      # one app's steps in order, so its windows end up where they were asked
                try:
                    self.agent.run_step(step)
                except Exception as e:
                    errors.append(e)

        if steps:
            self.show("acting", ", ".join(describe(s) for s in steps))
        threads = [threading.Thread(target=run, args=(g,), daemon=True) for g in by_app(steps)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if errors:
            raise errors[0]

    def close(self):
        self.closed = True
        self.requests.put(None)
        self.agent.stop()
        if self.ears:
            self.ears.close()
        self.hands.close()
        self.eyes.close()
        if self.mouse:
            self.mouse.close()
        try:
            self.bridge.keys([])
            self.bridge.pill("idle")
            self.bridge.release()
        except Exception:
            pass
        self.bridge.close()
