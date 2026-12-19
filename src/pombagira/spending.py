"""What the online model used and cost, kept on this computer. Numbers only, never what was said."""

import contextlib
import os
import sqlite3
import sys
import time
from datetime import datetime

from . import config

SUMS = "COUNT(*), COALESCE(SUM(input), 0), COALESCE(SUM(output), 0), COALESCE(SUM(dollars), 0), COUNT(*) - COUNT(dollars)"
KEYS = ("calls", "input", "output", "dollars", "unpriced")


@contextlib.contextmanager
def _open():
    path = config.HOME / "spending.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
    with contextlib.closing(sqlite3.connect(path, timeout=3)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS calls (at REAL NOT NULL, session TEXT NOT NULL, model TEXT NOT NULL,
                      input INTEGER NOT NULL, cached INTEGER NOT NULL, output INTEGER NOT NULL, dollars REAL)""")
        yield db


def record(session, model, new, cached, output, dollars):
    """`input` includes the cached part. `dollars` is None for a model without a known price."""
    try:
        with _open() as db:
            db.execute("INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (time.time(), session, model, new + cached, cached, output, dollars))
    except (sqlite3.Error, OSError) as e:   # bookkeeping must never stop a request
        print(f"spending: {e}", file=sys.stderr, flush=True)


def summary(session):
    now = datetime.now()
    day = datetime(now.year, now.month, now.day).timestamp()
    month = datetime(now.year, now.month, 1).timestamp()
    with _open() as db:
        def total(where, *values):
            return dict(zip(KEYS, db.execute(f"SELECT {SUMS} FROM calls WHERE {where}", values).fetchone()))
        return {"session": total("session = ?", session or ""), "today": total("at >= ?", day),
                "month": total("at >= ?", month), "total": total("1")}


def sessions(limit=10):
    """From play to stop, newest first."""
    with _open() as db:
        rows = db.execute(f"SELECT session, MIN(at), MAX(at), {SUMS} FROM calls GROUP BY session "
                          "ORDER BY MIN(at) DESC LIMIT ?", (limit,)).fetchall()
    return [{"id": r[0], "from": r[1], "to": r[2]} | dict(zip(KEYS, r[3:])) for r in rows]
