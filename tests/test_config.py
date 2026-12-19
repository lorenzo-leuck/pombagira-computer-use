"""What the app checks about the computer before it starts."""
from pombagira import config


def test_gnome_versions_come_from_the_extension():
    assert config.shells() == [49, 50, 51]
    assert config.shell_supported("51.0") and config.shell_supported("49.3") and config.shell_supported("50.beta")
    assert not config.shell_supported("48.2") and not config.shell_supported("52.alpha")
    assert config.shell_supported("")          # unknown: GNOME itself decides


def test_an_nvidia_card_is_seen_by_its_driver(tmp_path, monkeypatch):
    monkeypatch.setenv("POMBA_NVIDIA_PROC", str(tmp_path / "version"))
    assert not config.nvidia()
    (tmp_path / "version").write_text("NVRM version: 580")
    assert config.nvidia()


def test_a_moved_project_is_noticed(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path / "now")
    assert not config.moved()                                   # nothing installed yet
    venvs = tmp_path / "now" / ".venvs"
    (venvs / "app/bin").mkdir(parents=True)
    (venvs / "app/bin/pytest").write_text(f"#!{tmp_path}/before/.venvs/app/bin/python\nimport sys\n")
    assert config.moved()                                       # an install from before .venvs/.root
    (venvs / ".root").write_text(f"{tmp_path / 'now'}\n")
    assert not config.moved()
    (venvs / ".root").write_text(f"{tmp_path / 'before'}\n")
    assert config.moved()
