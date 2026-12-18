"""Offline puzzles: an evenly spread cut of the Lichess puzzle database (CC0) that ships with the app.

One puzzle per line: id, position, solution, the move just played, rating, theme, Lichess themes.
"""

from __future__ import annotations

import bisect
import functools
import gzip
import logging
import random

from .engine import APP_DIR

log = logging.getLogger("coach")
PATH = APP_DIR / "data" / "puzzles.tsv.gz"


@functools.lru_cache(maxsize=None)
def load() -> tuple:
    """Every puzzle, sorted by rating. Read once; no file is held open."""
    try:
        text = gzip.decompress(PATH.read_bytes()).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError):
        log.warning("the offline puzzle pack could not be read")
        return ()
    rows = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) == 7:
            ident, fen, solution, last, rating, theme, themes = parts
            rows.append((int(rating), ident, fen, solution.split(), last, theme, themes.split()))
    rows.sort()
    return tuple(rows)


@functools.lru_cache(maxsize=None)
def _ratings() -> list[int]:
    return [r[0] for r in load()]


def size() -> int:
    return len(load())


def between(low: int, high: int):
    ratings = _ratings()
    return load()[bisect.bisect_left(ratings, low): bisect.bisect_right(ratings, high)]


def sample(count: int, target: int, wanted=None, exclude: set | None = None, rng: random.Random | None = None) -> list[dict]:
    """Puzzles close to `target`, widening the window until there are enough.

    `wanted(theme, lichess_themes)` narrows the choice; `exclude` holds ids already used.
    """
    rng = rng or random
    exclude = exclude or set()
    found = []
    for spread in (75, 150, 300, 600, 3000):
        found = [r for r in between(target - spread, target + spread)
                 if r[1] not in exclude and (wanted is None or wanted(r[5], r[6]))]
        if len(found) >= count * 3:
            break
    return [as_dict(r) for r in rng.sample(found, min(count, len(found)))]


def as_dict(row) -> dict:
    """The same shape the Lichess puzzle API gives, so one parser serves both."""
    rating, ident, fen, solution, last, theme, themes = row
    return {"theme": theme, "puzzle": {"id": ident, "fen": fen, "solution": list(solution), "rating": rating,
                                       "themes": list(themes), "lastMove": last}}
