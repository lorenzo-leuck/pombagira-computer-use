"""Finds the user's files by name, on this computer, in a fraction of a second."""

import os
import time
from pathlib import Path

from .apps import normalize

FOLDERS = ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music", "Projects")
SKIP = {"node_modules", "__pycache__", "venv", "target", "build", "dist"}

# "the beach photo" is called beach.jpg
KINDS = set("""the my a photo picture image file folder document video song music pdf
o a os as meu minha foto imagem arquivo pasta documento musica de do da""".split())


def find(words, home=None, limit=8, seconds=0.7, depth=5):
    """Newest best matches first. Folders end with a slash."""
    home = Path(home or Path.home())
    wanted = normalize(words).split()
    if not wanted:
        return []
    found = _search(wanted, home, limit, seconds, depth)
    useful = [w for w in wanted if w not in KINDS]
    if not found and useful and useful != wanted:
        return _search(useful, home, limit, seconds, depth)
    return found


def _search(wanted, home, limit, seconds, depth):
    end, found = time.monotonic() + seconds, []
    level = [home, *(home / f for f in FOLDERS if (home / f).is_dir())]
    for step in range(depth):
        below = []
        for folder in level:
            if time.monotonic() > end:
                break
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for e in entries:
                if e.name.startswith(".") or e.name in SKIP:
                    continue
                try:
                    is_dir = e.is_dir(follow_symlinks=False)
                    name = normalize(e.name)
                    tokens = name.split()
                    if all(w in name for w in wanted):
                        exact = all(w in tokens for w in wanted)
                        found.append((not exact, -e.stat(follow_symlinks=False).st_mtime, e.path + ("/" if is_dir else "")))
                except OSError:
                    continue
                if is_dir and folder != home:
                    below.append(e.path)
        level = below
    unique = dict.fromkeys(path for _, _, path in sorted(found))
    return [p.replace(str(home), "~", 1) for p in list(unique)[:limit]]
