"""The installation scripts, stopped at bad moments. Nothing is downloaded: git, uv and gsettings are stand-ins."""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "scripts/download-models.sh").read_text()
UUID = "bridge@pombagira.local"


def status(models):
    out = subprocess.run([ROOT / "scripts/download-models.sh", "--status"], env=os.environ | {"MODELS_DIR": str(models)},
                         capture_output=True, text=True, check=True).stdout
    return {name: (int(have), int(total)) for name, have, total in map(str.split, out.splitlines())}


def test_a_model_that_was_not_checked_is_not_installed(tmp_path):
    repo, rev = (re.search(rf"^SPEECH_{k}=(\S+)", SCRIPT, re.M)[1] for k in ("REPO", "REV"))
    folder = tmp_path / "hub" / f"models--{repo.replace('/', '--')}" / "snapshots" / rev
    folder.mkdir(parents=True)
    files = re.search(r"^SPEECH_FILES='\n(.*?)'", SCRIPT, re.M | re.S)[1].splitlines()
    for line in files:
        _sha, size, path = line.split()
        with open(folder / (path + (".part" if path == "model.safetensors" else "")), "wb") as f:
            f.truncate(int(size))       # sparse: takes no space
    have, total = status(tmp_path)["speech"]
    assert have == total - 1
    (folder / "model.safetensors.part").rename(folder / "model.safetensors")
    have, total = status(tmp_path)["speech"]
    assert have == total


@pytest.mark.parametrize("users_copy, stays", [(None, False), ("same", True), ("older", False)])
def test_the_copy_gnome_is_using_is_not_removed(tmp_path, users_copy, stays):
    ours = ROOT / "gnome-extension" / UUID
    system, data = tmp_path / "system", tmp_path / "data"
    shutil.copytree(ours, system / "gnome-shell/extensions" / UUID)
    mine = data / "gnome-shell/extensions" / UUID
    if users_copy:
        shutil.copytree(ours, mine)
        if users_copy == "older":
            meta = json.loads((mine / "metadata.json").read_text())
            (mine / "metadata.json").write_text(json.dumps(meta | {"version": meta["version"] - 1}, indent=2))
    # The part that chooses the copy, without the parts that change GNOME's settings.
    script = (ROOT / "scripts/install-extension.sh").read_text()
    part = script[script.index("version() {"):script.index("\nset_enabled on\n")]
    out = subprocess.run(["bash", "-euc", f'ROOT="{ROOT}" UUID="{UUID}" DEST="{mine}"\n{part}\necho "$DEST"'],
                         env=os.environ | {"XDG_DATA_DIRS": str(system)}, capture_output=True, text=True, check=True).stdout.strip()
    assert mine.exists() == stays
    assert out == str(mine if stays else system / "gnome-shell/extensions" / UUID)


def test_a_clone_of_dexter_cut_off_halfway_is_made_again(tmp_path):
    source = tmp_path / "source"
    git = lambda *a, cwd=source: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=cwd, check=True,
                                                capture_output=True, text=True).stdout.strip()
    source.mkdir()
    git("init", "-q")
    (source / "file").write_text("whole")
    git("add", ".")
    git("commit", "-qm", "one")
    commit = git("rev-parse", "HEAD")
    broken = tmp_path / "vendor/dexter/.git"
    broken.mkdir(parents=True)
    script = (ROOT / "scripts/setup.sh").read_text()
    part = script[script.index("  if ! git -C vendor/dexter"):script.index('  echo "== dexter-server')]
    part = part.replace("https://github.com/Steelman-Labs/dexter", str(source))
    for _ in range(2):      # and a second run leaves it alone
        subprocess.run(["bash", "-euc", f'DEXTER_COMMIT="{commit}"\n{part}'], cwd=tmp_path, check=True, capture_output=True)
        assert (tmp_path / "vendor/dexter/file").read_text() == "whole"
    assert len(list((tmp_path / "vendor").iterdir())) == 2       # the broken one was put aside, once
