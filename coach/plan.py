"""The daily plan: a fixed time budget aimed at your weakest area, adjusted if it is not working."""

from __future__ import annotations

import json
import random
from datetime import date, datetime

from . import cards, drills, peers, profile, puzzles, room, tactics
from .db import DB, day_add, now, today

# minutes for (blunder cards, puzzles, practice game); each row adds up to the budget
BUDGETS = {10: (3, 3, 4), 15: (4, 4, 7), 30: (8, 7, 15)}
LEVEL_MINUTES = {10: 0, 15: 2, 30: 3}  # taken from the puzzle time once there are "level up" positions
LEVEL_LEAST = 3
# One exercise from Drills. The 30 minute plan has it daily (out of the card time); the 15 minute
# plan gives its two spare minutes to Level up one day and to an exercise the next.
WORKOUT_MINUTES = {10: 0, 15: 2, 30: 3}
# What a week of the plan adds up to: days trained, exercises done, games played.
WEEK_GOALS = {10: (4, 35, 7), 15: (5, 60, 10), 30: (5, 110, 12)}
GAME_CLOCK = {10: (120, 2), 15: (180, 2), 30: (420, 3)}
REVIEW_DAYS = 28
MIN_NEW_GAMES = 5
SOLID_SAMPLE = 25
IMPROVEMENT = 0.10

FALLBACK_ENDGAMES = (
    ("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1", "King and pawn against king: escort the pawn home"),
    ("8/5pk1/6p1/8/3R4/6P1/5PK1/1r6 w - - 0 1", "Rook endgame with level pawns: stay active"),
    ("8/pp3ppk/8/8/3N4/8/PPP2PPP/6K1 w - - 0 1", "A knight up: use the extra piece"),
)

PROVISIONAL = ("Tactics decide most games, so the plan starts there. Once enough of your own games are "
               "analysed, the coach switches to your real weakest area.")

WHY = {
    "opening": "Your openings cost you the most. Play them with attention and replay the positions where they went wrong.",
    "tactics": "Tactical oversights in the middlegame cost you the most points. Train pattern recognition and check threats.",
    "strategy": "You drift in quiet middlegame positions. Work on finding useful moves when nothing is forced.",
    "endgame": "Points slip away in the endgame. Practise converting and defending simplified positions.",
    "time": "The clock costs you points. Train to decide faster and keep a reserve.",
}


def _days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _start_ts(day: str) -> int:
    return int(datetime.fromisoformat(day).timestamp())


def _open_period(db: DB, area: str, strategy: str, day: str, prof: dict) -> dict:
    info = next((a for a in prof["areas"] if a["id"] == area), {})
    db.insert("focus_periods", {"area": area, "strategy": strategy, "started": day, "baseline": info.get("rate")})
    return db.one("SELECT * FROM focus_periods WHERE ended IS NULL ORDER BY id DESC LIMIT 1")


def _close(db: DB, period: dict, day: str, result, note: str) -> None:
    db.update("focus_periods", "id", period["id"], {"ended": day, "result": result, "note": note})


