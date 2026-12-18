"""Is the training working? Weekly summary and longer trends."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from . import profile
from .db import DB, day_add, today

PHASES = ("opening", "middlegame", "endgame")


def _ts(day: str) -> int:
    return int(datetime.fromisoformat(day).timestamp())


def _games_between(db: DB, start_ts: int, end_ts: int) -> dict:
    where = "g.status='done' AND g.platform<>'sparring' AND g.end_time>=? AND g.end_time<?"
    games = db.query(f"SELECT g.* FROM games g WHERE {where} ORDER BY end_time", (start_ts, end_ts))
    rows = db.query(
        f"SELECT m.phase, COUNT(*) AS n, SUM(m.grade='blunder') AS blunders FROM moves m JOIN games g ON g.id=m.game_id "
        f"WHERE m.is_user=1 AND {where} GROUP BY m.phase", (start_ts, end_ts))
    phases = {p: {"moves": 0, "blunders": 0, "rate": None} for p in PHASES}
    for r in rows:
        phases[r["phase"]] = {"moves": r["n"], "blunders": r["blunders"] or 0,
                              "rate": round(100 * (r["blunders"] or 0) / r["n"], 1) if r["n"] else None}
    accs = [g["user_accuracy"] for g in games if g["user_accuracy"] is not None]
    moves = sum(p["moves"] for p in phases.values())
    blunders = sum(p["blunders"] for p in phases.values())
    score = sum({"win": 1, "draw": 0.5}.get(g["result"], 0) for g in games)
    return {
        "games": len(games), "phases": phases,
        "accuracy": round(sum(accs) / len(accs), 1) if accs else None,
        "blunder_rate": round(100 * blunders / moves, 1) if moves else None,
        "score": round(100 * score / len(games)) if games else None,
    }


def _training_between(db: DB, start: str, end: str) -> dict:
    p = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(correct),0) AS ok FROM puzzle_attempts WHERE day>=? AND day<?", (start, end))
    c = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(correct),0) AS ok FROM card_reviews WHERE first_today=1 AND day>=? AND day<?", (start, end))
    retired = db.scalar("SELECT COUNT(*) FROM cards WHERE retired_on>=? AND retired_on<?", (start, end))
    spar = db.scalar("SELECT COUNT(*) FROM bot_games WHERE status='finished' AND game_id IS NOT NULL AND ts>=? AND ts<?", (_ts(start), _ts(end)))
    days = db.scalar(
        "SELECT COUNT(*) FROM (SELECT day FROM puzzle_attempts WHERE day>=? AND day<? UNION SELECT day FROM card_reviews WHERE day>=? AND day<? "
        "UNION SELECT day FROM peer_reviews WHERE day>=? AND day<? UNION SELECT day FROM exercise_answers WHERE day>=? AND day<?)",
        (start, end, start, end, start, end, start, end))
    return {
        "puzzles": p["n"], "puzzles_correct": p["ok"],
        "puzzle_rate": round(100 * p["ok"] / p["n"]) if p["n"] else None,
        "cards": c["n"], "cards_correct": c["ok"], "card_rate": round(100 * c["ok"] / c["n"]) if c["n"] else None,
        "retired": retired, "sparring": spar, "days": days,
    }


def _verdict(this: dict, before: dict, training: dict) -> list[str]:
    out = []
    if not this["games"]:
        out.append("No new games this week. Play a few so the coach can measure your progress.")
    elif before["games"]:
        if this["blunder_rate"] is not None and before["blunder_rate"] is not None:
            a, b = before["blunder_rate"], this["blunder_rate"]
            if b < a * 0.9:
                out.append(f"Fewer blunders: {a} → {b} per 100 moves.")
            elif b > a * 1.1:
                out.append(f"More blunders than last week: {a} → {b} per 100 moves.")
            else:
                out.append(f"Blunder rate holding steady at {b} per 100 moves.")
        if this["accuracy"] is not None and before["accuracy"] is not None:
            diff = round(this["accuracy"] - before["accuracy"], 1)
            if abs(diff) >= 1.5:
                out.append(f"Accuracy {'up' if diff > 0 else 'down'} {abs(diff)} points to {this['accuracy']}%.")
    else:
        out.append("This is your first measured week. Next week it will be compared with this one.")
    if this["games"] and this["games"] < 5:
        out.append("With fewer than five games the numbers swing a lot; read them with caution.")
    if training["days"]:
        out.append(f"You trained on {training['days']} of the last 7 days and retired {training['retired']} blunder cards.")
    else:
        out.append("No training logged this week. Even ten minutes a day adds up.")
    return out


def weekly(db: DB, day: str | None = None) -> dict:
    day = day or today()
    end = day_add(day, 1)
    start, prev = day_add(day, -6), day_add(day, -13)
    this = _games_between(db, _ts(start), _ts(end))
    before = _games_between(db, _ts(prev), _ts(start))
    training = _training_between(db, start, end)
    previous_training = _training_between(db, prev, start)
    return {"start": start, "end": day, "games": this, "previous": before, "training": training,
            "previous_training": previous_training, "summary": _verdict(this, before, training)}


def series(db: DB, weeks: int = 12, day: str | None = None) -> list[dict]:
    day = day or today()
    d = date.fromisoformat(day)
    monday = d - timedelta(days=d.weekday())
    out = []
    for i in range(weeks - 1, -1, -1):
        start = monday - timedelta(weeks=i)
        end = start + timedelta(days=7)
        g = _games_between(db, _ts(start.isoformat()), _ts(end.isoformat()))
        t = _training_between(db, start.isoformat(), end.isoformat())
        out.append({"week": start.isoformat(), "games": g["games"], "accuracy": g["accuracy"],
                    "blunder_rate": g["blunder_rate"],
                    "opening": g["phases"]["opening"]["rate"], "middlegame": g["phases"]["middlegame"]["rate"],
                    "endgame": g["phases"]["endgame"]["rate"], "puzzles": t["puzzles"], "puzzle_rate": t["puzzle_rate"],
                    "cards": t["cards"], "days": t["days"]})
    while out and not out[0]["games"] and not out[0]["days"]:
        out.pop(0)
    return out


def since_training(db: DB) -> dict | None:
    """Games before your first training day compared with games after it."""
    first = db.scalar("SELECT MIN(day) FROM (SELECT day FROM card_reviews UNION SELECT day FROM puzzle_attempts "
                      "UNION SELECT day FROM peer_reviews UNION SELECT day FROM exercise_answers)")
    if not first:
        return None
    cut = _ts(first)
    before = _games_between(db, cut - 90 * 86400, cut)
    after = _games_between(db, cut, 2 ** 62)
    return {"since": first, "before": before, "after": after, "enough": before["games"] >= 5 and after["games"] >= 5}


def report(db: DB) -> dict:
    points = db.query(
        "SELECT id, end_time, user_accuracy AS accuracy, result, opp_name, platform FROM games "
        "WHERE status='done' AND user_accuracy IS NOT NULL ORDER BY end_time DESC LIMIT 60")
    history = db.query("SELECT * FROM focus_periods ORDER BY id DESC LIMIT 10")
    for h in history:
        h["label"] = profile.AREA_LABELS.get(h["area"], h["area"])
    return {"weekly": weekly(db), "series": series(db), "games": points[::-1],
            "since_training": since_training(db), "focus_history": history,
            "ratings": profile.compute(db)["ratings"]}
