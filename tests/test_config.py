"""What the app checks about the computer before it starts."""
from pathlib import Path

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
    monkeypatch.setattr(config, "DATA", tmp_path / "now")
    monkeypatch.setattr(config, "VENVS", tmp_path / "now" / ".venvs")
    assert not config.moved()                                   # nothing installed yet
    venvs = tmp_path / "now" / ".venvs"
    (venvs / "app/bin").mkdir(parents=True)
    (venvs / "app/bin/pytest").write_text(f"#!{tmp_path}/before/.venvs/app/bin/python\nimport sys\n")
    assert config.moved()                                       # an install from before .venvs/.root
    (venvs / ".root").write_text(f"{tmp_path / 'now'}\n")
    assert not config.moved()
    (venvs / ".root").write_text(f"{tmp_path / 'before'}\n")
    assert config.moved()


def test_downloads_go_to_the_project_when_it_can_be_written(tmp_path):
    assert config.data_folder(tmp_path, {"HOME": "/home/ana"}) == tmp_path


def test_downloads_go_to_the_users_data_folder_when_the_project_is_read_only(tmp_path):
    tmp_path.chmod(0o555)          # like /opt/pombagira after the package installed it
    try:
        assert config.data_folder(tmp_path, {"HOME": "/home/ana"}) == Path("/home/ana/.local/share/pombagira")
        assert config.data_folder(tmp_path, {"HOME": "/home/ana", "XDG_DATA_HOME": "/d"}) == Path("/d/pombagira")
        assert config.data_folder(tmp_path, {"POMBA_DATA": "/x"}) == Path("/x")
    finally:
        tmp_path.chmod(0o755)


def test_the_scripts_choose_the_same_folder(tmp_path):
    import subprocess
    tmp_path.chmod(0o555)
    try:
        out = subprocess.run(["bash", "-c", f'ROOT="{tmp_path}"; . "{config.ROOT}/scripts/data-dir.sh"; echo "$DATA"'],
                             capture_output=True, text=True, env={"HOME": "/home/ana", "PATH": "/usr/bin:/bin"}).stdout
        assert out.strip() == str(config.data_folder(tmp_path, {"HOME": "/home/ana"})) == "/home/ana/.local/share/pombagira"
    finally:
        tmp_path.chmod(0o755)
