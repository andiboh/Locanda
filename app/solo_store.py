"""Where the solo games are kept: evenings (sessions) and games, in one SQLite file.

An evening is what the keeper opens: a code for the QR, a limit for the money, a
master. A game belongs to an evening and to a device, and its content is the
dictionary of app/solo_game.py, saved whole after every step.

Nothing here knows the rules, and nothing in the rules knows this file: to move the
games to a database online only this module changes. As in app/personal_shop.py, the
database is opened, used and closed inside plain functions with no await.

The file is outside Git: campagne/_solo/solo.db.
"""

import json
import re
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app import campagne

DEFAULT_LIMIT = 3.0   # euros for the whole evening; a dollar counts as a euro, as in the Bottega
MAX_LIMIT = 30.0
MAX_GAMES = 200       # in one evening: a phone gone mad cannot fill the disk

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    code TEXT PRIMARY KEY, name TEXT NOT NULL, created INTEGER NOT NULL, open INTEGER NOT NULL DEFAULT 1,
    master TEXT NOT NULL, spending_limit REAL NOT NULL, spent REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS games (
    id TEXT PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(code), device TEXT NOT NULL,
    player TEXT NOT NULL, phase TEXT NOT NULL, updated INTEGER NOT NULL, content TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS games_of_device ON games (session, device);
"""


def root() -> Path:
    # The underscore keeps it apart: no campaign folder ever starts with one.
    return campagne.cartella_campagne() / "_solo"


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    root().mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root() / "solo.db")
    try:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        with db:
            yield db
    finally:
        db.close()


# Evenings ----------------------------------------------------------------------

def create_session(name: str, limit: float, master: str) -> dict:
    # The code is the only key of an evening on the internet: long and random.
    code = secrets.token_hex(8)
    with _database() as db:
        db.execute("INSERT INTO sessions (code, name, created, master, spending_limit) VALUES (?, ?, ?, ?, ?)",
                   (code, " ".join(name.split())[:60] or "Una sera alla Locanda", int(time.time()), master,
                    max(0.5, min(limit, MAX_LIMIT))))
    return session(code)


def session(code: str) -> dict:
    with _database() as db:
        row = db.execute("SELECT * FROM sessions WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise LookupError("Questa serata non esiste.")
    return dict(row)


def sessions() -> list[dict]:
    """Every evening for the keeper, newest first, with how many games it has."""
    with _database() as db:
        return [dict(row) for row in db.execute(
            "SELECT s.*, COUNT(g.id) AS games, COALESCE(SUM(g.phase = 'ended'), 0) AS finished "
            "FROM sessions s LEFT JOIN games g ON g.session = s.code GROUP BY s.code ORDER BY s.created DESC, s.rowid DESC")]


def set_open(code: str, is_open: bool) -> None:
    session(code)
    with _database() as db:
        db.execute("UPDATE sessions SET open = ? WHERE code = ?", (int(is_open), code))


def reserve(code: str, amount: float) -> bool:
    """Sets money aside before a call. False: closed, or not enough left."""
    with _database() as db:
        return db.execute("UPDATE sessions SET spent = spent + ? WHERE code = ? AND open = 1 "
                          "AND spent + ? <= spending_limit", (amount, code, amount)).rowcount == 1


def give_back(code: str, amount: float) -> None:
    with _database() as db:
        db.execute("UPDATE sessions SET spent = MAX(0, spent - ?) WHERE code = ?", (amount, code))


# Games ---------------------------------------------------------------------------

def create_game(code: str, device: str, game: dict) -> str:
    key = secrets.token_hex(8)
    with _database() as db:
        if db.execute("SELECT COUNT(*) FROM games WHERE session = ?", (code,)).fetchone()[0] >= MAX_GAMES:
            raise ValueError("In questa serata ci sono già troppe partite.")
        db.execute("INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (key, code, device, game["player"], game["phase"], int(time.time()), json.dumps(game, ensure_ascii=False)))
    return key


def games_of(code: str, device: str | None) -> list[dict]:
    """The games of one device in one evening, the last played first."""
    with _database() as db:
        return [dict(row) for row in db.execute(
            "SELECT id, player, phase FROM games WHERE session = ? AND device = ? ORDER BY updated DESC, rowid DESC",
            (code, device or ""))]


def belongs(key: str, code: str, device: str | None) -> bool:
    with _database() as db:
        return db.execute("SELECT 1 FROM games WHERE id = ? AND session = ? AND device = ?",
                          (key, code, device or "")).fetchone() is not None


def load(key: str) -> dict | None:
    with _database() as db:
        row = db.execute("SELECT content FROM games WHERE id = ?", (key,)).fetchone()
    return None if row is None else json.loads(row["content"])


def save(key: str, game: dict) -> None:
    with _database() as db:
        db.execute("UPDATE games SET content = ?, phase = ?, updated = ? WHERE id = ?",
                   (json.dumps(game, ensure_ascii=False), game["phase"], int(time.time()), key))


def device_ok(device: str | None) -> bool:
    return bool(device and re.fullmatch(r"[0-9a-f]{32}", device))