def current_focus(db: DB, prof: dict, day: str) -> dict:
    """The area being trained. It stays put for four weeks, then is judged on new games."""
    order = prof["order"]
    period = db.one("SELECT * FROM focus_periods WHERE ended IS NULL ORDER BY id DESC LIMIT 1")
    if period is None:
        # A four-week commitment is only made on a fair sample, not on the first results to arrive.
        waiting = db.scalar("SELECT COUNT(*) FROM games WHERE status IN ('pending','running')")
        ready = order and (prof["games"] >= SOLID_SAMPLE or (prof["games"] >= MIN_NEW_GAMES and not waiting))
        if not ready:
            return {"area": order[0] if order and prof["games"] >= MIN_NEW_GAMES else "tactics",
                    "strategy": "standard", "provisional": True, "started": day, "age": 0}
        period = _open_period(db, order[0], "standard", day, prof)
    age = _days_between(period["started"], day)
    note = ""
    if age >= REVIEW_DAYS and order:
        area = period["area"]
        label = profile.AREA_LABELS[area].lower()
        new_rate, games = profile.area_rate_since(db, area, _start_ts(period["started"]))
        base = period["baseline"]
        if games < MIN_NEW_GAMES or new_rate is None:
            note = f"Play at least {MIN_NEW_GAMES} games so the coach can judge whether {label} training is working."
        elif base and new_rate <= base * (1 - IMPROVEMENT):
            text = f"Your {label} improved: {base:.0f} → {new_rate:.0f} points lost. The plan now moves to your current weakest area."
            _close(db, period, day, new_rate, text)
            db.notice("plan", text)
            period, age = _open_period(db, order[0], "standard", day, prof), 0
        elif period["strategy"] == "standard":
            text = (f"Four weeks of {label} training have not moved the number ({base or 0:.0f} → {new_rate:.0f}). "
                    "The coach is changing the method: more of your own mistakes and practice from your real positions.")
            _close(db, period, day, new_rate, text)
            db.notice("plan", text)
            period, age = _open_period(db, area, "intensive", day, prof), 0
        else:
            other = next((a for a in order if a != area), order[0])
            text = (f"{profile.AREA_LABELS[area]} is not responding yet, so the coach is switching to "
                    f"{profile.AREA_LABELS[other].lower()} for now and will come back to it.")
            _close(db, period, day, new_rate, text)
            db.notice("plan", text)
            period, age = _open_period(db, other, "standard", day, prof), 0
    return {"area": period["area"], "strategy": period["strategy"], "started": period["started"],
            "age": age, "baseline": period["baseline"], "note": note, "provisional": False}


def puzzle_theme(area: str, strategy: str, prof: dict) -> str:
    if area == "endgame":
        return "endgame"
    if area == "opening":
        return "opening"
    if area == "strategy":
        return "positional" if strategy == "intensive" else "defence"
    if area == "time":
        return "mix"
    for f in prof["fingerprint"]:
        if f["theme"] in ("mate", "fork", "pin", "discovered", "hanging", "material"):
            return f["theme"]
    return "mix"


def practice_position(db: DB, area: str, strategy: str) -> tuple[str | None, str]:
    """A starting position from your own games for the practice game, if the focus calls for one."""
    if area == "endgame":
        rows = db.query(
            "SELECT m.fen, g.opp_name FROM moves m JOIN games g ON g.id=m.game_id "
            "WHERE m.is_user=1 AND m.phase='endgame' AND m.loss>=10 AND m.win_before>=45 ORDER BY g.end_time DESC LIMIT 30")
        if rows:
            r = random.choice(rows)
            return r["fen"], f"An endgame you mishandled against {r['opp_name']}. Play it out properly this time."
        return random.choice(FALLBACK_ENDGAMES)
    if strategy == "intensive" and area in ("tactics", "strategy"):
        rows = db.query(
            "SELECT m.fen, g.opp_name FROM moves m JOIN games g ON g.id=m.game_id "
            "WHERE m.is_user=1 AND m.phase='middlegame' AND m.loss>=15 AND m.win_before>=45 ORDER BY g.end_time DESC LIMIT 30")
        if rows:
            r = random.choice(rows)
            return r["fen"], f"A position you let slip against {r['opp_name']}. Keep control this time."
    return None, ""


def _game_item(db: DB, area: str, strategy: str, minutes: int, budget: int) -> dict:
    base, inc = GAME_CLOCK[budget]
    fen, note = practice_position(db, area, strategy)
    color = "random"
    if fen:
        title = "Play it out: your position"
        color = "white" if fen.split()[1] == "w" else "black"
        detail = note
    else:
        title = "Sparring game"
        detail = {"opening": "Play your usual opening and aim to finish development with no losses.",
                  "tactics": "Before every move: what are the checks, captures and threats for both sides?",
                  "strategy": "When nothing is forced, improve your worst-placed piece.",
                  "time": "Keep at least a third of your time for the second half of the game.",
                  "endgame": ""}.get(area, "")
        if area == "opening":
            row = db.one(
                "SELECT user_color, AVG(CASE result WHEN 'win' THEN 1.0 WHEN 'draw' THEN 0.5 ELSE 0 END) AS s "
                "FROM games WHERE platform<>'sparring' GROUP BY user_color ORDER BY s LIMIT 1")
            if row:
                color = row["user_color"]
                detail = f"Practise as {color.title()}, your weaker colour. " + detail
    return {"id": "game", "kind": "game", "title": title, "detail": f"{detail} ({base // 60}+{inc} against your Rival bot)",
            "minutes": minutes, "target": 1,
            "params": {"level": "rival", "base": base, "inc": inc, "fen": fen, "color": color}}


