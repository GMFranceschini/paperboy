"""Filesystem layout. Everything lives under the project root."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(os.environ.get("PAPERBOY_ROOT", Path(__file__).resolve().parent.parent))

CONFIG_DIR = ROOT / "config"
JOURNALS_FILE = CONFIG_DIR / "journals.json"

# Venues Paperboy refuses to fetch from. Two files, kept apart on purpose:
# predatory.json is a claim of fact about a publisher's conduct, excluded.json
# is the reader's own taste. See the _meta block inside each.
PREDATORY_FILE = CONFIG_DIR / "predatory.json"
EXCLUDED_FILE = CONFIG_DIR / "excluded.json"

DATA_DIR = Path(os.environ.get("PAPERBOY_DATA", ROOT / "data"))

# The live config: the file Paperboy reads, and the one the Topics dialog
# writes. It sits under data/ because git ignores that directory. Kept inside
# the clone instead, as it was until now, every topic edit became a tracked
# change, and any upstream edit to the shipped file aborted the next
# `git pull` with "your local changes would be overwritten".
INTERESTS_FILE = DATA_DIR / "interests.yaml"

# The shipped starting point. Tracked, and never written to.
INTERESTS_EXAMPLE = CONFIG_DIR / "interests.example.yaml"

# Where the live config used to sit. Read once, on the first run after the
# upgrade, and then left alone. See config.migrate_config.
LEGACY_INTERESTS_FILE = CONFIG_DIR / "interests.yaml"
DB_FILE = DATA_DIR / "paperboy.db"
PID_FILE = DATA_DIR / "server.pid"
LOG_DIR = DATA_DIR / "logs"
CACHE_DIR = DATA_DIR / "cache"

WEB_DIR = ROOT / "web"


def ensure_dirs() -> None:
    for d in (DATA_DIR, LOG_DIR, CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
