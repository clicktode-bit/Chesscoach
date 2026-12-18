"""What the puzzles aim at: how strong you are, and where your games and puzzle results show gaps.

Strength starts from the performance rating of your recent games (the rating that would explain
the results against those opponents). Every puzzle you then solve or miss moves your puzzle
rating, overall and for that theme. Themes that cost you most in games and that you miss most
in puzzles come up most.
"""

from __future__ import annotations

import json
import math
import random
from collections import Counter

from . import tactics
from .db import DB

THEMES = ("fork", "hanging", "mate", "pin", "discovered", "material", "defence", "endgame", "opening", "positional")
TACTICAL = ("fork", "hanging", "mate", "pin", "discovered", "material")
RECENT_GAMES = 50       # for the performance rating
MISTAKE_GAMES = 100     # for what goes wrong
MISTAKE_LOSS = 10       # win-chance points: a mistake worth training
ATTEMPTS = 300
MIN_THEME_TRIES = 3
# Catch-all themes would otherwise swamp the specific ones.
DAMPING = {"positional": 0.4, "material": 0.8}


def performance(db: DB) -> tuple[int, int | None, str]:
    """(your rating, performance rating of recent games or None, site) in the pool you mostly play."""
    from .report import performance as explain_results  # report depends on the plan, which depends on puzzles

    recent = db.query("SELECT user_rating, platform, time_class FROM games WHERE user_rating IS NOT NULL "
                      "AND platform IN ('chesscom','lichess') AND time_class IN ('rapid','blitz') ORDER BY end_time DESC LIMIT ?",
                      (RECENT_GAMES,))
    if not recent:
        return 1000, None, "chesscom"
    pools = Counter((r["platform"], r["time_class"]) for r in recent)
    pool = pools.most_common(1)[0][0]  # one stray game in another time control should not move your level
    latest = next(r for r in recent if (r["platform"], r["time_class"]) == pool)
    games = db.query("SELECT opp_rating, result FROM games WHERE platform=? AND time_class=? ORDER BY end_time DESC LIMIT ?",
                     (latest["platform"], latest["time_class"], RECENT_GAMES))
    return int(latest["user_rating"]), explain_results(games), latest["platform"]


def starting_rating(db: DB) -> int:
    """Where your puzzle rating begins. Puzzle numbers run above game ratings."""
    rating, played, site = performance(db)
    strength = rating if played is None else max(rating - 250, min(rating + 250, played))
    return max(600, min(2300, strength + (100 if site == "lichess" else 300)))


def _expected(rating: float, difficulty: float) -> float:
    return 1.0 / (1.0 + math.pow(10.0, (difficulty - rating) / 400.0))


def _attempts(db: DB, limit: int = -1) -> list[dict]:
    """Puzzle tries, oldest first; the latest `limit` of them, or all."""
    rows = db.query("SELECT a.correct, a.theme, p.difficulty, p.source FROM puzzle_attempts a JOIN puzzles p ON p.id=a.puzzle_id "
                    "ORDER BY a.ts DESC, a.id DESC LIMIT ?", (limit,))
    return rows[::-1]


def rating(db: DB) -> int:
    """Your puzzle rating: the starting point, moved by every first try since."""
    start = starting_rating(db)
    value = float(start)
    for i, a in enumerate(_attempts(db)):
        if not a["difficulty"]:
            continue
        step = 80 if i < 10 else 40 if i < 30 else 24
        difficulty = a["difficulty"]
        if a["source"] != "lichess":
            # Nobody has rated the puzzles from your games, so they count as ones at your level, at half weight.
            step *= 0.5
            difficulty = value
        value += step * (a["correct"] - _expected(value, difficulty))
    return round(max(500, min(2500, max(start - 500, min(start + 500, value)))))


def mistakes(db: DB) -> tuple[dict, int]:
    """({theme: (count, weight)}, games looked at) for your costly moves in recent games."""
    games = db.query("SELECT id FROM games WHERE status='done' AND platform<>'sparring' ORDER BY end_time DESC LIMIT ?",
                     (MISTAKE_GAMES,))
    if not games:
        return {}, 0
    marks = ",".join("?" * len(games))
    rows = db.query(f"SELECT loss, motifs, phase, win_before FROM moves WHERE is_user=1 AND loss>=? AND grade<>'book' "
                    f"AND game_id IN ({marks})", (MISTAKE_LOSS, *[g["id"] for g in games]))
    found: dict[str, list] = {}
    for r in rows:
        theme = tactics.theme_of(json.loads(r["motifs"] or "[]"), r["phase"])
        if theme == "positional":
            if r["phase"] == "opening":
                theme = "opening"
            elif r["win_before"] < 45:
                theme = "defence"  # under pressure and went wrong
        entry = found.setdefault(theme, [0, 0.0])
        entry[0] += 1
        entry[1] += min(50.0, r["loss"])
    return {k: tuple(v) for k, v in found.items()}, len(games)


