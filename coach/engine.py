"""Finding and running Stockfish."""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import chess
import chess.engine

APP_DIR = Path(__file__).resolve().parent.parent
MATE_CP = 10000
QUALITY_NODES = {"fast": 120_000, "standard": 350_000, "deep": 1_200_000}


ENGINE_FOLDERS = [APP_DIR / "engine"]


class EngineMissing(RuntimeError):
    pass


class EngineUnsupported(EngineMissing):
    """A Stockfish file is there, but this computer cannot run it."""


_PROBED: dict[tuple, str | None] = {}


def probe(path: Path | str) -> str | None:
    """None if the program starts and answers like a chess engine, else the reason in plain words.

    The answer is remembered per file, so asking again is free. A program that is merely slow to
    answer (a virus scanner looking at it for the first time) counts as working.
    """
    path = Path(path)
    try:
        stat = path.stat()
    except OSError as exc:
        return f"{path.name} cannot be read: {exc.strerror or exc}"
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if key in _PROBED:
        return _PROBED[key]
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        done = subprocess.run([str(path)], input=b"uci\nquit\n", capture_output=True, timeout=20, **kwargs)
    except subprocess.TimeoutExpired:
        reason = None  # slow, not broken (a virus scanner looking at it); remembered so the wait is paid once
    except OSError as exc:
        reason = f"Windows would not start {path.name}: {exc.strerror or exc}."
    else:
        if b"uciok" in done.stdout:
            reason = None
        else:
            code = done.returncode & 0xFFFFFFFF
            reason = (f"{path.name} stopped as soon as it started (exit code {code:#x}), so this PC cannot run it. "
                      "Download another build of Stockfish from stockfishchess.org (the plain \"x86-64\" one runs on "
                      "any 64-bit PC) and set its path in Settings.")
    _PROBED[key] = reason
    return reason


def keep_copy(source: Path, target: Path) -> bool:
    """Copy a bundled file into the data folder unless it is already there. False if there is none."""
    if not source.is_file():
        return False
    try:
        if not target.is_file() or target.stat().st_size != source.stat().st_size:
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_name(target.name + ".partial")
            shutil.copyfile(source, partial)
            os.replace(partial, target)
    except OSError:
        return target.is_file()
    return True


def unpack_engine(data: Path) -> None:
    """Keep a copy of the bundled Stockfish in the data folder and use that one.

    The single-file .exe unpacks itself into a temporary folder on every start and removes
    it on exit. An engine running from there could keep that folder from being removed.
    """
    target = Path(data) / "engine"
    copied = [keep_copy(source, target / source.name) for source in sorted((APP_DIR / "engine").glob("stockfish*.exe"))]
    if any(copied):
        ENGINE_FOLDERS.insert(0, target)  # otherwise fall back to the unpacked one


def find_stockfish(configured: str = "") -> str:
    """The first Stockfish that exists and runs on this computer: your own, then stockfish.exe, then others."""
    candidates = []
    if configured:
        candidates.append(Path(configured))
    for folder in ENGINE_FOLDERS:
        if folder.is_dir():
            found = sorted(folder.glob("stockfish*.exe" if os.name == "nt" else "stockfish*"))
            found.sort(key=lambda p: p.name.lower() not in ("stockfish.exe", "stockfish"))  # the main build first
            candidates.extend(found)
    on_path = shutil.which("stockfish")
    if on_path:
        candidates.append(Path(on_path))
    refused = None
    for c in candidates:
        if not c.is_file():
            continue
        reason = probe(c)
        if reason is None:
            return str(c)
        refused = refused or reason
    if refused:
        raise EngineUnsupported(refused)
    raise EngineMissing(
        "Stockfish was not found. Download it from stockfishchess.org and put stockfish.exe "
        "into the app's 'engine' folder, or set its path in Settings."
    )


