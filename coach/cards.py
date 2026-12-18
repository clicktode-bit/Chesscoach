"""Blunder cards: your own bad moves, replayed with spaced repetition."""

from __future__ import annotations

import json

import chess

from . import analysis, explain, tactics
from .db import DB, day_add, now, today

INTERVALS = (3, 7, 14)  # days until the next review after the 1st, 2nd, 3rd success
REQUIRED_DAYS = 3       # retired after solving on this many different days
ACCEPT_MARGIN = 3.0     # another move counts if it gives up at most this much win chance
CHECK_NODES = 400_000


def _wanted(row) -> bool:
    return row["grade"] == "blunder" or (row["grade"] == "miss" and row["loss"] >= 20)


def create_from_game(db: DB, game_id: int) -> int:
    game = db.one("SELECT platform FROM games WHERE id=?", (game_id,))
    if not game or game["platform"] == "sparring":
        return 0
    rows = db.query("SELECT * FROM moves WHERE game_id=? AND is_user=1", (game_id,))
    wanted = {r["ply"]: r for r in rows if _wanted(r)}
    created = 0
    with db.tx():
        for old in db.query("SELECT id, ply, attempts, manual FROM cards WHERE game_id=?", (game_id,)):
            if old["ply"] not in wanted and not old["attempts"] and not old["manual"]:
                db.execute("DELETE FROM cards WHERE id=?", (old["id"],))
        for ply, r in wanted.items():
            if add_card(db, r, manual=False):
                created += 1
    return created


def add_card(db: DB, row: dict, manual: bool) -> bool:
    existing = db.one("SELECT id FROM cards WHERE game_id=? AND ply=?", (row["game_id"], row["ply"]))
    if existing:
        db.update("cards", "id", existing["id"], {"best_uci": row["best_uci"]})
        if manual:
            db.update("cards", "id", existing["id"], {"retired_on": None, "due": today()})
        return False
    db.insert("cards", {
        "game_id": row["game_id"], "ply": row["ply"], "fen": row["fen"], "played_uci": row["uci"],
        "best_uci": row["best_uci"], "theme": tactics.theme_of(json.loads(row["motifs"] or "[]"), row["phase"]),
        "phase": row["phase"], "loss": row["loss"], "manual": int(manual), "created_at": now(), "due": today(),
    })
    return True


def queue(db: DB, day: str, limit: int = 20, theme: str | None = None, phase: str | None = None) -> list[int]:
    """Due card ids: reviews first, then new cards, preferring the requested theme or phase."""
    rows = db.query(
        "SELECT c.id, c.attempts, c.due, c.loss, c.theme, c.phase, c.manual, g.end_time FROM cards c "
        "JOIN games g ON g.id=c.game_id WHERE c.retired_on IS NULL AND c.due<=? "
        "AND (c.last_day IS NULL OR c.last_day<>?)", (day, day))

    def key(r):
        match = 0 if ((theme and r["theme"] == theme) or (phase and r["phase"] == phase)) else 1
        review = 0 if r["attempts"] else 1
        return (review, match, r["due"] if r["attempts"] else "", -r["manual"], -(r["end_time"] or 0), -r["loss"])

    return [r["id"] for r in sorted(rows, key=key)[:limit]]


def stats(db: DB, day: str) -> dict:
    return {
        "total": db.scalar("SELECT COUNT(*) FROM cards"),
        "due": db.scalar("SELECT COUNT(*) FROM cards WHERE retired_on IS NULL AND due<=? AND (last_day IS NULL OR last_day<>?)", (day, day)),
        "learning": db.scalar("SELECT COUNT(*) FROM cards WHERE retired_on IS NULL AND attempts>0"),
        "retired": db.scalar("SELECT COUNT(*) FROM cards WHERE retired_on IS NOT NULL"),
        "reviewed_today": db.scalar("SELECT COUNT(DISTINCT card_id) FROM card_reviews WHERE day=?", (day,)),
        "by_theme": db.query("SELECT theme, COUNT(*) AS n FROM cards WHERE retired_on IS NULL GROUP BY theme ORDER BY n DESC"),
    }


