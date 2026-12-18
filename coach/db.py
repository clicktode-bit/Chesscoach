"""SQLite storage. One connection per thread, writes serialised by a process-wide lock."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS accounts(
  id INTEGER PRIMARY KEY, platform TEXT NOT NULL, username TEXT NOT NULL,
  linked_at INTEGER, last_sync INTEGER, last_end_time INTEGER DEFAULT 0,
  backfilled INTEGER DEFAULT 0, last_error TEXT, UNIQUE(platform, username));

CREATE TABLE IF NOT EXISTS games(
  id INTEGER PRIMARY KEY, platform TEXT NOT NULL, platform_id TEXT NOT NULL,
  account_id INTEGER, pgn TEXT NOT NULL, user_color TEXT NOT NULL, result TEXT,
  termination TEXT, time_class TEXT, time_control TEXT, end_time INTEGER, url TEXT,
  opening TEXT, eco TEXT, user_name TEXT, user_rating INTEGER, opp_name TEXT,
  opp_rating INTEGER, rated INTEGER, ply_count INTEGER,
  status TEXT NOT NULL DEFAULT 'pending', priority INTEGER DEFAULT 0, error TEXT,
  analyzed_at INTEGER, quality TEXT, user_accuracy REAL, opp_accuracy REAL,
  summary TEXT, weight REAL DEFAULT 1.0, imported_at INTEGER,
  UNIQUE(platform, platform_id));
CREATE INDEX IF NOT EXISTS games_status ON games(status, priority, end_time);
CREATE INDEX IF NOT EXISTS games_time ON games(end_time);

CREATE TABLE IF NOT EXISTS moves(
  game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE, ply INTEGER NOT NULL,
  color TEXT, is_user INTEGER, move_number INTEGER, fen TEXT, uci TEXT, san TEXT,
  best_uci TEXT, best_san TEXT, eval_before INTEGER, eval_after INTEGER,
  mate_before INTEGER, mate_after INTEGER, win_before REAL, win_after REAL, loss REAL,
  cp_loss INTEGER, accuracy REAL, grade TEXT, phase TEXT, mistake_type TEXT, motifs TEXT,
  details TEXT, pv TEXT, refutation TEXT, gap REAL, clock REAL, time_spent REAL,
  time_pressure INTEGER, piece TEXT, PRIMARY KEY(game_id, ply));
CREATE INDEX IF NOT EXISTS moves_user ON moves(is_user, grade);

CREATE TABLE IF NOT EXISTS cards(
  id INTEGER PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  ply INTEGER NOT NULL, fen TEXT NOT NULL, played_uci TEXT, best_uci TEXT NOT NULL,
  theme TEXT, phase TEXT, loss REAL, manual INTEGER DEFAULT 0, created_at INTEGER,
  due TEXT NOT NULL, stage INTEGER DEFAULT 0, success_days TEXT DEFAULT '[]',
  attempts INTEGER DEFAULT 0, correct INTEGER DEFAULT 0, last_day TEXT, retired_on TEXT,
  UNIQUE(game_id, ply));

CREATE TABLE IF NOT EXISTS card_reviews(
  id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
  ts INTEGER, day TEXT, correct INTEGER, uci TEXT, first_today INTEGER);

CREATE TABLE IF NOT EXISTS puzzles(
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, game_id INTEGER REFERENCES games(id) ON DELETE SET NULL,
  ply INTEGER, external_id TEXT, fen TEXT NOT NULL UNIQUE, solution TEXT NOT NULL,
  theme TEXT, themes TEXT, phase TEXT, difficulty INTEGER, last_move TEXT, created_at INTEGER);

CREATE TABLE IF NOT EXISTS puzzle_attempts(
  id INTEGER PRIMARY KEY, puzzle_id INTEGER NOT NULL REFERENCES puzzles(id) ON DELETE CASCADE,
  ts INTEGER, day TEXT, correct INTEGER, theme TEXT);

CREATE TABLE IF NOT EXISTS drill_runs(
  id INTEGER PRIMARY KEY, ts INTEGER, day TEXT, kind TEXT NOT NULL, score INTEGER, total INTEGER, top_rating INTEGER);

CREATE TABLE IF NOT EXISTS exercise_answers(
  id INTEGER PRIMARY KEY, ts INTEGER, day TEXT, exercise TEXT NOT NULL, ref TEXT NOT NULL, kind TEXT,
  correct INTEGER, seconds REAL, rating INTEGER);
CREATE INDEX IF NOT EXISTS exercise_answers_spot ON exercise_answers(exercise, ref);

CREATE TABLE IF NOT EXISTS peer_notes(
  game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE, ply INTEGER NOT NULL,
  level INTEGER NOT NULL, up INTEGER NOT NULL, find REAL, find_up REAL, trap REAL,
  popular TEXT, popular_p REAL, PRIMARY KEY(game_id, ply));

CREATE TABLE IF NOT EXISTS peer_reviews(
  id INTEGER PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE, ply INTEGER NOT NULL,
  ts INTEGER, day TEXT, correct INTEGER, hinted INTEGER, first INTEGER, uci TEXT, find REAL, find_up REAL);
CREATE INDEX IF NOT EXISTS peer_reviews_spot ON peer_reviews(game_id, ply);

CREATE TABLE IF NOT EXISTS reviews(
  game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE, ts INTEGER, found INTEGER, total INTEGER);

CREATE TABLE IF NOT EXISTS plans(
  day TEXT PRIMARY KEY, budget INTEGER, focus TEXT, items TEXT NOT NULL, stamp TEXT, created_at INTEGER);

CREATE TABLE IF NOT EXISTS focus_periods(
  id INTEGER PRIMARY KEY, area TEXT NOT NULL, strategy TEXT NOT NULL, started TEXT NOT NULL,
  ended TEXT, baseline REAL, result REAL, note TEXT);

CREATE TABLE IF NOT EXISTS bot_games(
  id INTEGER PRIMARY KEY, ts INTEGER, level TEXT, elo INTEGER, user_color TEXT,
  base_sec INTEGER, inc_sec INTEGER, start_fen TEXT, moves TEXT DEFAULT '[]',
  status TEXT DEFAULT 'playing', result TEXT, reason TEXT, white_ms INTEGER, black_ms INTEGER,
  turn_started REAL, game_id INTEGER, plan_day TEXT, plan_item TEXT, label TEXT);

CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY, ts INTEGER, role TEXT, text TEXT, data TEXT);

CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY, ts INTEGER, kind TEXT, text TEXT, seen INTEGER DEFAULT 0);
"""

