"""Filesystem layout. Everything lives under the project root."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("PAPERBOI_ROOT", Path(__file__).resolve().parent.parent))

CONFIG_DIR = ROOT / "config"
INTERESTS_FILE = CONFIG_DIR / "interests.yaml"
JOURNALS_FILE = CONFIG_DIR / "journals.json"

DATA_DIR = Path(os.environ.get("PAPERBOI_DATA", ROOT / "data"))
DB_FILE = DATA_DIR / "paperboi.db"
PID_FILE = DATA_DIR / "server.pid"
LOG_DIR = DATA_DIR / "logs"
CACHE_DIR = DATA_DIR / "cache"

WEB_DIR = ROOT / "web"

# The app was called Loki until 0.2.0, and data/ is not in git, so an install
# from before the rename still holds loki.db. Without this the new code would
# find no database, create an empty one beside it, and look like a fresh
# install that had never fetched.
OLD_DB_FILE = DATA_DIR / "loki.db"


def adopt_old_names() -> list[Path]:
    """Rename what Loki left behind. Returns the new paths, in order.

    The database runs in WAL mode, so its -wal and -shm siblings move with it:
    SQLite finds them by the database's name, and a -wal left under the old
    name would strand whatever had not been checkpointed.
    """
    moved: list[Path] = []
    if OLD_DB_FILE.exists() and not DB_FILE.exists():
        for suffix in ("", "-wal", "-shm"):
            old = OLD_DB_FILE.with_name(OLD_DB_FILE.name + suffix)
            if old.exists():
                new = DB_FILE.with_name(DB_FILE.name + suffix)
                old.rename(new)
                moved.append(new)
    old_log, new_log = LOG_DIR / "loki.log", LOG_DIR / "paperboi.log"
    if old_log.exists() and not new_log.exists():
        old_log.rename(new_log)
        moved.append(new_log)
    return moved


def ensure_dirs() -> None:
    for d in (DATA_DIR, LOG_DIR, CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
    adopt_old_names()
