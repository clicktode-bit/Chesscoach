"""The home report: how you are playing, for one rating pool over one period."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import date, datetime

from . import plan, profile, tactics
from .db import DB, day_add, now, today

PERIODS = {"30": 30, "90": 90, "365": 365, "all": None}
SITES = {"chesscom": "Chess.com", "lichess": "Lichess"}
ONLINE = tuple(SITES)
FORM_GAMES = 30      # window for the estimated rating over time
MIN_FORM = 8
ACTIVITY_WEEKS = 13
SKILL_SPREAD = 400   # a skill estimate stays within this many points of your rating

MOTIF_GROUPS = (
    ("Hanging pieces", "hanging", ("hung_piece",), ("missed_capture",)),
    ("Forks", "fork", ("allowed_fork",), ("missed_fork",)),
    ("Checkmates", "mate", ("allowed_mate",), ("missed_mate",)),
    ("Pins and skewers", "pin", ("allowed_pin",), ("missed_pin",)),
    ("Discovered attacks", "discovered", ("allowed_discovered",), ("missed_discovered",)),
    ("Winning and losing material", "material", ("loses_material", "bad_exchange"), ("missed_material",)),
)


def pool_of(g: dict) -> str | None:
    return f"{g['platform']}:{g['time_class']}" if g["platform"] in ONLINE else None


def pools(games: list[dict]) -> list[dict]:
    counts = Counter(p for p in map(pool_of, games) if p)
    out = [{"id": p, "label": f"{SITES[p.split(':')[0]]} {p.split(':')[1]}", "games": n} for p, n in counts.most_common()]
    out.append({"id": "all", "label": "All games", "games": len(games)})
    return out


def performance(games: list[dict]) -> int | None:
    """The rating that would explain these results against these opponents."""
    rated = [g for g in games if g["opp_rating"] and g["result"] in ("win", "loss", "draw")]
    if len(rated) < MIN_FORM:
        return None
    balance = sum({"win": 1, "loss": -1}.get(g["result"], 0) for g in rated)
    return round(sum(g["opp_rating"] for g in rated) / len(rated) + 400 * balance / len(rated))


def rating_block(pool_games: list[dict], since: int) -> dict | None:
    points = [(g["end_time"], g["user_rating"]) for g in pool_games if g["user_rating"]]
    inside = [p for p in points if p[0] >= since]
    if not inside:
        return None
    values = [v for _, v in inside]
    return {"now": points[-1][1], "delta": values[-1] - values[0], "high": max(values), "low": min(values),
            "history": inside}


def estimate_block(pool_games: list[dict], since: int) -> dict:
    inside = [g for g in pool_games if g["end_time"] >= since]
    history = []
    for i, g in enumerate(pool_games):
        if g["end_time"] >= since:
            value = performance(pool_games[max(0, i - FORM_GAMES + 1): i + 1])
            if value is not None:
                history.append((g["end_time"], value))
    values = [v for _, v in history]
    return {"now": performance(inside[-100:]), "need": max(0, MIN_FORM - len(inside)),
            "high": max(values, default=None), "low": min(values, default=None), "history": history}


def _skill(base, ident, label, you, them, *, higher_is_better, k, enough, need, unit):
    out = {"id": ident, "label": label, "elo": None, "score": None, "you": None, "them": None, "unit": unit, "need": need}
    if not enough or you is None or them is None:
        return out
    good, bad = (you, them) if higher_is_better else (them, you)
    share = max(0.05, min(0.95, (good + k) / (good + bad + 2 * k)))
    out.update({"you": round(you, 1), "them": round(them, 1), "score": round(100 * share), "need": None})
    if base:
        shift = max(-SKILL_SPREAD, min(SKILL_SPREAD, 400 * math.log10(share / (1 - share))))
        out["elo"] = round(base + shift)
    return out


def _blunder_rate(moves) -> float | None:
    return 100 * sum(m["grade"] == "blunder" for _, m in moves) / len(moves) if moves else None


def skills(base, entries, user_moves, opp_moves, areas: dict) -> list[dict]:
    won, total, _ = profile.conversion(entries, user_moves)
    owon, ototal, _ = profile.conversion(entries, opp_moves)

    def area(ident, label, key, need):
        a = areas[key]
        return _skill(base, ident, label, a.get("rate"), a.get("benchmark"), higher_is_better=False,
                      k=profile.SMOOTH[key], enough=a["enough"], need=need, unit=a["unit"])

    held, lost, _ = saved(entries, user_moves, True)
    oheld, olost, _ = saved(entries, opp_moves, False)
    return [
        _skill(base, "blunders", "Blunders", _blunder_rate(user_moves), _blunder_rate(opp_moves), higher_is_better=False,
               k=1.0, enough=len(user_moves) >= 200, need="Needs about 8 analysed games", unit="blunders per 100 moves"),
        area("tactics", "Tactics", "tactics", "Needs more middlegames"),
        area("openings", "Openings", "opening", "Needs more analysed openings"),
        _skill(base, "conversion", "Conversion", 100 * won / total if total else None,
               100 * owon / ototal if ototal else None, higher_is_better=True, k=25.0, enough=total >= 5 and ototal >= 5,
               need="Needs 5 winning positions each", unit="% of winning positions converted"),
        _skill(base, "defence", "Defence", 100 * held / lost if lost else None,
               100 * oheld / olost if olost else None, higher_is_better=True, k=15.0, enough=lost >= 5 and olost >= 5,
               need="Needs 5 lost positions each", unit="% of lost positions saved"),
        area("endgames", "Endgames", "endgame", "Needs more endgames"),
        area("clock", "Clock", "time", "Needs 8 games with clock times"),
    ]


def saved(entries, moves, side_is_user: bool) -> tuple[int, int, list]:
    """(games drawn or won anyway, games that were clearly lost, the rescued ones) for one side's moves."""
    by_game = defaultdict(list)
    for g, m in moves:
        by_game[g["id"]].append(m)
    held, total, games = 0, 0, []
    for g, _ in entries:
        if any(m["win_before"] <= 15 and m["move_number"] >= 8 for m in by_game.get(g["id"], [])):
            total += 1
            if g["result"] in ("draw", "win" if side_is_user else "loss"):
                held += 1
                games.append(g)
    return held, total, games


