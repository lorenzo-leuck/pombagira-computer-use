"""Streams audio files through the speech model. Usage: check_speech.py LANG FILE [LANG FILE ...]"""
import statistics, sys, time
from threading import Thread
import torch
from transformers import AutoModelForRNNT, AutoProcessor, TextIteratorStreamer
from transformers.audio_utils import load_audio

MODEL = "nvidia/nemotron-3.5-asr-streaming-0.6b"
t = time.perf_counter()
processor = AutoProcessor.from_pretrained(MODEL)
model = AutoModelForRNNT.from_pretrained(MODEL, device_map="cuda:0")
print(f"loaded in {time.perf_counter() - t:.1f} s")
processor.set_num_lookahead_tokens(3)
print(f"built-in delay at this setting: {processor.streaming_latency_ms} ms")
fe = processor.feature_extractor
rate, hop, n_fft = fe.sampling_rate, fe.hop_length, fe.n_fft

def stream(path, language):
    audio = load_audio(path, sampling_rate=rate)
    options = dict(sampling_rate=rate, is_streaming=True, language=language, return_tensors="pt")
    first = processor(audio[: processor.num_samples_first_audio_chunk], is_first_audio_chunk=True, **options).to(model.device, dtype=model.dtype)
    steps = []

    def chunks():
        last = time.perf_counter()
        yield first.input_features[:, : processor.num_mel_frames_first_audio_chunk, :]
        mel = processor.num_mel_frames_first_audio_chunk
        start = mel * hop - n_fft // 2
        while (end := start + processor.num_samples_per_audio_chunk) < audio.shape[0]:
            now = time.perf_counter(); steps.append((now - last) * 1000); last = now
            yield processor(audio[start:end], is_first_audio_chunk=False, **options).to(model.device, dtype=model.dtype).input_features
            mel += processor.num_mel_frames_per_audio_chunk
            start = mel * hop - n_fft // 2

    out = TextIteratorStreamer(processor.tokenizer, skip_special_tokens=True)
    thread = Thread(target=model.generate, kwargs={**first, "input_features": chunks(), "streamer": out})
    thread.start()
    text = "".join(out)
    thread.join()
    return text.strip(), steps[1:], len(audio) / rate

pairs = list(zip(sys.argv[1::2], sys.argv[2::2]))
stream(pairs[0][1], pairs[0][0])  # warm-up
for language, path in pairs:
    text, steps, seconds = stream(path, language)
    print(f"  [{language}] {seconds:.1f} s of audio: {text!r}")
    print(f"      work per chunk: median {statistics.median(steps):.0f} ms, slowest {max(steps):.0f} ms")
print(f"GPU memory: {torch.cuda.max_memory_allocated() / 1e9:.1f} GB")