def build_items(db: DB, focus: dict, prof: dict, budget: int, day: str, online: bool | None = None) -> list[dict]:
    card_min, puzzle_min, game_min = BUDGETS[budget]
    area, strategy = focus["area"], focus["strategy"]
    if strategy == "intensive":
        card_min, puzzle_min = card_min + 1, puzzle_min - 1
    pattern = puzzle_theme(area, strategy, prof)
    # A set that is all one pattern gives the answer away, so tactics training mixes your weak ones.
    theme = "tactics" if area == "tactics" else pattern
    phase = {"opening": "opening", "endgame": "endgame", "tactics": "middlegame", "strategy": "middlegame"}.get(area)
    items = []

    card_ids = cards.queue(db, day, limit=max(3, round(card_min * 60 / 45)),
                           theme=pattern if area == "tactics" else None, phase=phase)
    if card_ids:
        items.append({"id": "cards", "kind": "cards", "title": "Fix your blunders",
                      "detail": f"{len(card_ids)} positions from your own games. Find the move you missed.",
                      "minutes": card_min, "target": len(card_ids), "params": {"ids": card_ids}})
    else:
        puzzle_min += card_min

    level_min = LEVEL_MINUTES[budget]
    level = peers.plan_ids(db, max(LEVEL_LEAST, round(level_min * 60 / 40)), day) if level_min else []
    if len(level) < LEVEL_LEAST:
        level = []
    extra_min = WORKOUT_MINUTES[budget]
    taking_turns = budget == 15
    extra = None
    if extra_min and (not taking_turns or exercise_day(day) or not level):
        extra = room.workout(db, area, day, extra_min)
    if extra and taking_turns:
        level = []
    if level:
        puzzle_min = max(1, puzzle_min - level_min)
    if extra:
        if taking_turns:
            puzzle_min = max(1, puzzle_min - extra_min)
        elif items:  # out of the card time
            items[0]["minutes"] -= extra_min
        else:
            puzzle_min = max(1, puzzle_min - extra_min)

    count = max(3, round(puzzle_min * 60 / 45))
    ids = puzzles.pick(db, theme, count, day, online=online)
    if ids:
        label = tactics.THEME_LABELS.get(theme, theme)
        what = "general practice" if focus.get("provisional") else f"your {profile.AREA_LABELS[area].lower()}"
        items.append({"id": "puzzles", "kind": "puzzles", "title": f"Puzzles: {label.lower()}",
                      "detail": f"{len(ids)} puzzles chosen for {what}.",
                      "minutes": puzzle_min, "target": len(ids), "params": {"ids": ids, "theme": theme, "timer": 30 if area == "time" else 0}})
    else:
        game_min += puzzle_min

    if level:
        items.append({"id": "level", "kind": "level", "title": "Level up",
                      "detail": f"{len(level)} positions where players around your level slip.",
                      "minutes": level_min, "target": len(level), "params": {"ids": level}})

    if extra:
        items.append({"id": "workout", "kind": "workout", "title": extra["label"], "detail": extra["text"],
                      "minutes": extra_min, "target": extra["count"], "params": {"exercise": extra["exercise"]}})

    items.append(_game_item(db, area, strategy, game_min, budget))
    return items


def exercise_day(day: str) -> bool:
    """Every other day, the 15 minute plan has an exercise where Level up would be."""
    return date.fromisoformat(day).toordinal() % 2 == 1


