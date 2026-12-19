"""Records the test sentences with OpenAI's voices, once. Costs less than a cent."""
import json, subprocess, sys
from pathlib import Path
import httpx
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pombagira import config

HERE = Path(__file__).parent / "voice"
SENTENCES = json.loads((HERE / "sentences.json").read_text())
for name, (voice, text) in SENTENCES.items():
    wav = HERE / f"{name}.wav"
    if wav.exists():
        continue
    r = httpx.post("https://api.openai.com/v1/audio/speech", timeout=60,
                   headers={"Authorization": f"Bearer {config.secret('OPENAI_API_KEY')}"},
                   json={"model": "gpt-4o-mini-tts", "voice": voice, "input": text, "response_format": "wav",
                         "instructions": "Speak naturally and casually, at normal pace, as if giving an order to an assistant."})
    if r.status_code != 200:
        sys.exit(f"{r.status_code}: {r.text[:300]}")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "-", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav], input=r.content, check=True)
    print("made", wav.name)
