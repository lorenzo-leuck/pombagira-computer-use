"""Settings. Defaults here, changes in ~/.config/pombagira/config.json."""

import json
import os
import socket
from pathlib import Path

APP_ID = "io.github.abc_codes.Pombagira"
ROOT = Path(__file__).resolve().parents[2]
HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "pombagira"


def data_folder(root=ROOT, environ=os.environ):
    """Where the downloads go: the Python environments, Dexter and the models. In the project itself when it can be
    written, as in a clone; in the user's own data folder when it cannot, as in /opt after a package installed it.
    scripts/data-dir.sh decides the same way for the scripts."""
    if environ.get("POMBA_DATA"):
        return Path(environ["POMBA_DATA"])
    if os.access(root, os.W_OK):
        return root
    return Path(environ.get("XDG_DATA_HOME") or Path(environ.get("HOME") or Path.home()) / ".local/share") / "pombagira"


DATA = data_folder()
VENVS = DATA / ".venvs"
MODELS = Path(os.environ.get("POMBA_MODELS") or DATA / "models")

PORTUGUESE = (os.environ.get("LANGUAGE") or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES")
              or os.environ.get("LANG", "en")).lower().startswith("pt")


def tr(en, pt):
    """A text for the person, in the language of their desktop."""
    return pt if PORTUGUESE else en


DEFAULTS = {
    "talk_key": "<Super>k",
    "language": "auto",          # or pt-BR, en-US... Fixing it makes short commands more reliable.
    "idle_seconds": 300,         # stop listening after this much silence. 0 = never
    "pause_ms": 900,             # silence that ends a sentence
    "learn": True,               # requests that worked twice the same way run again with no model
    "think_ahead": True,         # plan during the pause that ends a sentence. Some plans are thrown away
    "mouse_model": True,         # run Dexter on the GPU; ignored without an NVIDIA card
    "brain": {
        "api": "responses",      # "responses" (OpenAI) or "chat" (any OpenAI-compatible server)
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-6-luna",
        "tier": "priority",      # OpenAI's Fast mode: twice the price, steadier speed
        "effort": "none",
        "key_env": "OPENAI_API_KEY",
        "max_turns": 12,
    },
}


def moved():
    """The data folder moved since scripts/setup.sh made its environments, which keep the old path inside."""
    try:
        was = (VENVS / ".root").read_text().strip()
    except OSError:
        try:      # installs from before .venvs/.root: a script names the folder in its first line
            first = (VENVS / "app/bin/pytest").read_text().split("\n", 1)[0]
        except OSError:
            return False
        was = first.removeprefix("#!").removesuffix("/.venvs/app/bin/python")
    return was != str(DATA)


EXTENSION = ROOT / "gnome-extension" / "bridge@pombagira.local"
# Stands in for it in the session Pombagira was installed in (standin.py). The mark tells ours what to undo when it takes
# over at the next login: empty when we installed the other one, "off" when the person had it already, turned off.
STAND_IN = "window-control@carlo9890.github.io"
STAND_IN_MARK = HOME / "stand-in"


def shells():
    """The GNOME Shell versions the extension declares. GNOME refuses it on any other."""
    return [int(v) for v in json.loads((EXTENSION / "metadata.json").read_text())["shell-version"]]


def shell_supported(version):
    """`version` as GNOME reports it, like "51.0" or "50.beta"."""
    try:
        return int(version.split(".")[0]) in shells()
    except ValueError:
        return True       # an unusual version string: let GNOME itself decide


def nvidia():
    """An NVIDIA card with its driver loaded. Speech then runs on it; without one it runs on the processor,
    and the mouse model, about ten seconds a look on a processor, cannot be used."""
    return Path(os.environ.get("POMBA_NVIDIA_PROC", "/proc/driver/nvidia/version")).exists()


def load():
    config = json.loads(json.dumps(DEFAULTS))
    try:
        mine = json.loads((HOME / "config.json").read_text())
    except FileNotFoundError:
        mine = {}
    config["brain"] |= mine.pop("brain", {})
    config |= mine
    if os.environ.get("POMBA_BRAIN"):     # tests: another planner for one run, like a local model
        config["brain"] |= json.loads(os.environ["POMBA_BRAIN"])
    return config


def save(config):
    """Writes only what differs from the defaults, so later defaults still reach the user."""
    mine = {k: v for k, v in config.items() if k != "brain" and v != DEFAULTS.get(k)}
    brain = {k: v for k, v in config["brain"].items() if v != DEFAULTS["brain"].get(k)}
    if brain:
        mine["brain"] = brain
    write_private(HOME / "config.json", json.dumps(mine, indent=2, ensure_ascii=False) + "\n")


def write_private(path, text):
    """Replaces a file in one step. Only this user can read it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(path.name + ".new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        f.write(text)
    new.replace(path)


def read_env(path):
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        return {}
    pairs = (line.strip().removeprefix("export ").partition("=") for line in lines if not line.lstrip().startswith("#"))
    return {key.strip(): value.strip().strip("\"'") for key, _, value in pairs if key.strip()}


def secret(name):
    """Reads a key from the environment, then from the keys saved in the app, then from the project's .env."""
    return os.environ.get(name) or read_env(HOME / "keys.env").get(name) or read_env(ROOT / ".env").get(name) or None


def save_secret(name, value):
    keys = read_env(HOME / "keys.env") | {name: value.strip()}
    write_private(HOME / "keys.env", "".join(f"{k}={v}\n" for k, v in keys.items() if v))


def wire():
    """A connection to a helper process, used as its stdin and stdout.

    Never a pipe: another program of this user can open a pipe of ours through /proc/PID/fd and write
    lines into it (fake speech, fake orders). A socket cannot be opened that way.
    Returns (ours, theirs); close `theirs` once the helper has started.
    """
    return socket.socketpair()


def own_wire():
    """In a helper: takes stdin and stdout for itself, so its own children cannot inherit them."""
    reading = os.fdopen(os.dup(0), "r", encoding="utf-8")
    writing = os.fdopen(os.dup(1), "w", encoding="utf-8")
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, 0)
    os.dup2(2, 1)
    os.close(nothing)
    return reading, writing