def carry_over(db: DB, items: list[dict], day: str) -> None:
    """Yesterday's unfinished work replaces today's item of the same kind, once only."""
    prev = db.one("SELECT * FROM plans WHERE day<? AND day>=? ORDER BY day DESC LIMIT 1", (day, day_add(day, -3)))
    if not prev:
        return
    for old in refresh(db, prev["day"], json.loads(prev["items"])):
        if old["done"] or old.get("carried") or old["kind"] in ("level", "workout"):  # missed positions return by themselves
            continue
        for item in items:
            if item["kind"] != old["kind"]:
                continue
            if old["kind"] in ("cards", "puzzles"):
                table = "card_reviews" if old["kind"] == "cards" else "puzzle_attempts"
                column = "card_id" if old["kind"] == "cards" else "puzzle_id"
                owner = "cards" if old["kind"] == "cards" else "puzzles"
                left = [i for i in old["params"]["ids"]
                        if db.one(f"SELECT id FROM {owner} WHERE id=?", (i,))
                        and not db.one(f"SELECT id FROM {table} WHERE {column}=? AND day=?", (i, prev["day"]))]
                if not left:
                    continue
                merged = left + [i for i in item["params"]["ids"] if i not in left]
                item["params"]["ids"] = merged[: item["target"]]
                item["target"] = len(item["params"]["ids"])
            item["carried"] = True
            item["carried_from"] = prev["day"]
            break


def refresh(db: DB, day: str, items: list[dict]) -> list[dict]:
    """Fill in progress from what was actually trained that day."""
    for item in items:
        if item["kind"] in ("cards", "puzzles"):
            table, column = ("card_reviews", "card_id") if item["kind"] == "cards" else ("puzzle_attempts", "puzzle_id")
            owner = "cards" if item["kind"] == "cards" else "puzzles"
            done = {r["x"] for r in db.query(f"SELECT DISTINCT {column} AS x FROM {table} WHERE day=?", (day,))}
            alive = [i for i in item["params"]["ids"] if i in done or db.one(f"SELECT id FROM {owner} WHERE id=?", (i,))]
            item["params"]["ids"] = alive
            item["target"] = len(alive)
            item["remaining"] = [i for i in alive if i not in done]
            item["progress"] = len(alive) - len(item["remaining"])
        elif item["kind"] == "level":
            done = {f"{r['game_id']}:{r['ply']}" for r in db.query("SELECT game_id, ply FROM peer_reviews WHERE day=?", (day,))}
            alive = [i for i in item["params"]["ids"]
                     if i in done or db.one("SELECT ply FROM moves WHERE game_id=? AND ply=?", tuple(i.split(":")))]
            item["params"]["ids"] = alive
            item["target"] = len(alive)
            item["remaining"] = [i for i in alive if i not in done]
            item["progress"] = len(alive) - len(item["remaining"])
        elif item["kind"] == "workout":
            n = db.scalar("SELECT COUNT(*) FROM exercise_answers WHERE exercise=? AND day=?", (item["params"]["exercise"], day))
            item["progress"] = min(n, item["target"])
        else:
            n = db.scalar("SELECT COUNT(*) FROM bot_games WHERE plan_day=? AND plan_item=? AND status='finished' AND game_id IS NOT NULL",
                          (day, item["id"]))
            item["progress"] = min(n, item["target"])
        item["done"] = item["progress"] >= item["target"]
    return items


def _stamp(db: DB, focus: dict, budget: int) -> str:
    games = db.scalar("SELECT COUNT(*) FROM games WHERE status='done'")
    bucket = 0 if games == 0 else 1 if games < 10 else 2 if games < 25 else 3
    has_cards = int(bool(db.scalar("SELECT COUNT(*) FROM cards")))
    compared = int(bool(db.scalar("SELECT 1 FROM peer_notes LIMIT 1")))
    return f"{focus['area']}:{focus['strategy']}:{budget}:{bucket}:{has_cards}:{compared}:x"  # x: plans with exercises