def activity(db: DB, games: list[dict], day: str) -> dict:
    monday = day_add(day, -date.fromisoformat(day).weekday())
    first = day_add(monday, -7 * (ACTIVITY_WEEKS - 1))
    played = Counter(datetime.fromtimestamp(g["end_time"]).date().isoformat() for g in games if g["end_time"])
    trained = plan.trained_days(db)
    days = []
    for n in range(7 * ACTIVITY_WEEKS):
        d = day_add(first, n)
        days.append({"day": d, "games": played[d], "trained": d in trained, "future": d > day, "today": d == day})
    return {"days": days, "games": sum(d["games"] for d in days), "trained": sum(d["trained"] for d in days)}


def _worst(pairs, count=8) -> list[dict]:
    return [profile.example(g, m) for g, m in sorted(pairs, key=lambda x: (-x[1]["loss"], -(x[0]["end_time"] or 0)))[:count]]


def blunder_tab(entries, user_moves, opp_moves) -> dict:
    blunders = [(g, m) for g, m in user_moves if m["grade"] == "blunder"]
    phases = []
    for phase in ("opening", "middlegame", "endgame"):
        mine = [(g, m) for g, m in user_moves if m["phase"] == phase]
        theirs = [(g, m) for g, m in opp_moves if m["phase"] == phase]
        a, b = _blunder_rate(mine), _blunder_rate(theirs)
        phases.append({"phase": phase, "you": None if a is None else round(a, 1), "them": None if b is None else round(b, 1)})
    a, b = _blunder_rate(user_moves), _blunder_rate(opp_moves)
    timed = [(g, m) for g, m in blunders if m["time_spent"] is not None and g["time_class"] != "bullet"]
    fast = [(g, m) for g, m in timed if m["time_spent"] <= 5 and (m["clock"] or 0) > 60]
    patterns = profile.fingerprint(user_moves)
    for p in patterns:
        p["theme_label"] = tactics.THEME_LABELS.get(p["theme"], p["theme"])
    return {
        "total": len(blunders), "per_game": round(len(blunders) / len(entries), 2) if entries else None,
        "rate": None if a is None else round(a, 1), "opp_rate": None if b is None else round(b, 1), "phases": phases,
        "fast_share": round(100 * len(fast) / len(timed)) if len(timed) >= 5 else None,
        "fast": _worst(fast, 5), "patterns": patterns, "worst": _worst(blunders),
    }


def tactics_tab(user_moves) -> dict:
    tagged = [(g, m, set(json.loads(m["motifs"] or "[]"))) for g, m in user_moves if m["loss"] >= 10]
    motifs = []
    for name, theme, allowed, missed in MOTIF_GROUPS:
        a = [(g, m) for g, m, t in tagged if t & set(allowed)]
        b = [(g, m) for g, m, t in tagged if t & set(missed)]
        motifs.append({"name": name, "theme": theme, "allowed": len(a), "missed": len(b), "examples": _worst(a + b, 5)})
    motifs.sort(key=lambda m: -(m["allowed"] + m["missed"]))
    return {"motifs": motifs}


def conversion_tab(entries, user_moves, opp_moves) -> dict:
    won, total, failed = profile.conversion(entries, user_moves)
    owon, ototal, _ = profile.conversion(entries, opp_moves)
    held, lost, comebacks = saved(entries, user_moves, True)
    oheld, olost, _ = saved(entries, opp_moves, False)
    pct = lambda a, b: round(100 * a / b) if b else None
    return {
        "won": won, "winning": total, "pct": pct(won, total), "opp_pct": pct(owon, ototal),
        "saved": held, "losing": lost, "saved_pct": pct(held, lost), "opp_saved_pct": pct(oheld, olost),
        "failed": [profile.example(g, m) for g, m in sorted(failed, key=lambda x: -(x[0]["end_time"] or 0))[:8]],
        "comebacks": [{"game_id": g["id"], "game": profile.game_label(g)} for g in comebacks[-6:]],
    }


