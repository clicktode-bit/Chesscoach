"""Background work: scheduled syncing and the game analysis queue."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque

from . import analysis, cards, maia, peers, puzzles
from .db import DB, now
from .engine import QUALITY_NODES, Engine, EngineMissing, default_workers, find_stockfish
from .importers import ImportError_, sync_account

log = logging.getLogger("coach")
MAX_WORKERS = 12


class Jobs:
    def __init__(self, db: DB):
        self.db = db
        self.stopping = threading.Event()
        self.wake = threading.Event()
        self.sync_requested = threading.Event()
        self.threads: list[threading.Thread] = []
        self.current: dict[int, str] = {}
        self.sync = {"running": False, "message": "", "error": None, "added": 0, "finished_at": None}
        self.engine_error: str | None = None
        self.durations: deque = deque(maxlen=30)
        self.eval_cache: dict = {}

    def workers(self) -> int:
        n = int(self.db.get("workers") or 0)
        return max(1, min(MAX_WORKERS, n)) if n else default_workers()

    def start(self, sync: bool = True) -> None:
        self.db.execute("UPDATE games SET status='pending' WHERE status='running'")
        for i in range(MAX_WORKERS):
            t = threading.Thread(target=self._analysis_loop, args=(i,), daemon=True, name=f"analyse-{i}")
            t.start()
            self.threads.append(t)
        if sync:
            self.sync_requested.set()
        for target, name in ((self._sync_loop, "sync"), (self._regrade, "regrade"), (self._peer_loop, "peers")):
            t = threading.Thread(target=target, daemon=True, name=name)
            t.start()
            self.threads.append(t)

    def stop(self) -> None:
        self.stopping.set()
        self.wake.set()
        self.sync_requested.set()
        for t in self.threads:
            t.join(timeout=5)

    def notify(self) -> None:
        self.wake.set()
        self.wake.clear()

    def _regrade(self) -> None:
        """Once after an update that changes how moves are graded."""
        try:
            changed = analysis.regrade(self.db, self.stopping.is_set)
            if changed:
                log.info("graded %s stored moves again under the current rules", changed)
        except Exception:
            log.exception("regrading stored games")
        self.db.close()

    def _peer_loop(self) -> None:
        """Ask the neural networks about new slips, quietly, as games get analysed."""
        net = maia.Maia(low_priority=True)
        while not self.stopping.wait(4):
            try:
                if self.db.get("paused") or not net.available():
                    continue
                if not peers.work(self.db, net, seconds=20, should_stop=self.stopping.is_set):
                    net.close()  # nothing to do: let the programs go
                    self.stopping.wait(20)
            except Exception:
                log.exception("comparing with other players")
                self.stopping.wait(60)
        net.close()
        self.db.close()

    # ----- analysis -----
    def _claim(self):
        with self.db.tx():
            row = self.db.one("SELECT * FROM games WHERE status='pending' ORDER BY priority DESC, end_time DESC LIMIT 1")
            if row:
                self.db.update("games", "id", row["id"], {"status": "running"})
        return row

    def _analysis_loop(self, index: int) -> None:
        engine, idle_since = None, time.time()
        while not self.stopping.is_set():
            try:
                row = None
                if index < self.workers() and not self.db.get("paused"):
                    row = self._claim()
                if row is None:
                    if engine and time.time() - idle_since > 30:
                        engine.close()
                        engine = None
                    self.wake.wait(1.0 + index * 0.05)
                    continue
                if engine is None:
                    try:
                        engine = Engine(find_stockfish(self.db.get("engine_path")))
                        engine.raw
                        self.engine_error = None
                    except Exception as exc:  # EngineMissing and EngineUnsupported carry a readable reason
                        self.engine_error = str(exc) or "Stockfish could not be started."
                        if not isinstance(exc, EngineMissing):
                            log.exception("starting Stockfish")
                        engine = None
                        self.db.update("games", "id", row["id"], {"status": "pending"})
                        self.stopping.wait(10)
                        continue
                self.process(index, row, engine)
                idle_since = time.time()
            except Exception:
                log.exception("analysis worker %s", index)
                self.stopping.wait(5)
        if engine:
            engine.close()
        self.db.close()

    def process(self, index: int, row: dict, engine) -> None:
        quality = self.db.get("quality")
        nodes = QUALITY_NODES.get(quality, QUALITY_NODES["standard"])
        self.current[index] = f"vs {row['opp_name'] or '?'}"
        started = time.time()

        def should_stop():
            return self.stopping.is_set() or bool(self.db.get("paused"))

        try:
            moves, summary = analysis.analyse_game(row, engine, nodes, self.eval_cache, should_stop)
            self.save(row, moves, summary, quality, engine, nodes)
            self.durations.append(time.time() - started)
        except InterruptedError:
            self.db.update("games", "id", row["id"], {"status": "pending"})
        except Exception as exc:
            log.exception("game %s failed", row["id"])
            self.db.update("games", "id", row["id"], {"status": "error", "error": str(exc)[:300], "priority": 0})
            engine.close()
        finally:
            self.current.pop(index, None)

    def save(self, row, moves, summary, quality, engine, nodes) -> None:
        me = row["user_color"]
        other = "black" if me == "white" else "white"
        with self.db.tx():
            if not self.db.one("SELECT id FROM games WHERE id=?", (row["id"],)):
                return  # deleted while it was being analysed
            self.db.execute("DELETE FROM moves WHERE game_id=?", (row["id"],))
            self.db.execute("DELETE FROM peer_notes WHERE game_id=?", (row["id"],))
            self.db.execute("DELETE FROM reviews WHERE game_id=?", (row["id"],))     # the mistakes may have changed
            for m in moves:
                self.db.insert("moves", dict(m, game_id=row["id"]))
        cards.create_from_game(self.db, row["id"])
        try:
            puzzles.mine_from_game(self.db, row["id"], engine, nodes)
        except Exception:
            log.exception("puzzle mining for game %s", row["id"])
        self.db.update("games", "id", row["id"], {
            "status": "done", "error": None, "analyzed_at": now(), "quality": quality, "priority": 0,
            "user_accuracy": summary[me]["accuracy"], "opp_accuracy": summary[other]["accuracy"],
            "summary": json.dumps(summary),
        })
        self.db.bump()

    # ----- sync -----
    def trigger_sync(self) -> None:
        self.sync_requested.set()

    def _due(self) -> bool:
        hours = float(self.db.get("sync_hours") or 0)
        if hours <= 0:
            return False
        return bool(self.db.one("SELECT id FROM accounts WHERE COALESCE(last_sync,0) < ?", (now() - int(hours * 3600),)))

    def _sync_loop(self) -> None:
        while not self.stopping.is_set():
            asked = self.sync_requested.wait(60)
            if self.stopping.is_set():
                break
            try:
                if asked or self._due():
                    self.sync_requested.clear()
                    self.sync_all()
            except Exception:
                log.exception("sync")
                self.sync.update(running=False, error="Sync failed unexpectedly. See coach.log in the data folder.")
        self.db.close()

    def sync_all(self, session=None) -> int:
        accounts = self.db.query("SELECT * FROM accounts")
        if not accounts:
            return 0
        self.sync.update(running=True, error=None, added=0, message="Checking for new games…")
        added, errors = 0, []
        for acc in accounts:
            name = acc["username"]

            def progress(n, name=name):
                self.sync["message"] = f"Downloading {name}: {n} game{'s' if n != 1 else ''}"

            self.sync["message"] = f"Checking {name} for new games…"
            try:
                added += sync_account(self.db, acc, session=session, progress=progress, on_new=self.notify)
            except ImportError_ as exc:
                errors.append(f"{name}: {exc}")
            self.notify()
        self.sync.update(running=False, added=added, error=" ".join(errors) or None, finished_at=now(),
                         message=f"{added} new game{'s' if added != 1 else ''}" if added else "No new games")
        return added

    # ----- status -----
    def status(self) -> dict:
        counts = {r["status"]: r["n"] for r in self.db.query("SELECT status, COUNT(*) AS n FROM games GROUP BY status")}
        pending = counts.get("pending", 0) + counts.get("running", 0)
        eta = None
        if pending and self.durations:
            eta = int(sum(self.durations) / len(self.durations) * pending / self.workers())
        return {
            "pending": counts.get("pending", 0), "running": counts.get("running", 0),
            "done": counts.get("done", 0), "failed": counts.get("error", 0), "eta": eta,
            "current": list(self.current.values()), "paused": bool(self.db.get("paused")),
            "workers": self.workers(), "sync": dict(self.sync), "engine_error": self.engine_error,
            "version": self.db.version,
        }

    def busy(self) -> bool:
        if self.sync["running"]:
            return True
        if self.db.get("paused") or self.engine_error:
            return False
        return bool(self.db.one("SELECT id FROM games WHERE status IN ('pending','running') LIMIT 1"))