# SCHEMA above always describes the newest layout, so a new database starts there. A database made
# by an older version is brought forward by the steps below: MIGRATIONS[n] is SQL (or a function
# taking the connection) that turns version n-1 into version n. They run before SCHEMA, so they
# only change tables that already exist (ALTER TABLE ... ADD COLUMN); SCHEMA then creates new
# tables and indexes. Keep steps additive so that nothing a person has done can be lost.
# Version 1 is the layout every existing database already has. A step's value is a tuple of
# SQL statements or a function taking the connection.
SCHEMA_VERSION = 1
MIGRATIONS: dict = {}
KEEP_SNAPSHOTS = 3


class DatabaseTooNew(RuntimeError):
    """The data was made by a newer Chess Coach than this one."""


DEFAULT_SETTINGS = {
    "budget": 15,
    "backfill": 60,
    "time_classes": ["rapid", "blitz"],
    "sync_hours": 3,
    "quality": "standard",
    "workers": 0,  # 0 = automatic
    "theme": "dark",
    "board": "green",
    "pieces": "chesscom",
    "sounds": True,
    "colorblind": False,  # blue and orange instead of green and red for good and bad
    "coach_voice": "coach",  # how the coach talks in game review
    "think_first": False,  # sparring holds back a move made too fast
    "depth": 20,
    "online_puzzles": False,  # the built-in pack covers this offline
    "engine_path": "",
    "paused": False,
}


def today() -> str:
    return date.today().isoformat()


