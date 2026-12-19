import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/pombagira"))
from answers import Word, decide  # noqa: E402

PT, EN = "A minha resposta é ", "My answer is "


@pytest.mark.parametrize("a, b, answer", [
    ("Sim Sim", "Sim", "yes"), ("sim", "", "yes"), ("yes yes", "yes", "yes"), ("", "yes", "yes"),
    ("Não não", "no", "no"), ("", "no", "no"), ("no", "", "no"), ("", "", None),
    ("sim", "no", None), ("guês", "yes", None), ("sin", "scene", None), ("stop", "stop", None)])
def test_both_hearings_must_fit(a, b, answer):
    assert decide(PT + a, EN + b) == answer


def test_a_lost_beginning_is_no_answer():
    assert decide("Sim", EN + "yes") is None


def test_cutting_one_word():
    rng = np.random.default_rng(0)
    noise = lambda n: [rng.normal(0, 0.001, 640).astype(np.float32) for _ in range(n)]
    voice = lambda n: [rng.normal(0, 0.05, 640).astype(np.float32) for _ in range(n)]

    def words(blocks):
        cutter = Word()
        return [w for b in blocks if (w := cutter.feed(b)) is not None]
    assert len(words(noise(50))) == 0
    (word,) = words(noise(20) + voice(8) + noise(20))
    assert 0.6 < len(word) / 16000 < 1.0
    assert len(words(noise(20) + voice(60) + noise(20))) == 0       # a sentence
    assert len(words(noise(20) + voice(1) + noise(20))) == 0        # a click