def results(db: DB) -> dict:
    """{theme: (tried, solved)} over recent puzzles."""
    out: dict[str, list] = {}
    for a in _attempts(db, ATTEMPTS):
        entry = out.setdefault(a["theme"], [0, 0])
        entry[0] += 1
        entry[1] += a["correct"]
    return {k: tuple(v) for k, v in out.items()}


def needs(db: DB) -> list[dict]:
    """Every theme with how much it needs work (shares adding up to 1) and why, neediest first."""
    wrong, games = mistakes(db)
    solved = results(db)
    total = sum(w for _, w in wrong.values()) or 1.0
    out = []
    for theme in THEMES:
        count, weight = wrong.get(theme, (0, 0.0))
        tried, right = solved.get(theme, (0, 0))
        miss = (tried - right + 1) / (tried + 2)  # a half when untried
        need = (weight / total * DAMPING.get(theme, 1.0) + 0.02) * (0.4 + 1.2 * miss)
        reasons = []
        if count:
            reasons.append(f"{count} costly mistake{'s' if count != 1 else ''} in your last {games} games")
        if tried >= MIN_THEME_TRIES:
            reasons.append(f"{round(100 * right / tried)}% of these puzzles solved")
        out.append({"theme": theme, "label": tactics.THEME_LABELS[theme], "need": need, "mistakes": count,
                    "tried": tried, "solved": right, "why": " · ".join(reasons)})
    whole = sum(n["need"] for n in out)
    for n in out:
        n["need"] = n["need"] / whole
    out.sort(key=lambda n: -n["need"])
    return out


def theme_rating(db: DB, theme: str, overall: int | None = None) -> int:
    """Puzzle rating to aim at for one theme: easier where you struggle, harder where you do not."""
    overall = rating(db) if overall is None else overall
    tried, right = results(db).get(theme, (0, 0))
    if tried >= MIN_THEME_TRIES:
        offset = max(-200.0, min(150.0, (right / tried - 0.6) * 350)) * min(1.0, tried / 10)
    else:
        wrong, _ = mistakes(db)
        total = sum(w for _, w in wrong.values()) or 1.0
        offset = -100.0 if wrong.get(theme, (0, 0.0))[1] / total >= 0.2 else 0.0  # ease into a weak spot
    return round(max(500, min(2400, overall + offset)))


def quotas(db: DB, count: int, rng: random.Random | None = None,
           themes: tuple[str, ...] = THEMES) -> list[tuple[str, int]]:
    """How many puzzles of each theme a mixed set of `count` gets, in proportion to need.
    `themes` narrows the set to some of them."""
    rng = rng or random
    ranked = [n for n in needs(db) if n["theme"] in themes]
    whole = sum(n["need"] for n in ranked)
    ranked = [dict(n, need=n["need"] / whole) for n in ranked]
    cap = max(1, math.ceil(count / 2))
    shares = {n["theme"]: min(cap, int(n["need"] * count)) for n in ranked}
    left = count - sum(shares.values())
    while left > 0:
        open_ = [n for n in ranked if shares[n["theme"]] < cap]
        weights = [max(0.001, n["need"] * count - shares[n["theme"]]) for n in open_]
        shares[rng.choices(open_, weights=weights)[0]["theme"]] += 1
        left -= 1
    return [(n["theme"], shares[n["theme"]]) for n in ranked if shares[n["theme"]]]


def summary(db: DB) -> dict:
    """For the puzzles page."""
    current, played, _ = performance(db)
    mine = rating(db)
    ranked = needs(db)
    return {"rating": mine, "game_rating": current, "performance": played,
            "focus": [{k: n[k] for k in ("theme", "label", "why")} | {"share": round(100 * n["need"]),
                      "target": theme_rating(db, n["theme"], mine)} for n in ranked[:3] if n["why"]]}