def default_workers() -> int:
    # Half the cores: the engines run at below-normal priority, so the machine stays usable, and a thousand games take half the time.
    return max(1, min(6, (os.cpu_count() or 4) // 2))


class Engine:
    """A single UCI process, thread-safe, restarted if it dies."""

    def __init__(self, path: str, hash_mb: int = 64, low_priority: bool = True):
        self.path = path
        self.hash_mb = hash_mb
        self.low_priority = low_priority
        self.lock = threading.RLock()
        self._eng = None

    def _start(self):
        kwargs = {}
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW
            if self.low_priority:
                flags |= subprocess.BELOW_NORMAL_PRIORITY_CLASS
            kwargs["creationflags"] = flags
        eng = chess.engine.SimpleEngine.popen_uci(self.path, **kwargs)
        eng.configure({"Threads": 1, "Hash": self.hash_mb})
        return eng

    @property
    def raw(self):
        if self._eng is None:
            self._eng = self._start()
        return self._eng

    def close(self) -> None:
        with self.lock:
            if self._eng is not None:
                try:
                    self._eng.quit()
                except Exception:
                    try:
                        self._eng.close()
                    except Exception:
                        pass
                self._eng = None

    def _retry(self, fn):
        with self.lock:
            try:
                return fn(self.raw)
            except (chess.engine.EngineTerminatedError, TimeoutError):
                self.close()
                return fn(self.raw)

    def analyse(self, board: chess.Board, nodes: int | None = None, multipv: int = 1, game=None,
                depth: int | None = None, seconds: float | None = None):
        """Return a list of {cp, mate, pv, depth} with White's point of view, best first.

        The search stops at whichever of `nodes`, `depth` or `seconds` comes first.
        Passing the same `game` key for the positions of one game keeps the hash table warm.
        """
        if board.is_checkmate():
            cp = -MATE_CP if board.turn == chess.WHITE else MATE_CP
            return [{"cp": cp, "mate": 0, "pv": [], "depth": 0}]
        if board.is_stalemate() or board.is_insufficient_material():
            return [{"cp": 0, "mate": None, "pv": [], "depth": 0}]
        limit = chess.engine.Limit(nodes=nodes, depth=depth, time=seconds)
        return _lines(self._retry(lambda e: e.analyse(board, limit, multipv=multipv, game=game)))

    def search(self, board: chess.Board, multipv: int, depth: int, seconds: float, stale):
        """Like analyse, but gives up as soon as `stale()` says nobody is waiting any more.

        Returns None in that case.
        """
        if board.is_game_over():
            return self.analyse(board, 1)

        def run(e):
            if stale():
                return None
            limit = chess.engine.Limit(depth=depth, time=seconds)
            with e.analysis(board, limit, multipv=multipv, game="board") as result:
                for _ in result:
                    if stale():
                        return None
                return _lines(result.multipv)

        return self._retry(run)


def _lines(infos) -> list[dict]:
    out = []
    for info in infos:
        score = info.get("score")
        if score is None:
            continue
        cp, mate = score_to_cp(score.white())
        out.append({"cp": cp, "mate": mate, "pv": [m.uci() for m in info.get("pv", [])][:12],
                    "depth": info.get("depth", 0)})
    return out or [{"cp": 0, "mate": None, "pv": [], "depth": 0}]


def score_to_cp(score) -> tuple[int, int | None]:
    mate = score.mate()
    if mate is not None:
        if mate == 0:
            return (-MATE_CP if score == chess.engine.Mate(-0) else MATE_CP), 0
        sign = 1 if mate > 0 else -1
        return sign * (MATE_CP - min(abs(mate), 500)), mate
    cp = score.score() or 0
    return max(-MATE_CP + 1000, min(MATE_CP - 1000, cp)), None


def win_percent(cp: float) -> float:
    """Win expectancy 0..100 from a centipawn score (logistic fit used by Lichess)."""
    if cp >= MATE_CP - 600:
        return 100.0
    if cp <= -(MATE_CP - 600):
        return 0.0
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def pov(cp: int, color: str) -> int:
    return cp if color == "white" else -cp


def move_accuracy(loss: float) -> float:
    """Accuracy of one move from the win-chance points it gave up.

    The rate (and the mix in game_accuracy) was fitted to 309 of one player's Chess.com games against the accuracy
    Chess.com shows for them: the old Lichess curve (0.04354) came out 4 points too high. Fitted on the
    earlier half of the games by date and checked on the later half: the typical gap to Chess.com is 5.9 points.
    """
    return max(0.0, min(100.0, 100.0 * math.exp(-0.06 * loss)))


def format_eval(cp: int) -> str:
    """Human text for a White-POV score."""
    if abs(cp) >= MATE_CP - 600:
        n = MATE_CP - abs(cp)
        if n == 0:
            return "1-0" if cp > 0 else "0-1"
        return f"{'+' if cp > 0 else '-'}M{n}"
    return f"{cp / 100:+.2f}"
