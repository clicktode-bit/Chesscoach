"""Quick trainers: puzzle rush, "safe or blunder?", positions to play out again, opening trouble spots."""

from __future__ import annotations

import json
import random

import chess

from . import explain, pack, profile, puzzles, tactics
from .db import DB, now, today

RUSH_MODES = {
    "rush3": {"label": "3 minute rush", "seconds": 180, "strikes": 3},
    "rush5": {"label": "5 minute rush", "seconds": 300, "strikes": 3},
    "survival": {"label": "Survival", "seconds": None, "strikes": 3},
    "streak": {"label": "Streak", "seconds": None, "strikes": 1},
}
RUSH_LENGTH = 70
RUSH_STEP = 35  # rating points each puzzle is harder than the one before
CHECK_SIZE = 12
KINDS = tuple(RUSH_MODES) + ("check", "pair", "slip", "find", "threat", "openings", "mates", "vision", "blind", "clock")
CONCRETE = {"hung_piece", "allowed_mate", "allowed_fork", "allowed_pin", "allowed_discovered", "loses_material",
            "bad_exchange", "allowed_threat"}


def best(db: DB, kind: str) -> int:
    return db.scalar("SELECT COALESCE(MAX(score),0) FROM drill_runs WHERE kind=?", (kind,))


def finish(db: DB, kind: str, score: int, total: int, top: int = 0, day: str | None = None) -> dict:
    """Keep the result of one run."""
    if kind not in KINDS:
        raise ValueError("Unknown exercise.")
    total = max(0, min(int(total), 500))
    score = max(0, min(int(score), total))
    if not total:
        return {"best": best(db, kind), "record": False}
    before = best(db, kind)
    db.insert("drill_runs", {"ts": now(), "day": day or today(), "kind": kind, "score": score, "total": total,
                             "top_rating": max(0, min(int(top), 3500))})
    return {"best": max(before, score), "record": score > before and before > 0}


# ---------------------------------------------------------------- puzzle rush

def _mates(board: chess.Board) -> dict:
    """{move: position} for every move that mates at once: any of them solves a mating puzzle."""
    out = {}
    for move in board.legal_moves:
        board.push(move)
        if board.is_checkmate():
            out[move.uci()] = board.fen()
        board.pop()
    return out


def _playable(data: dict) -> dict:
    """A puzzle with everything the screen needs to judge moves without asking again."""
    p = data["puzzle"]
    board = chess.Board(p["fen"])
    side = "white" if board.turn else "black"
    steps = []
    solution = p["solution"]
    for k in range(0, len(solution), 2):
        step = {"fen": board.fen(), "legal": [m.uci() for m in board.legal_moves], "check": board.is_check(),
                "move": solution[k], "mates": _mates(board)}
        board.push_uci(solution[k])
        step["after"] = board.fen()
        step["reply"] = solution[k + 1] if k + 1 < len(solution) else None
        if step["reply"]:
            board.push_uci(step["reply"])
        steps.append(step)
    return {"id": p["id"], "rating": p["rating"], "side": side, "last": p["lastMove"], "theme": data["theme"],
            "theme_label": tactics.THEME_LABELS.get(data["theme"], data["theme"]), "steps": steps}


def rush(db: DB, mode: str, rng: random.Random | None = None) -> dict:
    if mode not in RUSH_MODES:
        raise ValueError("Unknown exercise.")
    start = max(400, puzzles.puzzle_target(db) - 800)
    used, items = set(), []
    for i in range(RUSH_LENGTH):
        found = pack.sample(1, min(2450, start + i * RUSH_STEP), exclude=used, rng=rng)
        if not found:
            break
        used.add(found[0]["puzzle"]["id"])
        items.append(_playable(found[0]))
    if not items:
        raise ValueError("The built-in puzzle pack is missing.")
    return dict(RUSH_MODES[mode], mode=mode, puzzles=items, best=best(db, mode))


# ---------------------------------------------------------------- safe or blunder?

def _was_recapture(db: DB, row: dict, board: chess.Board, move: chess.Move) -> bool:
    prev = db.one("SELECT fen, uci FROM moves WHERE game_id=? AND ply=?", (row["game_id"], row["ply"] - 1))
    if not prev or not board.is_capture(move):
        return False
    last = chess.Move.from_uci(prev["uci"])
    return chess.Board(prev["fen"]).is_capture(last) and last.to_square == move.to_square