def view(db: DB, card_id: int) -> dict:
    """The front of a card. The answer is deliberately not included."""
    c = db.one(
        "SELECT c.*, g.opp_name, g.opp_rating, g.end_time, g.time_class, g.opening, g.platform "
        "FROM cards c JOIN games g ON g.id=c.game_id WHERE c.id=?", (card_id,))
    if not c:
        raise KeyError("That card no longer exists.")
    row = db.one("SELECT * FROM moves WHERE game_id=? AND ply=?", (c["game_id"], c["ply"]))
    board = chess.Board(c["fen"])
    played = chess.Move.from_uci(c["played_uci"])
    return {
        "id": c["id"], "fen": c["fen"], "side": "white" if board.turn else "black",
        "played_uci": c["played_uci"], "played_san": board.san(played) if board.is_legal(played) else "",
        "theme": c["theme"], "theme_label": tactics.THEME_LABELS.get(c["theme"], c["theme"]),
        "phase": c["phase"], "game_id": c["game_id"], "ply": c["ply"], "opp_name": c["opp_name"],
        "opp_rating": c["opp_rating"], "end_time": c["end_time"], "opening": c["opening"],
        "success_days": len(json.loads(c["success_days"])), "required_days": REQUIRED_DAYS,
        "attempts": c["attempts"], "retired": bool(c["retired_on"]), "due": c["due"],
        "win_before": row["win_before"] if row else None,
        "win_after": row["win_after"] if row else None,
        "move_number": board.fullmove_number, "legal": [m.uci() for m in board.legal_moves],
        "hint": c["best_uci"][:2], "check": board.is_check(),
    }


def schedule(card: dict, correct: bool, day: str) -> dict:
    """New scheduling fields after the first attempt of a day."""
    days = json.loads(card["success_days"] or "[]")
    if correct:
        if day not in days:
            days.append(day)
        stage = card["stage"] + 1
        out = {"stage": stage, "success_days": json.dumps(days), "due": day_add(day, INTERVALS[min(stage, len(INTERVALS)) - 1])}
        if len(days) >= REQUIRED_DAYS:
            out["retired_on"] = day
        return out
    return {"stage": 0, "due": day_add(day, 1), "retired_on": None}


def answer(db: DB, engine, card_id: int, uci: str | None, day: str | None = None, hinted: bool = False) -> dict:
    """Judge a try at a card. A solve after a hint is shown as right, but the card comes back
    tomorrow and the day does not count towards retiring it."""
    day = day or today()
    card = db.one("SELECT * FROM cards WHERE id=?", (card_id,))
    if not card:
        raise KeyError("That card no longer exists.")
    board = chess.Board(card["fen"])
    row = db.one("SELECT * FROM moves WHERE game_id=? AND ply=?", (card["game_id"], card["ply"]))
    best = chess.Move.from_uci(card["best_uci"])
    verdict = None
    correct, also_good = False, False
    if uci:
        if uci == card["best_uci"]:
            correct = True
        else:
            verdict = analysis.analyse_single(engine, card["fen"], uci, CHECK_NODES)
            if uci != card["played_uci"] and verdict["loss"] <= ACCEPT_MARGIN:
                correct = also_good = True

    first = card["last_day"] != day
    unaided = correct and not hinted
    with db.tx():
        db.insert("card_reviews", {"card_id": card_id, "ts": now(), "day": day, "correct": int(unaided),
                                   "uci": uci or "", "first_today": int(first)})
        fields = {"attempts": card["attempts"] + 1, "correct": card["correct"] + int(unaided), "last_day": day}
        if first:
            if correct and hinted:
                fields["due"] = day_add(day, 1)  # progress so far is kept
            else:
                fields.update(schedule(card, correct, day))
        db.update("cards", "id", card_id, fields)
    card = db.one("SELECT * FROM cards WHERE id=?", (card_id,))

    out = {
        "correct": correct, "also_good": also_good, "counted": first, "hinted": bool(correct and hinted),
        "best_uci": card["best_uci"], "best_san": board.san(best),
        "success_days": len(json.loads(card["success_days"])), "required_days": REQUIRED_DAYS,
        "retired": bool(card["retired_on"]), "due": card["due"],
    }
    original = explain.explain(row, row["color"]) if row else None
    if original:
        out["original"] = {"why": original["why"], "san": row["san"], "line": original["punish_line"]}
        out["best_why"] = original["better"] or f"{out['best_san']} was the move."
        out["best_line"] = original["best_line"]
    if verdict is not None:
        out["your_san"] = verdict["san"]
        if not correct and uci != card["played_uci"]:
            e = explain.explain(verdict, verdict["color"])
            out["your_why"] = e["why"]
            out["your_line"] = e["punish_line"]
    return out