def day_add(day: str, n: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def now() -> int:
    return int(time.time())


class DB:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._lock = threading.RLock()
        self.version = 0  # bumped whenever analysed data changes
        existed = bool(self.scalar("SELECT 1 FROM sqlite_master WHERE type='table' AND name='games'"))
        stored = self.scalar("PRAGMA user_version") or 0
        found = stored or (1 if existed else 0)  # data from before versions were kept is version 1
        if found > SCHEMA_VERSION:
            raise DatabaseTooNew("These games and this training history were saved by a newer Chess Coach. "
                                 "Open them with that version, or start again with an empty data folder.")
        if existed and found < SCHEMA_VERSION:
            self.snapshot(f"before-schema-{SCHEMA_VERSION}")
        for step in range(found + 1, SCHEMA_VERSION + 1) if existed else ():
            with self.tx() as c:  # before SCHEMA, so that indexes on a new column find it
                action = MIGRATIONS[step]
                if callable(action):
                    action(c)
                else:
                    for statement in action:
                        c.execute(statement)
                c.execute(f"PRAGMA user_version = {step}")
        self.conn.executescript(SCHEMA)  # new tables and indexes; a no-op for what is already there
        if stored != SCHEMA_VERSION:
            self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def snapshot(self, label: str, keep_first: bool = False) -> Path | None:
        """A consistent copy of the database in a `backups` folder next to it, newest few kept.

        Uses SQLite's own backup, so it is safe while the database is open and in WAL mode.
        keep_first: an existing copy with this label stays, because it is the one from before the change began.
        """
        folder = Path(self.path).parent / "backups"
        target = folder / f"coach-{label}.db"
        if keep_first and target.exists():
            return target
        partial = target.with_name(target.name + ".partial")
        try:
            folder.mkdir(parents=True, exist_ok=True)
            out = sqlite3.connect(partial)
            try:
                self.conn.backup(out)
            finally:
                out.close()
            partial.replace(target)
            older = sorted((p for p in folder.glob("coach-*.db") if p != target), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in older[KEEP_SNAPSHOTS - 1:]:  # the new one counts as one of those kept
                old.unlink(missing_ok=True)
        except (OSError, sqlite3.Error):
            partial.unlink(missing_ok=True)
            return None
        return target

    @property
    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=60, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA foreign_keys=ON")
            self._local.conn = c
        return c

    def close(self) -> None:
        c = getattr(self._local, "conn", None)
        if c is not None:
            c.close()
            self._local.conn = None

    def query(self, sql, params=()):
        return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        r = self.conn.execute(sql, params).fetchone()
        return dict(r) if r else None

    def scalar(self, sql, params=()):
        r = self.conn.execute(sql, params).fetchone()
        return r[0] if r else None

    def execute(self, sql, params=()):
        with self._lock:
            return self.conn.execute(sql, params)

    @contextmanager
    def tx(self):
        with self._lock:
            c = self.conn
            if c.in_transaction:
                yield c
                return
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            c.execute("COMMIT")

    def insert(self, table: str, row: dict, ignore: bool = False):
        cols = ", ".join(row)
        marks = ", ".join("?" * len(row))
        verb = "INSERT OR IGNORE" if ignore else "INSERT"
        cur = self.execute(f"{verb} INTO {table}({cols}) VALUES({marks})", tuple(row.values()))
        return cur.lastrowid if cur.rowcount > 0 else None

    def update(self, table: str, key: str, value, fields: dict):
        sets = ", ".join(f"{k}=?" for k in fields)
        self.execute(f"UPDATE {table} SET {sets} WHERE {key}=?", (*fields.values(), value))

    # ----- settings -----
    def get(self, key: str, default=None):
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        if r is None:
            return DEFAULT_SETTINGS.get(key, default)
        return json.loads(r["value"])

    def set(self, key: str, value) -> None:
        self.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )

    def settings(self) -> dict:
        return {k: self.get(k) for k in DEFAULT_SETTINGS}

    def bump(self) -> None:
        self.version += 1

    def notice(self, kind: str, text: str) -> None:
        self.insert("notices", {"ts": now(), "kind": kind, "text": text})