def _question(db: DB, row: dict, blunder: bool) -> dict | None:
    board = chess.Board(row["fen"])
    move = chess.Move.from_uci(row["uci"])
    if board.legal_moves.count() < 6:
        return None
    after = board.copy(stack=False)
    after.push(move)
    if after.is_game_over():
        return None
    refutation = json.loads(row["refutation"] or "[]")
    if blunder:
        if not refutation:
            return None
        why = explain.why_bad(row, board, row["is_user"] == 1)
        line = explain.line_steps(after.fen(), refutation, 6)
    else:
        if _was_recapture(db, row, board, move):
            return None
        bait = tactics.offered_piece(board, move)
        if bait and tactics.sacrifice(board, move):
            why = f"It looks loose, but it works: taking the {bait[0]} on {bait[1]} does not pay."
        elif row["uci"] == row["best_uci"]:
            why = "A sound move: it was the engine's first choice."
        else:
            why = "A sound move: nothing is lost by it."
        line = explain.line_steps(after.fen(), refutation, 6)
    return {
        "game_id": row["game_id"], "ply": row["ply"], "fen": row["fen"], "uci": row["uci"], "san": row["san"],
        "after": after.fen(), "side": "white" if board.turn else "black", "yours": row["is_user"] == 1,
        "game": profile.game_label(row), "number": row["move_number"], "answer": "blunder" if blunder else "safe",
        "why": why, "best_uci": row["best_uci"], "best_san": row["best_san"], "line": line,
    }


def _tempting(row: dict) -> bool:
    """Good moves that look as if they might be mistakes make the better questions."""
    board = chess.Board(row["fen"])
    move = chess.Move.from_uci(row["uci"])
    return board.is_capture(move) or board.gives_check(move) or board.is_attacked_by(not board.turn, move.to_square)