def clock_tab(entries, user_moves, opp_moves) -> dict:
    def average(moves, phase):
        spent = [m["time_spent"] for g, m in moves if m["phase"] == phase and m["time_spent"] is not None and g["time_class"] != "daily"]
        return round(sum(spent) / len(spent), 1) if spent else None

    games = [g for g, _ in entries]
    pressed = [(g, m) for g, m in user_moves if m["time_pressure"] and m["loss"] >= 10]
    serious = [(g, m) for g, m in user_moves if m["loss"] >= 10 and m["clock"] is not None]
    return {
        "lost_on_time": [{"game_id": g["id"], "game": profile.game_label(g)} for g in games if g["termination"] == "time" and g["result"] == "loss"][-8:],
        "lost_count": sum(g["termination"] == "time" and g["result"] == "loss" for g in games),
        "won_count": sum(g["termination"] == "time" and g["result"] == "win" for g in games),
        "pressure_share": round(100 * len(pressed) / len(serious)) if serious else None,
        "phases": [{"phase": p, "you": average(user_moves, p), "them": average(opp_moves, p)} for p in ("opening", "middlegame", "endgame")],
        "worst": _worst(pressed),
    }


def build(db: DB, pool: str | None = None, days: str | None = None, day: str | None = None) -> dict:
    day = day or today()
    games = db.query(
        "SELECT id, platform, time_class, user_color, result, termination, end_time, status, user_name, user_rating, "
        "opp_name, opp_rating, user_accuracy FROM games ORDER BY end_time, id")
    choices = pools(games)
    ids = [c["id"] for c in choices]
    pool = pool if pool in ids else ids[0]
    in_pool = [g for g in games if pool == "all" or pool_of(g) == pool]
    period = days if days in PERIODS else "90"
    since = 0 if PERIODS[period] is None else now() - PERIODS[period] * 86400
    if days is None and in_pool and not any(g["end_time"] >= since for g in in_pool):
        period, since = "all", 0
    chosen = [g for g in in_pool if g["end_time"] >= since]

    done, by_game = profile.load(db)
    wanted = {g["id"] for g in chosen}
    done = [g for g in done if g["id"] in wanted]
    entries = [(g, profile.game_stats(g, by_game[g["id"]])) for g in done]
    user_moves = [(g, m) for g in done for m in by_game[g["id"]] if m["is_user"]]
    opp_moves = [(g, m) for g in done for m in by_game[g["id"]] if not m["is_user"]]
    areas, order = profile.area_infos(entries, user_moves)
    by_area = {a["id"]: a for a in areas}

    online = pool != "all"
    rating = rating_block(in_pool, since) if online else None
    results = Counter(g["result"] for g in chosen if g["platform"] != "sparring")
    played = sum(results[r] for r in ("win", "loss", "draw"))
    opponents = sorted(g["opp_rating"] for g in chosen if g["opp_rating"])
    accuracies = [g["user_accuracy"] for g in done if g["user_accuracy"] is not None]
    named = next((g for g in reversed(in_pool) if g["user_name"] and g["platform"] in ONLINE), None)
    account = db.one("SELECT username, platform FROM accounts ORDER BY id LIMIT 1")

    recent = []
    for g in chosen[-20:]:
        recent.append({"id": g["id"], "result": g["result"], "opp": g["opp_name"], "opp_rating": g["opp_rating"],
                       "end_time": g["end_time"], "streak": False})
    run = 0
    for item in reversed(recent):
        if item["result"] != "win":
            break
        item["streak"] = True
        run += 1

    return {
        "pool": pool, "pools": choices, "period": period,
        "name": (named or {}).get("user_name") or (account or {}).get("username"),
        "games": len(chosen), "analysed": len(done),
        "waiting": sum(g["status"] in ("pending", "running") for g in chosen),
        "opp_range": [opponents[len(opponents) // 10], opponents[len(opponents) * 9 // 10]] if opponents else None,
        "record": {"win": results["win"], "draw": results["draw"], "loss": results["loss"],
                   "win_rate": round(100 * results["win"] / played) if played else None},
        "accuracy": round(sum(accuracies) / len(accuracies), 1) if accuracies else None,
        "rating": rating,
        "estimate": estimate_block(in_pool, since) if online else None,
        "recent": recent, "streak": run,
        "skills": skills(rating["now"] if rating else None, entries, user_moves, opp_moves, by_area),
        "activity": activity(db, games, day),
        "areas": areas, "order": order,
        "tabs": {
            "blunders": blunder_tab(entries, user_moves, opp_moves),
            "tactics": tactics_tab(user_moves),
            "conversion": conversion_tab(entries, user_moves, opp_moves),
            "clock": clock_tab(entries, user_moves, opp_moves),
            "openings": {"table": profile.opening_table(entries)},
        },
    }