def trained_days(db: DB) -> set[str]:
    """Days with any training: a card, a puzzle, a drill or a finished practice game."""
    rows = db.query(
        "SELECT day FROM card_reviews UNION SELECT day FROM puzzle_attempts UNION SELECT day FROM drill_runs UNION "
        "SELECT day FROM peer_reviews UNION SELECT day FROM exercise_answers UNION "
        "SELECT date(ts, 'unixepoch', 'localtime') FROM bot_games WHERE status='finished' AND game_id IS NOT NULL")
    return {r["day"] for r in rows}


def goals(db: DB, day: str, budget: int) -> dict:
    """This week so far against what the plan adds up to."""
    monday = day_add(day, -date.fromisoformat(day).weekday())
    end = day_add(monday, 7)
    days = sum(1 for d in trained_days(db) if monday <= d < end)
    done = 0
    for table in ("card_reviews", "puzzle_attempts", "peer_reviews", "exercise_answers"):
        done += db.scalar(f"SELECT COUNT(*) FROM {table} WHERE day>=? AND day<?", (monday, end))
    runs = tuple(drills.RUSH_MODES) + ("check",)  # their answers are only kept as totals
    done += db.scalar(f"SELECT COALESCE(SUM(total),0) FROM drill_runs WHERE kind IN ({','.join('?' * len(runs))}) "
                      "AND day>=? AND day<?", (*runs, monday, end))
    games = db.scalar("SELECT COUNT(*) FROM games WHERE end_time>=? AND end_time<?", (_start_ts(monday), _start_ts(end)))
    wanted = WEEK_GOALS[budget]
    return {"start": monday, "items": [
        {"id": "days", "label": "Days trained", "done": days, "target": wanted[0]},
        {"id": "exercises", "label": "Positions practised", "done": done, "target": wanted[1]},
        {"id": "games", "label": "Games played", "done": games, "target": wanted[2]}]}


def streak(db: DB, day: str, days: set[str] | None = None) -> int:
    """Days in a row with training. Today not done yet does not break it."""
    days = trained_days(db) if days is None else days
    d = day if day in days else day_add(day, -1)
    count = 0
    while d in days:
        count += 1
        d = day_add(d, -1)
    return count


def week(db: DB, day: str | None = None) -> dict:
    day = day or today()
    days = trained_days(db)
    monday = day_add(day, -date.fromisoformat(day).weekday())
    return {"streak": streak(db, day, days),
            "days": [{"day": d, "trained": d in days, "today": d == day} for d in (day_add(monday, n) for n in range(7))]}


def today_plan(db: DB, day: str | None = None, force: bool = False, online: bool | None = None) -> dict:
    day = day or today()
    prof = profile.compute(db)
    focus = current_focus(db, prof, day)
    budget = int(db.get("budget"))
    if budget not in BUDGETS:
        budget = 15
    stamp = _stamp(db, focus, budget)
    row = db.one("SELECT * FROM plans WHERE day=?", (day,))
    items = None
    if row and not force:
        items = refresh(db, day, json.loads(row["items"]))
        untouched = not any(i["progress"] for i in items)
        if row["budget"] != budget or (row["stamp"] != stamp and untouched):
            items = None
    if items is None:
        items = build_items(db, focus, prof, budget, day, online=online)
        carry_over(db, items, day)
        db.execute(
            "INSERT INTO plans(day,budget,focus,items,stamp,created_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(day) DO UPDATE SET budget=excluded.budget, focus=excluded.focus, items=excluded.items, stamp=excluded.stamp",
            (day, budget, focus["area"], json.dumps(items), stamp, now()))
        items = refresh(db, day, items)
    area_info = next((a for a in prof["areas"] if a["id"] == focus["area"]), None)
    return {
        "day": day, "budget": budget, "items": items,
        "minutes": sum(i["minutes"] for i in items),
        "focus": dict(focus, label=profile.AREA_LABELS[focus["area"]],
                      why=PROVISIONAL if focus["provisional"] else WHY[focus["area"]], info=area_info),
        "streak": streak(db, day),
        "week": goals(db, day, budget),
        "pattern": prof["fingerprint"][0] if prof["fingerprint"] else None,
        "games": prof["games"],
    }