def check(db: DB, count: int = CHECK_SIZE, rng: random.Random | None = None) -> dict:
    """Positions from your games, each with the move that was played: was it safe or a blunder?"""
    rng = rng or random
    rows = db.query(
        "SELECT m.game_id, m.ply, m.fen, m.uci, m.san, m.best_uci, m.best_san, m.loss, m.is_user, m.move_number, m.phase, "
        "m.motifs, m.details, m.refutation, m.pv, m.mate_before, m.mate_after, m.eval_before, m.eval_after, m.win_before, "
        "m.win_after, m.color, g.opp_name, g.end_time, g.result FROM moves m JOIN games g ON g.id=m.game_id "
        "WHERE g.status='done' AND m.move_number>=6 AND m.grade<>'book' AND m.win_before BETWEEN 12 AND 94 "
        "AND (m.loss>=20 OR m.loss<1)")
    # Your own moves come up a little more often than your opponents'.
    rows.sort(key=lambda r: rng.random() * (0.6 if r["is_user"] else 1.0))
    # A fair question needs something concrete to find, not a slow positional slip.
    blunders = [r for r in rows if r["loss"] >= 20 and CONCRETE & set(json.loads(r["motifs"] or "[]"))]
    sound = [r for r in rows if r["loss"] < 1]
    wanted_bad = min(len(blunders), rng.randint(count // 2 - 1, count // 2 + 1))
    per_game: dict[int, int] = {}
    chosen = []

    def take(pool, how_many, blunder, accept=lambda r: True):
        for r in pool:
            if how_many <= 0:
                break
            if per_game.get(r["game_id"], 0) >= 2 or not accept(r):
                continue
            item = _question(db, r, blunder)
            if item and not any(q["fen"] == item["fen"] for q in chosen):
                chosen.append(item)
                per_game[r["game_id"]] = per_game.get(r["game_id"], 0) + 1
                how_many -= 1
        return how_many

    take(blunders, wanted_bad, True)
    safe = count - len(chosen)
    left = take(sound, (2 * safe) // 3, False, _tempting)
    take(sound, safe - (2 * safe) // 3 + left, False)
    kinds = {q["answer"] for q in chosen}
    if len(chosen) < 6 or len(kinds) < 2:
        return {"questions": [], "best": best(db, "check")}
    rng.shuffle(chosen)
    return {"questions": chosen, "best": best(db, "check")}


# ---------------------------------------------------------------- play it out

def scenarios(db: DB, limit: int = 12) -> dict:
    """Moments from your own games to play again: wins that got away, and bad positions to hold."""
    games = db.query("SELECT id, user_color, result, opp_name, opp_rating, end_time, opening FROM games "
                     "WHERE status='done' AND platform<>'sparring' ORDER BY end_time DESC")
    rows: dict[int, list] = {}
    for r in db.query("SELECT game_id, ply, fen, san, move_number, win_before, eval_before FROM moves "
                      "WHERE is_user=1 AND move_number>=10 ORDER BY game_id, ply"):
        rows.setdefault(r["game_id"], []).append(r)
    played: dict[str, list] = {}
    for b in db.query("SELECT start_fen, result FROM bot_games WHERE status='finished' AND start_fen IS NOT NULL"):
        played.setdefault(b["start_fen"], []).append(b["result"])
    out = {"convert": [], "defend": []}
    wanted = {
        "convert": (("loss", "draw"), lambda r: r["win_before"] >= 85, ("win",)),
        "defend": (("loss",), lambda r: r["move_number"] >= 14 and 12 <= r["win_before"] <= 35, ("win", "draw")),
    }
    for g in games:
        for kind, (results, test, success) in wanted.items():
            if g["result"] not in results or len(out[kind]) >= limit * 2:
                continue
            row = next((r for r in rows.get(g["id"], []) if test(r)), None)
            if not row:
                continue
            board = chess.Board(row["fen"])
            if board.is_game_over() or board.legal_moves.count() < 2:
                continue
            tries = played.get(row["fen"], [])
            out[kind].append({
                "game_id": g["id"], "ply": row["ply"], "fen": row["fen"], "side": g["user_color"],
                "move_number": row["move_number"], "win": round(row["win_before"]), "eval": row["eval_before"],
                "game": profile.game_label(g), "opening": g["opening"], "opp_rating": g["opp_rating"],
                "tries": len(tries), "solved": any(t in success for t in tries),
            })
    for kind in out:  # open ones first, newest first among them
        out[kind].sort(key=lambda s: s["solved"])
        out[kind] = out[kind][:limit]
    return out


def opening_spots(db: DB, limit: int = 10) -> list[dict]:
    """Opening positions where you chose a poor move, the repeated and costly ones first."""
    rows = db.query(
        "SELECT m.game_id, m.ply, m.fen, m.uci, m.san, m.best_uci, m.best_san, m.loss, m.grade, m.move_number, "
        "g.opening, g.end_time, g.user_color FROM moves m JOIN games g ON g.id=m.game_id "
        "WHERE g.status='done' AND m.is_user=1 AND m.move_number<=12 ORDER BY g.end_time")
    spots: dict[str, list] = {}
    for r in rows:
        spots.setdefault(" ".join(r["fen"].split()[:4]), []).append(r)
    carded = {(c["game_id"], c["ply"]) for c in db.query("SELECT game_id, ply FROM cards")}
    out = []
    for seen in spots.values():
        poor = [r for r in seen if r["loss"] >= 5 and r["grade"] != "book"]
        if not poor:
            continue
        last = poor[-1]
        out.append({
            "game_id": last["game_id"], "ply": last["ply"], "fen": last["fen"], "side": last["user_color"],
            "move_number": last["move_number"], "opening": last["opening"], "played": last["san"],
            "played_uci": last["uci"], "best": last["best_san"], "best_uci": last["best_uci"],
            "times": len(poor), "reached": len(seen), "loss": round(sum(r["loss"] for r in poor) / len(poor)),
            "card": any((r["game_id"], r["ply"]) in carded for r in poor),
        })
    out.sort(key=lambda s: (-s["times"] * s["loss"], -s["loss"]))
    return out[:limit]


def overview(db: DB) -> dict:
    plays = scenarios(db)
    total = db.one("SELECT COALESCE(SUM(score),0) AS s, COALESCE(SUM(total),0) AS t FROM drill_runs WHERE kind='check'")
    return {
        "modes": [dict(v, id=k, best=best(db, k)) for k, v in RUSH_MODES.items()],
        "pack": pack.size(),
        "check": {"best": best(db, "check"), "size": CHECK_SIZE,
                  "accuracy": round(100 * total["s"] / total["t"]) if total["t"] else None},
        "convert": plays["convert"], "defend": plays["defend"], "openings": opening_spots(db),
    }
