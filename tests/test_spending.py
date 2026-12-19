from pombagira import config, spending
from pombagira.brain import Usage


def test_every_answer_is_kept_with_its_price(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path / "new")
    usage = Usage()
    usage.record = lambda *numbers: spending.record("one", *numbers)
    usage.add("gpt-6-luna", "priority", 1_000_000, 1_000_000, 100_000)   # twice (0.10 + 0.01 + 0.05)
    usage.add("gpt-6-luna", "default", 1_000_000, 0, 0)
    usage.record = lambda *numbers: spending.record("two", *numbers)
    usage.add("my-own-model", "", 500, 0, 20)
    sums = spending.summary("one")
    assert round(sums["session"]["dollars"], 6) == 0.42 == round(usage.dollars, 6)
    assert (sums["session"]["calls"], sums["session"]["input"], sums["session"]["output"]) == (2, 3_000_000, 100_000)
    assert sums["today"] == sums["month"] == sums["total"]
    assert sums["total"]["calls"] == 3 and sums["total"]["unpriced"] == 1
    assert usage.tokens == 3_100_520
    assert {s["id"]: s["unpriced"] for s in spending.sessions()} == {"one": 0, "two": 1}
    assert spending.summary(None)["session"]["calls"] == 0
    assert (tmp_path / "new/spending.db").stat().st_mode & 0o777 == 0o600


def test_a_broken_file_never_stops_a_request(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(config, "HOME", tmp_path)
    (tmp_path / "spending.db").write_text("this is not a database, " * 100)
    spending.record("one", "gpt-6-luna", 1, 0, 1, 0.1)
    assert "spending:" in capsys.readouterr().err
