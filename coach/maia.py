"""What a person would play here, from the Maia networks run through Leela Chess Zero.

Maia (CSSLab, University of Toronto) was trained on millions of Lichess games to predict the
move a player of one rating band actually makes. There is one small network per band from 1100
to 1900. Only the network's first impression is read, with no search, which takes a few
milliseconds on a processor.
"""

from __future__ import annotations

import logging
import re
import subprocess
import sys
import threading
from pathlib import Path

import chess
import chess.engine

from .engine import APP_DIR, keep_copy

log = logging.getLogger("coach")
logging.getLogger("chess.engine").setLevel(logging.ERROR)  # lc0 prints a banner on every start
NETS = tuple(range(1100, 1901, 100))  # Lichess blitz ratings
FOLDERS = [APP_DIR / "engine"]  # unpacked copies in the data folder go in front of this
KEEP = 2  # networks kept running at once
STAT_RE = re.compile(r"^(\S+)\s+\(.*?\(P:\s*([\d.]+)%\)")


def nearest_net(rating: float) -> int:
    return min(NETS, key=lambda n: abs(n - rating))


def files(net: int) -> tuple[Path, Path] | None:
    """(program, network) if both are there."""
    for folder in FOLDERS:
        program, weights = folder / "lc0" / "lc0.exe", folder / "maia" / f"maia-{net}.pb.gz"
        if program.is_file() and weights.is_file():
            return program, weights
    return None


def unpack(data: Path) -> None:
    """Like engine.unpack_engine: run the bundled copy from the data folder."""
    source, target = APP_DIR / "engine", Path(data) / "engine"
    names = [f"lc0/{p.name}" for p in (source / "lc0").glob("*")] + [f"maia/{p.name}" for p in (source / "maia").glob("*")]
    if names and all([keep_copy(source / n, target / n) for n in names]):
        FOLDERS.insert(0, target)


class Maia:
    """Thread-safe access to the networks. Everything returns None when Maia cannot run."""

    def __init__(self, low_priority: bool = True):
        self.low_priority = low_priority
        self.lock = threading.RLock()
        self._running: dict[int, chess.engine.SimpleEngine] = {}
        self.broken: str | None = None

    def available(self) -> bool:
        return self.broken is None and files(NETS[0]) is not None

    def _start(self, net: int):
        found = files(net)
        if found is None:
            return None
        program, weights = found
        command = [str(program), f"--weights={weights}", "--backend=blas", "--minibatch-size=1",
                   "--policy-softmax-temp=1.0", "--verbose-move-stats=true"]
        kwargs = {"cwd": str(program.parent)}
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW
            if self.low_priority:
                flags |= subprocess.BELOW_NORMAL_PRIORITY_CLASS
            kwargs["creationflags"] = flags
        eng = chess.engine.SimpleEngine.popen_uci(command, **kwargs)
        eng.configure({"Threads": 1})
        return eng

    def _engine(self, net: int):
        eng = self._running.pop(net, None)
        if eng is None:
            eng = self._start(net)
            if eng is None:
                return None
        self._running[net] = eng  # most recently used goes last
        while len(self._running) > KEEP:
            self._quit(self._running.pop(next(iter(self._running))))
        return eng

    @staticmethod
    def _quit(eng) -> None:
        try:
            eng.quit()
        except Exception:
            try:
                eng.close()
            except Exception:
                pass

    def policy(self, board: chess.Board, rating: float) -> dict[chess.Move, float] | None:
        """{move: probability that a player of this Lichess rating plays it}.

        The board's move history is passed on: the networks look at the last few moves.
        """
        if board.is_game_over() or self.broken:
            return None
        net = nearest_net(rating)
        with self.lock:
            for attempt in (1, 2):
                try:
                    eng = self._engine(net)
                    if eng is None:
                        return None
                    found = {}
                    with eng.analysis(board, chess.engine.Limit(nodes=1)) as result:
                        for info in result:
                            match = STAT_RE.match(info.get("string", ""))
                            if match and match[1] != "node":
                                found[board.parse_uci(match[1])] = float(match[2]) / 100
                    total = sum(found.values())
                    return {m: p / total for m, p in found.items()} if total > 0 else None
                except Exception as exc:
                    self._running.pop(net, None)
                    if attempt == 2:
                        log.exception("Maia %s", net)
                        self.broken = str(exc) or "Maia could not be started."
        return None

    def close(self) -> None:
        with self.lock:
            while self._running:
                self._quit(self._running.popitem()[1])
