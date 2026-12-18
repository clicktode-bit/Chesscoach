"""Puzzles mined from your own games, topped up from the built-in Lichess pack (and optionally lichess.org)."""

from __future__ import annotations

import json
import random
import time

import chess
import requests

from . import adapt, analysis, explain, pack, tactics
from .db import DB, now, today
from .engine import pov, win_percent
from .importers import USER_AGENT

ACCEPT_MARGIN = 2.0
OWN_SHARE = 0.4  # of a set, from positions in your own games
LICHESS_ANGLE = {
    "mate": "mate", "fork": "fork", "pin": "pin", "discovered": "discoveredAttack",
    "hanging": "hangingPiece", "material": "crushing", "defence": "defensiveMove",
    "endgame": "endgame", "opening": "opening", "positional": "middlegame",
}


# ---------------------------------------------------------------- mining

def is_candidate(prev: dict | None, r: dict) -> bool:
    if prev is None or r["move_number"] < 5 or prev["loss"] < 8 or r["gap"] < 20:
        return False
    if r["is_user"] and r["grade"] in ("blunder", "miss"):
        return False  # already a blunder card
    best_win = r["win_before"]
    second = best_win - r["gap"]
    if not (best_win >= 60 or (best_win >= 40 and second <= 20)):
        return False
    board = chess.Board(r["fen"])
    if board.legal_moves.count() < 3:
        return False
    best = chess.Move.from_uci(r["best_uci"])
    before = chess.Board(prev["fen"])
    last = chess.Move.from_uci(prev["uci"])
    if before.is_capture(last) and best.to_square == last.to_square and board.is_capture(best):
        return False  # a plain recapture teaches nothing
    return True


def build_solution(engine, r: dict, nodes: int) -> list[str]:
    """The best move, extended while the follow-up is also clearly forced."""
    pv = json.loads(r["pv"] or "[]")
    solution = [r["best_uci"]]
    if len(pv) < 3 or pv[0] != r["best_uci"]:
        return solution
    board = chess.Board(r["fen"])
    mating = bool(r["mate_before"] and 0 < r["mate_before"] <= 3)
    first = chess.Move.from_uci(pv[0])
    if not mating and not (board.gives_check(first) or board.is_capture(first)):
        return solution
    board.push(first)
    line = pv[1:]
    for _ in range(2):
        if len(line) < 2 or board.is_game_over():
            break
        reply = chess.Move.from_uci(line[0])
        if not board.is_legal(reply):
            break
        board.push(reply)
        res = engine.analyse(board, nodes, multipv=2)
        if not res[0]["pv"]:
            break
        color = "white" if board.turn else "black"
        win = win_percent(pov(res[0]["cp"], color))
        second = win_percent(pov(res[1]["cp"], color)) if len(res) > 1 else 0.0
        move = chess.Move.from_uci(res[0]["pv"][0])
        forced = win >= 60 and win - second >= 25
        mate_now = mating and res[0]["mate"] is not None
        if not (forced or mate_now):
            break
        solution += [reply.uci(), move.uci()]
        board.push(move)
        line = res[0]["pv"][1:]
    return solution


