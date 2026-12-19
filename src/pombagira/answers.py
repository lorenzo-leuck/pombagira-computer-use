"""Hears a lone "yes", "no", "sim" or "não".

The speech model is made for sentences and drops single short words almost every time. So the word is
put behind a recorded "A minha resposta é" and "My answer is", and the model hears a whole sentence.
Used only while a question is open. Runs in the speech environment, so it imports nothing of ours.
"""

import re
import sys
import unicodedata
import wave
from pathlib import Path

import numpy as np

RATE = 16000
DATA = Path(__file__).resolve().parents[2] / "data"
LONGEST = 1.6      # seconds of voice. Longer is a sentence, which the model hears by itself
QUIET = 0.36       # seconds of silence that end the word


def plain(text):
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    return re.sub("[^a-z]+", " ", text).split()


def level(sound):
    """The same loudness for every microphone."""
    return sound / max(1e-6, float(np.abs(sound).max())) * 0.6


def trim(sound):
    """The word with a tenth of a second around it."""
    step = RATE // 50
    loud = np.array([np.sqrt(np.mean(sound[i:i + step] ** 2)) for i in range(0, len(sound) - step + 1, step)])
    where = np.flatnonzero(loud > loud.max() * 0.08)
    return sound[max(0, where[0] * step - RATE // 10):(where[-1] + 1) * step + RATE // 10] if len(where) else sound


def decide(portuguese, english):
    """Both hearings must fit together. Anything unclear is no answer, and the question stays open."""
    a, b = plain(portuguese), plain(english)
    if a[:4] != ["a", "minha", "resposta", "e"] or b[:3] != ["my", "answer", "is"]:
        return None
    a, b = set(a[4:]), set(b[3:])
    yes, no = {"sim", "yes"}, {"nao", "no"}
    if (a <= no and a or b == {"no"}) and not (a | b) & yes:
        return "no"
    if a and a <= yes and b <= yes | {"sin", "sing", "seem", "scene", "seen", "see", "c"} or not a and b == {"yes"}:
        return "yes"
    return None


class Answers:
    def __init__(self, transcribe):
        self.transcribe = transcribe      # (sound, language) -> text
        self.before = {}
        for name in ("pt", "en"):
            with wave.open(str(DATA / f"answer-{name}.wav")) as f:
                sound = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768
            loud = np.flatnonzero(np.abs(sound) > np.abs(sound).max() * 0.05)
            self.before[name] = level(sound[loud[0]:loud[-1] + 1])

    def hear(self, word):
        """"yes", "no" or None. Takes about half a second, or one when the first try hears nothing."""
        word, rest = level(trim(word)), lambda seconds: np.zeros(int(RATE * seconds), np.float32)
        answer = None
        for gap, times in ((0.1, 3), (0.2, 2)):
            heard = [self.transcribe(np.concatenate(
                [rest(0.3), self.before[name], rest(gap)] + [word, rest(0.15)] * n + [rest(1.2)]), language)
                for name, language, n in (("pt", "pt-BR", times), ("en", "en-US", 1 if times == 3 else 2))]
            answer = decide(*heard)
            print(f"answer: {answer} from {heard}, {len(word) / RATE:.1f} s", file=sys.stderr, flush=True)
            if answer or len(plain(heard[0])) > 4 or len(plain(heard[1])) > 3:
                break    # something else was said
        return answer


class Word:
    """Cuts one short word out of the sound, by loudness alone."""

    def __init__(self):
        self.floor, self.blocks, self.voiced, self.quiet, self.peak = None, [], 0, 0.0, 0.0

    def feed(self, block):
        """Returns the word as sound when it just ended, else None."""
        loud = float(np.sqrt(np.mean(block ** 2)))
        seconds = len(block) / RATE
        if self.floor is None:
            self.floor = loud
        # A breath or an echo after the word is much quieter than the word.
        voice = loud > max(3 * self.floor, 3e-4, 0.12 * self.peak)
        if not voice:
            self.floor = 0.9 * self.floor + 0.1 * loud
        self.blocks.append(block)
        if voice:
            self.voiced, self.quiet, self.peak = self.voiced + 1, 0.0, max(self.peak, loud)
        elif self.voiced:
            self.quiet += seconds
        else:
            self.blocks = self.blocks[-4:]     # a little of what came before the voice
            return None
        if self.quiet < QUIET and len(self.blocks) * seconds < 6:
            return None
        sound, voiced = np.concatenate(self.blocks), self.voiced
        self.blocks, self.voiced, self.quiet, self.peak = [], 0, 0.0, 0.0
        length = len(sound) / RATE - QUIET
        return sound if voiced >= 3 and length < LONGEST else None
