"""Turns microphone sound into text while the person is still talking: on an NVIDIA card if there is one,
else on the processor (slower, but still faster than speech on a recent one).

Runs in its own environment (.venvs/speech). Sound never leaves this computer and is
never written to disk. One JSON request per line in, one JSON event per line out:

  in   {"do": "start", "source": "mic" | file path}    {"do": "stop"}
       {"do": "question", "open": true | false}   while open, a lone yes or no is heard too
  out  ready | partial (text so far) | final (whole sentence) | level | stopped | error
"""

import argparse
import ctypes
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import wave

# Before anything else: other programs of this user may not read this process (it never asks a
# portal, which would need to), and the engine's orders and our words travel over a socket nobody
# can open through /proc (a pipe can be opened there and written to: fake words would then be taken
# for the person's).
ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)      # PR_SET_DUMPABLE, 0
ORDERS = os.fdopen(os.dup(0), "r", encoding="utf-8")
OUT = os.fdopen(os.dup(1), "w", encoding="utf-8")
_nothing = os.open(os.devnull, os.O_RDWR)
os.dup2(_nothing, 0)
os.dup2(2, 1)       # libraries that print must not reach the engine
os.close(_nothing)

import numpy as np
import torch
from transformers import AutoModelForRNNT, AutoProcessor
from transformers.generation.streamers import BaseStreamer

from answers import Answers, Word

MODEL = "nvidia/nemotron-3.5-asr-streaming-0.6b"
RATE = 16000
BLOCK = 640                  # 40 ms
PREROLL = RATE * 6 // 10     # kept from just before the voice starts
AHEAD = 0.4                    # seconds before the end of a sentence when "pause" tells that it may be over
LEAD = RATE * 4 // 10        # silence put before every sentence
HARD_PAUSE = 1.8             # no new words for this long always ends the sentence
MAX_SENTENCE = 60            # seconds

out_lock = threading.Lock()


def emit(kind, **data):
    with out_lock:
        print(json.dumps({"event": kind} | data, ensure_ascii=False), file=OUT, flush=True)


class Text(BaseStreamer):
    """Collects tokens and reports the sentence so far."""

    def __init__(self, tokenizer, on_text):
        self.tokenizer, self.on_text, self.tokens, self.text = tokenizer, on_text, [], ""

    def put(self, value):
        self.tokens.extend(value.reshape(-1).tolist())
        text = self.tokenizer.decode(self.tokens, skip_special_tokens=True).strip()
        if text != self.text:
            self.text = text
            self.on_text(text)

    def end(self):
        pass


class Microphone:
    """Yields 40 ms blocks from the default microphone, or from a WAV file at real speed."""

    def __init__(self, source):
        self.source, self.stopped = source, threading.Event()
        self.process, self.busy = None, True

    def stop(self):
        self.stopped.set()
        if self.process:
            self.process.terminate()

    def blocks(self):
        if self.source == "mic":
            # The sound comes over a socket too: through a pipe, another program could speak for the person.
            ours, theirs = socket.socketpair()
            self.process = subprocess.Popen(
                ["pw-record", "--raw", "--rate", str(RATE), "--channels", "1", "--format", "s16", "--latency", "20ms", "-"],
                stdin=subprocess.DEVNULL, stdout=theirs, stderr=subprocess.PIPE)
            theirs.close()
            sound = ours.makefile("rb")
            ours.close()
            while not self.stopped.is_set():
                data = sound.read(BLOCK * 2)
                if len(data) < BLOCK * 2:
                    if not self.stopped.is_set():
                        why = self.process.stderr.read().decode(errors="replace").strip()
                        raise RuntimeError(f"the microphone stopped: {why or 'no sound device'}")
                    break
                yield np.frombuffer(data, np.int16).astype(np.float32) / 32768
            self.process.terminate()   # also when stop() came before the recorder existed
            self.process.wait()
            sound.close()
            return
        with wave.open(self.source) as f:
            if (f.getframerate(), f.getnchannels(), f.getsampwidth()) != (RATE, 1, 2):
                raise RuntimeError("test files must be 16 kHz mono WAV")
            sound = np.frombuffer(f.readframes(f.getnframes()), np.int16).astype(np.float32) / 32768
        start = time.perf_counter()
        n = 0
        while not self.stopped.is_set():   # silence follows the file, as with a real microphone
            block = sound[n * BLOCK:(n + 1) * BLOCK]
            yield np.pad(block, (0, BLOCK - len(block)))
            n += 1
            time.sleep(max(0, start + n * BLOCK / RATE - time.perf_counter()))