def mine_from_game(db: DB, game_id: int, engine, nodes: int) -> int:
    rows = db.query("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (game_id,))
    added, prev = 0, None
    recent: dict[str, int] = {}
    for r in rows:
        repeat = r["ply"] - recent.get(r["best_uci"], -99) <= 6
        if is_candidate(prev, r) and not repeat and not db.one("SELECT id FROM puzzles WHERE fen=?", (r["fen"],)):
            recent[r["best_uci"]] = r["ply"]
            board = chess.Board(r["fen"])
            best = chess.Move.from_uci(r["best_uci"])
            tags, _ = tactics.best_move_motifs(board, best, json.loads(r["pv"]), r["mate_before"])
            if not tags and tactics.threat_of(board, best) is not None:
                tags = ["material"]
            theme = tactics.theme_of(tags, r["phase"])
            if theme == "positional" and r["win_before"] < 60:
                theme = "defence"
            solution = build_solution(engine, r, nodes)
            themes = sorted({theme} | {tactics.theme_of([t]) for t in tags} | ({r["phase"]} if r["phase"] != "middlegame" else set()))
            difficulty = 900 + 150 * (len(solution) // 2) + (250 if theme in ("positional", "defence") else 0)
            if db.insert("puzzles", {
                "source": "own" if r["is_user"] else "opponent", "game_id": game_id, "ply": r["ply"],
                "fen": r["fen"], "solution": json.dumps(solution), "theme": theme,
                "themes": json.dumps(themes), "phase": r["phase"], "difficulty": difficulty,
                "last_move": prev["uci"], "created_at": now(),
            }, ignore=True):
                added += 1
        prev = r
    return added


# ---------------------------------------------------------------- Lichess top-up

def _latest_rated(db: DB):
    return db.one("SELECT user_rating, platform FROM games WHERE user_rating IS NOT NULL AND platform IN ('chesscom','lichess') "
                  "AND time_class IN ('rapid','blitz') ORDER BY end_time DESC LIMIT 1")


def user_rating(db: DB) -> int:
    r = _latest_rated(db)
    return int(r["user_rating"]) if r else 1000


def user_platform(db: DB) -> str:
    """The site that rating comes from; their number scales differ."""
    r = _latest_rated(db)
    return r["platform"] if r else "chesscom"


def difficulty_word(rating: int) -> str:
    if rating < 1100:
        return "easiest"
    if rating < 1350:
        return "easier"
    if rating < 1750:
        return "normal"
    if rating < 2000:
        return "harder"
    return "hardest"


def parse_lichess(data: dict, theme: str) -> dict | None:
    p = data.get("puzzle") or {}
    fen, solution = p.get("fen"), p.get("solution")
    if not fen or not solution:
        return None
    board = chess.Board(fen)
    for u in solution:
        m = chess.Move.from_uci(u)
        if not board.is_legal(m):
            return None
        board.push(m)
    themes = p.get("themes", [])
    own = theme
    if own in ("mix", "tactics", ""):
        own = next((k for k, v in LICHESS_ANGLE.items() if v in themes), "material")
    phase = "endgame" if "endgame" in themes else "opening" if "opening" in themes else "middlegame"
    tags = {own} | {k for k, v in LICHESS_ANGLE.items() if v in themes}
    return {
        "source": "lichess", "external_id": p.get("id"), "fen": fen, "solution": json.dumps(solution),
        "theme": own, "themes": json.dumps(sorted(tags)), "phase": phase,
        "difficulty": p.get("rating"), "last_move": p.get("lastMove"), "created_at": now(),
    }


def puzzle_target(db: DB) -> int:
    """The puzzle rating that suits the user: see adapt.py."""
    return max(600, min(2300, adapt.rating(db)))


def add_from_pack(db: DB, theme: str, count: int, target: int | None = None) -> int:
    """Top up from the puzzles that ship with the app, close to `target` rating."""
    def wanted(own, tags):
        if theme in ("", "mix"):
            return True
        return own == theme or LICHESS_ANGLE.get(theme) in tags

    used = {r["external_id"] for r in db.query("SELECT external_id FROM puzzles WHERE source='lichess'")}
    added = 0
    for data in pack.sample(count, target or puzzle_target(db), wanted, used):
        row = parse_lichess(data, theme if theme not in ("", "mix") else data["theme"])
        if row and db.insert("puzzles", row, ignore=True):
            added += 1
    return added


def fetch_lichess(db: DB, theme: str, count: int, session=None) -> int:
    s = session or requests.Session()
    added = 0
    params = {"difficulty": difficulty_word(user_rating(db))}
    if theme in LICHESS_ANGLE:
        params["angle"] = LICHESS_ANGLE[theme]
    for _ in range(count + 3):
        if added >= count:
            break
        try:
            r = s.get("https://lichess.org/api/puzzle/next", params=params,
                      headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=8)
            if r.status_code != 200:
                break
            row = parse_lichess(r.json(), theme)
        except (requests.RequestException, ValueError):
            break
        if row and db.insert("puzzles", row, ignore=True):
            added += 1
        time.sleep(0.25)
    return added


# ---------------------------------------------------------------- selection and play

def _matching(db: DB, theme: str, day: str, unsolved_only: bool = True) -> list[int]:
    sql = "SELECT id, theme, themes, phase FROM puzzles p WHERE NOT EXISTS (SELECT 1 FROM puzzle_attempts a WHERE a.puzzle_id=p.id AND a.day=?)"
    args = [day]
    if unsolved_only:
        sql += " AND NOT EXISTS (SELECT 1 FROM puzzle_attempts a WHERE a.puzzle_id=p.id AND a.correct=1)"
    rows = db.query(sql, args)
    if theme == "tactics":
        rows = [r for r in rows if r["theme"] in adapt.TACTICAL]
    elif theme and theme != "mix":
        rows = [r for r in rows if r["theme"] == theme or theme in json.loads(r["themes"] or "[]") or r["phase"] == theme]
    ids = [r["id"] for r in rows]
    random.shuffle(ids)
    return ids


def _choose(db: DB, theme: str, count: int, day: str, taken: set, offline: bool) -> list[int]:
    """Some puzzles of one theme: part from your own games, the rest from the pack at your level there."""
    target = adapt.theme_rating(db, theme)

    def candidates():
        ids = [i for i in _matching(db, theme, day) if i not in taken]
        if not ids:
            return [], []
        marks = ",".join("?" * len(ids))
        info = {r["id"]: r for r in db.query(f"SELECT id, source, difficulty FROM puzzles WHERE id IN ({marks})", ids)}
        own = [i for i in ids if info[i]["source"] != "lichess"]
        near = [i for i in ids if info[i]["source"] == "lichess" and abs((info[i]["difficulty"] or 0) - target) <= 175]
        return own, near

    own, near = candidates()
    mine = min(len(own), int(count * OWN_SHARE + random.random()))
    short = count - mine - len(near)
    if short > 0 and offline and add_from_pack(db, theme, short, target):
        own, near = candidates()
    chosen = own[:mine] + near[:count - mine]
    return chosen + own[mine:][:count - len(chosen)]


def pick(db: DB, theme: str, count: int, day: str | None = None, online: bool | None = None, session=None,
         offline: bool = True) -> list[int]:
    """Puzzles for a set, aimed at your rating. A mixed set leans towards your weak themes (adapt.py);
    "tactics" is a mixed set of the tactical themes only.

    Puzzles come from your own games and the built-in pack, then (if allowed) lichess.org.
    """
    day = day or today()
    if online is None:
        online = bool(db.get("online_puzzles"))
    ids: list[int] = []
    if theme in ("", "mix"):
        wanted = adapt.quotas(db, count)
    elif theme == "tactics":
        wanted = adapt.quotas(db, count, themes=adapt.TACTICAL)
    else:
        wanted = [(theme, count)]
    for name, number in wanted:
        ids += _choose(db, name, number, day, set(ids), offline)
    random.shuffle(ids)
    if len(ids) < count and online:
        if fetch_lichess(db, theme, count - len(ids), session=session):
            ids += [i for i in _matching(db, theme, day) if i not in ids]
    for fallback_theme, unsolved in ((theme, True), ("mix", True), (theme, False), ("mix", False)):
        if len(ids) >= count:
            break
        ids += [i for i in _matching(db, fallback_theme, day, unsolved) if i not in ids]
    return ids[:count]


def view(db: DB, puzzle_id: int) -> dict:
    p = db.one("SELECT p.*, g.opp_name, g.end_time, g.user_color FROM puzzles p LEFT JOIN games g ON g.id=p.game_id WHERE p.id=?", (puzzle_id,))
    if not p:
        raise KeyError("That puzzle no longer exists.")
    board = chess.Board(p["fen"])
    if p["source"] == "lichess":
        origin = "Lichess puzzle database"
    elif p["source"] == "own":
        origin = f"A chance you took in your game vs {p['opp_name']}" if p["opp_name"] else "From your own game"
    else:
        origin = f"Your opponent's chance in your game vs {p['opp_name']}" if p["opp_name"] else "From your own game"
    return {
        "id": p["id"], "fen": p["fen"], "side": "white" if board.turn else "black",
        "theme": p["theme"], "theme_label": tactics.THEME_LABELS.get(p["theme"], p["theme"]),
        "origin": origin, "difficulty": p["difficulty"], "last_move": p["last_move"],
        "steps": (len(json.loads(p["solution"])) + 1) // 2,
        "legal": [m.uci() for m in board.legal_moves], "hint": json.loads(p["solution"])[0][:2],
        "check": board.is_check(), "game_id": p["game_id"], "ply": p["ply"],
    }


def _record(db: DB, p: dict, correct: bool, day: str) -> bool:
    """Only the first finished try of a day counts toward your success rate."""
    if db.one("SELECT id FROM puzzle_attempts WHERE puzzle_id=? AND day=?", (p["id"], day)):
        return False
    db.insert("puzzle_attempts", {"puzzle_id": p["id"], "ts": now(), "day": day, "correct": int(correct), "theme": p["theme"]})
    return True


def attempt(db: DB, engine, puzzle_id: int, moves: list[str], giveup: bool = False, day: str | None = None,
            hinted: bool = False) -> dict:
    """`moves` are the solver's moves so far; the last one is being judged. A solve with a hint
    counts as tried but not as solved, so it cannot raise your puzzle rating."""
    day = day or today()
    p = db.one("SELECT * FROM puzzles WHERE id=?", (puzzle_id,))
    if not p:
        raise KeyError("That puzzle no longer exists.")
    solution = json.loads(p["solution"])
    full = explain.line_steps(p["fen"], solution, limit=len(solution))
    if giveup or not moves:
        _record(db, p, False, day)
        return {"status": "shown", "line": full}
    k = len(moves) - 1
    if 2 * k >= len(solution):
        raise ValueError("This puzzle is already solved.")
    board = chess.Board(p["fen"])
    for i in range(k):
        board.push_uci(solution[2 * i])
        board.push_uci(solution[2 * i + 1])
    mv = chess.Move.from_uci(moves[-1])
    if not board.is_legal(mv):
        raise ValueError("That move is not legal here.")
    after = board.copy(stack=False)
    after.push(mv)
    right = moves[-1] == solution[2 * k] or after.is_checkmate()
    alternative, verdict = False, None
    if not right and p["source"] != "lichess":
        verdict = analysis.analyse_single(engine, board.fen(), moves[-1], 300_000)
        right = alternative = verdict["loss"] <= ACCEPT_MARGIN
    if not right:
        _record(db, p, False, day)
        if verdict is None:
            verdict = analysis.analyse_single(engine, board.fen(), moves[-1], 200_000)
        e = explain.explain(verdict, verdict["color"])
        why = e["why"] if verdict["loss"] >= 5 else "A reasonable move, but there is something much stronger."
        return {"status": "wrong", "why": why, "line": e["punish_line"], "fen": board.fen()}
    if not alternative and 2 * k + 2 < len(solution) and not after.is_checkmate():
        reply = solution[2 * k + 1]
        after.push_uci(reply)
        return {"status": "continue", "reply": reply, "fen": after.fen(),
                "legal": [m.uci() for m in after.legal_moves]}
    counted = _record(db, p, not hinted, day)
    return {"status": "solved", "counted": counted, "alternative": alternative, "line": full,
            "fen": after.fen()}


def stats(db: DB, day: str) -> dict:
    return {
        "available": db.scalar("SELECT COUNT(*) FROM puzzles"),
        "pack": pack.size(),
        "own": db.scalar("SELECT COUNT(*) FROM puzzles WHERE source<>'lichess'"),
        "attempted": db.scalar("SELECT COUNT(*) FROM puzzle_attempts"),
        "correct": db.scalar("SELECT COALESCE(SUM(correct),0) FROM puzzle_attempts"),
        "today": db.scalar("SELECT COUNT(*) FROM puzzle_attempts WHERE day=?", (day,)),
        "themes": db.query(
            "SELECT theme, COUNT(*) AS n, "
            "(SELECT COUNT(*) FROM puzzle_attempts a WHERE a.theme=p.theme) AS tried, "
            "(SELECT COALESCE(SUM(correct),0) FROM puzzle_attempts a WHERE a.theme=p.theme) AS solved "
            "FROM puzzles p GROUP BY theme ORDER BY n DESC"),
    }
