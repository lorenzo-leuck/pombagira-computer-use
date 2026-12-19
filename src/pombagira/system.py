"""Things done directly on the system instead of through the screen: settings, files and folders.

Faster than clicking, and each one is checked by reading the system back, so no picture is
needed to know that it worked. Everything stays inside the user's home folder.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

from . import config
from .apps import normalize

SETTINGS_FILE = config.ROOT / "data" / "settings.json"
ON = {"on", "enable", "enabled", "true", "yes", "liga", "ligar", "ligado", "ativa", "ativar", "ativado", "sim"}
OFF = {"off", "disable", "disabled", "false", "no", "desliga", "desligar", "desligado", "desativa", "desativar", "nao"}


class SystemRefused(Exception):
    """Something the system refused, said in words the planner can act on."""


def _run(*command, timeout=5):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SystemRefused(f"{command[0]} did not answer: {e}") from e
    if done.returncode:
        raise SystemRefused((done.stderr or done.stdout).strip()[:160] or f"{command[0]} failed")
    return done.stdout.strip()


def known_settings():
    table = json.loads(SETTINGS_FILE.read_text())
    table.pop("_about", None)
    return table


def _which(name, table):
    wanted = normalize(name)
    for setting, entry in table.items():
        if wanted == normalize(setting) or wanted in (normalize(w) for w in entry.get("words", [])):
            return setting
    return None


def setting(arg, run=_run):
    """'dark mode on', 'volume 30', 'volume mute'. Returns what the system says now."""
    words = arg.strip().split()
    if len(words) < 2:
        raise SystemRefused("setting needs a name and a value, like: setting dark mode on")
    *name, value = words
    table = known_settings()
    which = _which(" ".join(name), table)
    if not which:
        raise SystemRefused(f"no setting called \"{' '.join(name)}\". Known: {', '.join(table)}. "
                           "For anything else, open Settings")
    entry, value = table[which], normalize(value)
    if entry.get("kind") == "volume":
        return _volume(value, run)
    if value not in ON | OFF:
        raise SystemRefused(f"{which} is on or off")
    wanted = entry["on"] if value in ON else entry["off"]
    run("gsettings", "set", entry["schema"], entry["key"], wanted)
    now = run("gsettings", "get", entry["schema"], entry["key"])
    if _same(now, wanted):
        return f"{which} is {'on' if value in ON else 'off'} now (checked)"
    raise SystemRefused(f"{which} did not change: it is still {now}")


def _same(now, wanted):
    clean = lambda v: re.sub(r"^(uint32|int32|double)\s+", "", v.strip()).strip("'")
    try:
        return float(clean(now)) == float(clean(wanted))
    except ValueError:
        return clean(now) == clean(wanted)


def _volume(value, run):
    sink = "@DEFAULT_AUDIO_SINK@"
    if value in ("mute", "off", "silencia", "mudo"):
        run("wpctl", "set-mute", sink, "1")
    elif value in ("unmute", "on", "desmuta", "som"):
        run("wpctl", "set-mute", sink, "0")
    elif value.isdigit() and 0 <= int(value) <= 100:
        run("wpctl", "set-mute", sink, "0")
        run("wpctl", "set-volume", sink, f"{int(value) / 100:.2f}")
    else:
        raise SystemRefused("volume takes a number from 0 to 100, mute or unmute")
    now = run("wpctl", "get-volume", sink)      # "Volume: 0.30 [MUTED]"
    level = re.search(r"([\d.]+)", now)
    if not level:
        raise SystemRefused(f"cannot read the volume back: {now}")
    percent = round(float(level[1]) * 100)
    muted = "MUTED" in now
    if value.isdigit() and abs(percent - int(value)) > 1:
        raise SystemRefused(f"the volume is {percent}% instead")
    return f"the volume is {percent}%{' and muted' if muted else ''} now (checked)"


# ---- files and folders

def home_folders(home=None):
    """The folders at the top of the home folder, by their real names: they are translated on many computers."""
    home = Path(home or Path.home())
    try:
        return sorted(p.name for p in home.iterdir() if p.is_dir() and not p.name.startswith("."))[:30]
    except OSError:
        return []


def folder_map(home=None, per_folder=8):
    """'Documents, Pictures (Trip, Old)': the top folders and the folders right inside them."""
    home = Path(home or Path.home())
    parts = []
    for name in home_folders(home):
        try:
            inside = sorted(p.name for p in (home / name).iterdir() if p.is_dir() and not p.name.startswith("."))
        except OSError:
            inside = []
        more = f", +{len(inside) - per_folder} more" if len(inside) > per_folder else ""
        parts.append(f"{name} ({', '.join(inside[:per_folder])}{more})" if inside else name)
    return ", ".join(parts)


def inside_home(text, home=None):
    return _inside_home(text, Path(home or Path.home()))


def open_with_default(path):
    """Like a double click in Files: the app the system chose for this kind of file."""
    subprocess.Popen(["gio", "open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def _inside_home(text, home):
    text = text.strip().strip("\"'")
    if text == "~" or text.startswith("~/"):
        text = str(home) + text[1:]
    path = Path(text)
    path = path if path.is_absolute() else home / path
    resolved = path.resolve()
    if not resolved.is_relative_to(home.resolve()):
        raise SystemRefused(f"{text} is outside the home folder, which is the only place files are changed")
    if resolved == home.resolve():
        raise SystemRefused("that is the home folder itself")
    return resolved


def _short(path, home):
    try:
        return "~/" + str(path.relative_to(home.resolve()))
    except ValueError:
        return str(path)


def _parent_exists(path, home):
    if not path.parent.is_dir():
        raise SystemRefused(f"there is no folder {_short(path.parent, home)}. "
                           f"Folders in the home folder: {', '.join(home_folders(home)) or 'none'}")


FILE_HELP = ("file folder PATH, file rename PATH -> NEW NAME, file move PATH -> FOLDER, file copy PATH -> FOLDER "
             "or file trash PATH")


def file(arg, home=None, trash=None):
    """Creates, renames, moves, copies or trashes, then checks the result on disk."""
    home = Path(home or Path.home())
    verb, _, rest = arg.strip().partition(" ")
    verb = verb.lower()
    source, arrow, target = rest.partition("->")
    if verb not in ("folder", "rename", "move", "copy", "trash") or not source.strip():
        raise SystemRefused(f"use {FILE_HELP}")
    path = _inside_home(source, home)
    if verb == "folder":
        if path.exists():
            raise SystemRefused(f"{_short(path, home)} already exists")
        _parent_exists(path, home)
        path.mkdir()
        if path.is_dir():
            return f"created the folder {_short(path, home)} (checked)"
        raise SystemRefused("the folder was not created")
    if not path.exists():
        near = sorted(p.name for p in path.parent.iterdir())[:30] if path.parent.is_dir() else []
        raise SystemRefused(f"there is no {_short(path, home)}. "
                           + (f"There: {', '.join(near)}" if near else f"Use find first"))
    if verb == "trash":
        (trash or (lambda p: _run("gio", "trash", str(p))))(path)
        if path.exists():
            raise SystemRefused("it is still there")
        return f"moved {_short(path, home)} to the trash (checked). It can be restored from there"
    if not arrow or not target.strip():
        raise SystemRefused(f"{verb} needs -> and where to, like: {FILE_HELP}")
    target = target.strip().strip("\"'")
    if verb == "rename":
        if "/" in target:
            raise SystemRefused("rename takes a new name, not a folder: use move to change the folder")
        name = target if Path(target).suffix or not path.is_file() else target + path.suffix
        new = path.with_name(name)
        kept = name != target
    else:
        folder = _inside_home(target, home)
        if not folder.is_dir():
            raise SystemRefused(f"there is no folder {_short(folder, home)}. "
                               f"Folders in the home folder: {', '.join(home_folders(home)) or 'none'}")
        new, kept = folder / path.name, False
    if new.exists():
        raise SystemRefused(f"{_short(new, home)} already exists, and nothing is ever overwritten")
    if verb == "copy":
        (shutil.copytree if path.is_dir() else shutil.copy2)(path, new)
    else:
        path.rename(new)
    if not new.exists() or (verb != "copy" and path.exists()):
        raise SystemRefused(f"the {verb} did not work")
    done = {"rename": "renamed", "move": "moved", "copy": "copied"}[verb]
    return (f"{done} {_short(path, home)} to {_short(new, home)} (checked)"
            + (f". It kept its {path.suffix} ending" if kept else ""))


def save_target(arg, home=None):
    """'~/Documents/compras' -> (the folder, the name, the folders from home down to it)."""
    home = Path(home or Path.home())
    path = _inside_home(arg, home)
    if not path.name or path.name.startswith("."):
        raise SystemRefused("save needs a file name, like: save ~/Documents/notes")
    _parent_exists(path, home)
    return path.parent, path.name, path.parent.relative_to(home.resolve()).parts


def saved(folder, name, since):
    """The file just written in that folder as that name, with or without an ending the app added."""
    found = [p for p in folder.glob(glob_escape(name) + "*")
             if p.is_file() and (p.name == name or p.stem == name) and p.stat().st_mtime >= since]
    return found[0] if found else None


def glob_escape(text):
    return "".join(f"[{c}]" if c in "*?[]" else c for c in text)
