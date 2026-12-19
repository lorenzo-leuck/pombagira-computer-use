"""Settings and files changed directly. Never touches the real settings: the system is pretended."""
import pytest

from pombagira import system
from pombagira.gate import Gate
from pombagira.system import SystemRefused


class Settings:
    """gsettings and wpctl, pretended."""

    def __init__(self, stuck=False):
        self.values, self.stuck, self.volume, self.muted = {}, stuck, 0.5, False

    def __call__(self, *command, timeout=5):
        if command[:2] == ("gsettings", "set") and not self.stuck:
            self.values[command[2:4]] = command[4]
        if command[:2] == ("gsettings", "get"):
            return self.values.get(command[2:4], "'default'")
        if command[:2] == ("wpctl", "set-volume"):
            self.volume = float(command[3])
        if command[:2] == ("wpctl", "set-mute"):
            self.muted = command[3] == "1"
        if command[:2] == ("wpctl", "get-volume"):
            return f"Volume: {self.volume:.2f}" + (" [MUTED]" if self.muted else "")
        return ""


def test_a_setting_is_changed_and_read_back():
    fake = Settings()
    assert system.setting("dark mode on", run=fake) == "dark mode is on now (checked)"
    assert fake.values[("org.gnome.desktop.interface", "color-scheme")] == "'prefer-dark'"
    assert system.setting("modo escuro desliga", run=fake) == "dark mode is off now (checked)"


def test_a_setting_that_does_not_change_is_said():
    with pytest.raises(SystemRefused, match="did not change"):
        system.setting("night light on", run=Settings(stuck=True))


def test_unknown_settings_point_to_the_settings_app():
    with pytest.raises(SystemRefused, match="open Settings"):
        system.setting("wallpaper blue", run=Settings())


def test_volume():
    fake = Settings()
    assert system.setting("volume 30", run=fake) == "the volume is 30% now (checked)"
    assert system.setting("volume mute", run=fake) == "the volume is 30% and muted now (checked)"


def test_files_are_created_renamed_moved_and_checked(tmp_path):
    (tmp_path / "Pictures" / "Trip").mkdir(parents=True)
    (tmp_path / "Pictures" / "beach.jpg").write_bytes(b"jpg")
    assert system.file("folder ~/Pictures/Old", home=tmp_path) == "created the folder ~/Pictures/Old (checked)"
    assert (tmp_path / "Pictures/Old").is_dir()
    said = system.file(f"rename {tmp_path}/Pictures/beach.jpg -> praia", home=tmp_path)
    assert (tmp_path / "Pictures/praia.jpg").exists() and "kept its .jpg ending" in said
    system.file("move Pictures/praia.jpg -> ~/Pictures/Trip", home=tmp_path)
    assert (tmp_path / "Pictures/Trip/praia.jpg").exists() and not (tmp_path / "Pictures/praia.jpg").exists()
    system.file("copy ~/Pictures/Trip -> ~/Pictures/Old", home=tmp_path)
    assert (tmp_path / "Pictures/Old/Trip/praia.jpg").exists()


def test_files_are_never_overwritten_and_stay_at_home(tmp_path):
    (tmp_path / "a.txt").write_text("a")
    (tmp_path / "b.txt").write_text("b")
    with pytest.raises(SystemRefused, match="already exists"):
        system.file("rename ~/a.txt -> b.txt", home=tmp_path)
    with pytest.raises(SystemRefused, match="outside the home folder"):
        system.file("trash /etc/hosts", home=tmp_path)
    with pytest.raises(SystemRefused, match="outside the home folder"):
        system.file("folder ~/../escape", home=tmp_path)
    assert (tmp_path / "b.txt").read_text() == "b"


def test_a_missing_folder_lists_the_real_names(tmp_path):
    (tmp_path / "Documents").mkdir()
    with pytest.raises(SystemRefused, match="Folders in the home folder: Documents"):
        system.file("folder ~/Documentos/Notas", home=tmp_path)


def test_trash_checks_the_file_is_gone(tmp_path):
    (tmp_path / "old.pdf").write_text("x")
    said = system.file("trash ~/old.pdf", home=tmp_path, trash=lambda p: p.unlink())
    assert "trash" in said and not (tmp_path / "old.pdf").exists()


def test_trash_asks_first_and_other_file_changes_do_not():
    gate = Gate()
    assert gate.review("file", "trash ~/old.pdf", None) == "Move ~/old.pdf to the trash?"
    assert gate.review("file", "folder ~/Documents/New", None) is None


def test_save_target_and_the_saved_file(tmp_path):
    import time
    (tmp_path / "Documents" / "Work").mkdir(parents=True)
    folder, name, parts = system.save_target("~/Documents/Work/compras", home=tmp_path)
    assert (folder, name, parts) == ((tmp_path / "Documents/Work").resolve(), "compras", ("Documents", "Work"))
    with pytest.raises(SystemRefused, match="Folders in the home folder: Documents"):
        system.save_target("~/Documentos/compras", home=tmp_path)
    since = time.time() - 1
    assert system.saved(folder, "compras", since) is None
    (folder / "compras-old.txt").write_text("other file")
    assert system.saved(folder, "compras", since) is None
    (folder / "compras.txt").write_text("rice")
    assert system.saved(folder, "compras", since).name == "compras.txt"


def test_the_folder_map_shows_one_level_inside(tmp_path):
    (tmp_path / "Pictures" / "Trip").mkdir(parents=True)
    (tmp_path / "Documents").mkdir()
    (tmp_path / ".cache").mkdir()
    for n in range(10):
        (tmp_path / "Music" / f"a{n}").mkdir(parents=True)
    assert system.folder_map(tmp_path) == \
        "Documents, Music (a0, a1, a2, a3, a4, a5, a6, a7, +2 more), Pictures (Trip)"