class Ears:
    def __init__(self, language, pause):
        self.language, self.pause = language, pause
        self.processor = AutoProcessor.from_pretrained(MODEL)
        self.model = AutoModelForRNNT.from_pretrained(MODEL, device_map="cuda:0" if torch.cuda.is_available() else "cpu")
        self.processor.set_num_lookahead_tokens(3)
        self.microphone, self.question = None, False
        self.answers = Answers(self.whole)
        self.sentence(iter([np.zeros(RATE, np.float32)]), lambda text: None)   # warm-up

    def whole(self, sound, language):
        """Transcribes a finished recording in one language."""
        before, self.language = self.language, language
        try:
            return self.sentence(iter(np.split(sound, range(BLOCK, len(sound), BLOCK))), lambda text: None)
        finally:
            self.language = before

    def features(self, sound, first):
        return self.processor(sound, is_first_audio_chunk=first, sampling_rate=RATE, is_streaming=True,
                              language=self.language, return_tensors="pt").to(self.model.device, dtype=self.model.dtype)

    def sentence(self, blocks, on_text):
        """Transcribes blocks until they end. Returns the text."""
        p = self.processor
        fe = p.feature_extractor
        # A little silence first: a voice that starts right away, like a quick "cola" after the shortcut,
        # otherwise loses its first sound and the model hears nothing at all.
        sound = np.zeros(LEAD, np.float32)
        for block in blocks:
            sound = np.concatenate([sound, block])
            if len(sound) >= p.num_samples_first_audio_chunk:
                break
        if len(sound) < p.num_samples_first_audio_chunk:
            sound = np.pad(sound, (0, p.num_samples_first_audio_chunk - len(sound)))
        first = self.features(sound[:p.num_samples_first_audio_chunk], True)

        def chunks():
            nonlocal sound
            yield first.input_features[:, :p.num_mel_frames_first_audio_chunk, :]
            mel, dropped = p.num_mel_frames_first_audio_chunk, 0
            while True:
                start = mel * fe.hop_length - fe.n_fft // 2 - dropped
                end = start + p.num_samples_per_audio_chunk
                while len(sound) < end:
                    block = next(blocks, None)
                    if block is None:
                        return
                    sound = np.concatenate([sound, block])
                yield self.features(sound[start:end], False).input_features
                mel += p.num_mel_frames_per_audio_chunk
                if start > RATE:   # forget sound that is already transcribed
                    sound, dropped = sound[start:], dropped + start
        streamer = Text(p.tokenizer, on_text)
        with torch.inference_mode():
            self.model.generate(**{**first, "input_features": chunks(), "streamer": streamer})
        return streamer.text

    def listen(self, microphone):
        """Cuts the sound into sentences and transcribes each while it is spoken."""
        blocks = queue.Queue()
        failure = []

        def record():
            try:
                for block in microphone.blocks():
                    blocks.put(block)
            except Exception as e:
                failure.append(str(e))
            blocks.put(None)

        threading.Thread(target=record, daemon=True).start()
        before, ended, shown = [], False, 0

        while not ended:
            word, answer = Word() if self.question else None, []
            state = {"text": "", "told": "", "at": 0.0, "now": 0.0, "peak": 0.0, "quiet": 0.0}

            def until_pause():
                nonlocal ended, shown, before, word
                recent = list(before)   # the sentence starts a little before the voice did
                yield from recent
                while True:
                    block = blocks.get()
                    if block is None:
                        ended = True
                        yield np.zeros(RATE * 7 // 10, np.float32)   # lets the last word come out
                        return
                    loud = float(np.sqrt(np.mean(block ** 2)))
                    seconds = BLOCK / RATE
                    state["now"] += seconds
                    state["peak"] = max(state["peak"] * 0.998, loud)
                    # "Quiet" is judged against this voice, so any microphone level works.
                    state["quiet"] = state["quiet"] + seconds if loud < max(state["peak"] * 0.12, 1e-4) else 0.0
                    shown += 1
                    if shown % 3 == 0:
                        emit("level", value=round(min(1.0, loud * 12), 2))
                    if self.question != bool(word):
                        word = Word() if self.question else None
                    if word and (said := word.feed(block)) is not None:
                        answer.append(said)      # the model must finish this sentence first
                        before = []
                        return
                    recent.append(block)
                    recent = recent[-PREROLL // BLOCK:]
                    yield block
                    since_word = state["now"] - state["at"]
                    if state["text"] and state["text"] != state["told"] and state["quiet"] >= max(0.3, self.pause - AHEAD):
                        state["told"] = state["text"]      # probably the whole sentence: planning can start
                        emit("pause", text=state["text"])
                    if state["text"] and ((state["quiet"] >= self.pause and since_word >= self.pause / 2)
                                          or since_word >= HARD_PAUSE or state["now"] > MAX_SENTENCE):
                        before = []
                        return
                    if not state["text"] and state["now"] > 20:
                        before = recent   # restart now and then, so silence never piles up
                        return

            def on_text(text):
                state["text"], state["at"] = text, state["now"]
                emit("partial", text=text)

            text = self.sentence(until_pause(), on_text)
            if answer and (heard := self.answers.hear(answer[0])):
                text = heard
            if text:
                emit("final", text=text, quiet=round(state["quiet"], 2))
        if failure:
            emit("error", text=failure[0])
        emit("stopped")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--language", default="auto")
    parser.add_argument("--pause-ms", type=int, default=900)
    args = parser.parse_args()
    ears = Ears(args.language, args.pause_ms / 1000)
    emit("ready")
    jobs = queue.Queue()

    def obey():
        for line in ORDERS:
            ask = json.loads(line)
            now = ears.microphone
            if ask["do"] == "question":
                ears.question = ask["open"]
                continue
            if ask["do"] == "start" and not (now and now.busy and not now.stopped.is_set()):
                ears.microphone = Microphone(ask.get("source", "mic"))
                jobs.put(ears.microphone)
            elif ask["do"] == "stop" and now:
                now.stop()
        jobs.put(None)

    threading.Thread(target=obey, daemon=True).start()
    # Always the same thread: the GPU library keeps some memory for every thread that ever used it.
    while microphone := jobs.get():
        ears.listen(microphone)
        microphone.busy = False


if __name__ == "__main__":
    main()
