"""Exercises beyond puzzles, each training one thing that decides games.

pair      two moves from a real position, one of them a blunder: play the other
slip      step through a stretch of a game and say which move went wrong
find      the best move, with no hint whether it attacks, defends or simply improves
threat    positions where something is coming and has to be met
openings  your own opening trouble spots, to solve
mates     named mating patterns against the clock
vision    keeping a board in your head
blind     mate in one with the pieces only written down
clock     which moves deserve your time
endgames  classic endings to play out against Stockfish

Positions come from your analysed games and from the built-in puzzle pack, so everything works offline.
"""

from __future__ import annotations

import functools
import json
import random
from collections import Counter
from datetime import date

import chess

from . import analysis, drills, explain, pack, profile, puzzles, tactics
from .db import DB, day_add, now, today

ACCEPT = 4.0          # win-chance points: a move this close to the best one counts
CLOCK_ACCEPT = 5.0
CHECK_NODES = 400_000
FORGET_DAYS = 30      # after this long a solved position may come round again
RECENT = 30           # answers in "lately"
CLEAR = 7.0           # the best move is at least this much better than the next one
FORCED = 15.0         # ... and here nothing else comes close
CLOCK_SECONDS = 15    # of the shared budget, per position
SLIP_LOSS = 20.0
LEVELLED = ("threat", "mates", "blind")  # made from rated puzzles, so they keep a level of their own

# own: needs analysed games. size: positions in a set. pace: seconds a go, for the daily plan.
EXERCISES = {
    "pair": {"label": "Pick the safe move", "size": 10, "pace": 25, "own": True,
             "text": "Two moves from a real position. One of them is a blunder: play the other."},
    "slip": {"label": "Spot the slip", "size": 6, "pace": 50, "own": True,
             "text": "Step through a stretch of one of your games and say which move went wrong."},
    "find": {"label": "Best move, no hints", "size": 8, "pace": 40, "own": True,
             "text": "Attack, defence or a quiet move: you are not told which, just as in a game."},
    "threat": {"label": "Stop the threat", "size": 8, "pace": 40, "own": False,
               "text": "Something is coming. Find the defence that holds."},
    "openings": {"label": "Opening fixer", "size": 8, "pace": 30, "own": True,
                 "text": "Early positions where your games went wrong. Find the better move."},
    "mates": {"label": "Mate patterns", "size": 10, "pace": 20, "own": False,
              "text": "Named mating patterns against the clock. Beat your best time."},
    "vision": {"label": "Board vision", "size": 8, "pace": 25, "own": False,
               "text": "Remember a board, follow moves in your head, count checks and loose pieces."},
    "blind": {"label": "Blindfold mates", "size": 6, "pace": 45, "own": False,
              "text": "The pieces are only written down. Find the mate in one on an empty board."},
    "clock": {"label": "Clock sense", "size": 10, "pace": 15, "own": True,
              "text": "One shared clock. Spend it on the critical moments and move on from the easy ones."},
}

# id, name, Lichess puzzle theme, what it is
PATTERNS = (
    ("mixed", "Mixed", None, "Every kind of mate."),
    ("mate1", "Mate in one", "mateIn1", "See it at a glance."),
    ("mate2", "Mate in two", "mateIn2", "One forcing move, then the finish."),
    ("backrank", "Back rank", "backRankMate", "The king is shut in on its own back rank."),
    ("smothered", "Smothered", "smotheredMate", "A knight mates a king buried among its own pieces."),
    ("opera", "Opera", "operaMate", "A rook mates along the back rank, backed up by a bishop."),
    ("pillsbury", "Pillsbury", "pillsburysMate", "A rook gives mate while a bishop holds the king in."),
    ("epaulette", "Epaulette", "epauletteMate", "The king's own pieces sit on both its shoulders."),
    ("corner", "Corner", "cornerMate", "A king held in the corner, finished off by a knight."),
    ("hook", "Hook", "hookMate", "Rook, knight and pawn guard each other around the king."),
    ("arabian", "Arabian", "arabianMate", "Knight and rook trap the king in the corner."),
    ("anastasia", "Anastasia", "anastasiaMate", "A knight and a rook pin the king against the side of the board."),
    ("killbox", "Kill box", "killBoxMate", "A rook beside the king, with the queen closing the box."),
    ("swallow", "Swallow's tail", "swallowstailMate", "A queen mates a king whose own pieces block the way back."),
    ("morphy", "Morphy", "morphysMate", "A bishop gives check while a rook cuts the king off."),
    ("swine", "Blind swine", "blindSwineMate", "Two rooks on the seventh rank."),
    ("dovetail", "Dovetail", "dovetailMate", "A queen mates from the diagonal, two escapes blocked by friends."),
)

ENDGAMES = (
    {"id": "queen", "label": "Queen against king", "side": "white", "goal": "win",
     "fen": "8/8/8/4k3/8/8/8/3QK3 w - - 0 1",
     "tip": "Use the queen to shrink the king's box, a knight's move away. Then bring your king. Watch for stalemate."},
    {"id": "rook", "label": "Rook against king", "side": "white", "goal": "win",
     "fen": "8/8/8/4k3/8/8/8/R3K3 w - - 0 1",
     "tip": "Cut the king off with the rook, march your king up, and check when the two kings face each other."},
    {"id": "bishops", "label": "Two bishops against king", "side": "white", "goal": "win",
     "fen": "8/8/8/4k3/8/8/8/2B1KB2 w - - 0 1",
     "tip": "Keep the bishops side by side so they form a wall, and drive the king into a corner."},
    {"id": "opposition", "label": "King and pawn: win it", "side": "white", "goal": "win",
     "fen": "4k3/8/4K3/4P3/8/8/8/8 w - - 0 1",
     "tip": "Your king belongs in front of the pawn. Take the opposition, and push only when it helps."},
    {"id": "hold", "label": "King and pawn: hold it", "side": "black", "goal": "draw",
     "fen": "8/4k3/8/8/4PK2/8/8/8 b - - 0 1",
     "tip": "Stay in front of the pawn. When the kings face off, step so that you can answer in kind."},
    {"id": "lucena", "label": "Rook endgame: build the bridge", "side": "white", "goal": "win",
     "fen": "1K1k4/1P6/8/8/8/8/r7/2R5 w - - 0 1",
     "tip": "Put your rook on the fourth rank, bring your king out, and block the checks with the rook."},
    {"id": "philidor", "label": "Rook endgame: the third-rank defence", "side": "black", "goal": "draw",
     "fen": "4k3/R7/7r/4P3/3K4/8/8/8 b - - 0 1",
     "tip": "Keep your rook on your third rank. Once the pawn steps onto it, drop to the far end and check from behind."},
    {"id": "queenpawn", "label": "Queen against a pawn on the seventh", "side": "white", "goal": "win",
     "fen": "K7/8/8/8/8/8/3pk3/7Q w - - 0 1",
     "tip": "Check or pin until the king has to stand in front of its pawn, then bring your king one step closer."},
    {"id": "wrongbishop", "label": "The wrong rook pawn", "side": "black", "goal": "draw",
     "fen": "6k1/8/7P/8/8/8/4B1K1/8 b - - 0 1",
     "tip": "The bishop cannot touch the corner square in front of the pawn. Get your king there and stay."},
)

PIECE_WORDS = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
               chess.QUEEN: "queen", chess.KING: "king"}
COLOUR = {chess.WHITE: "white", chess.BLACK: "black"}

COLUMNS = ("m.game_id, m.ply, m.color, m.is_user, m.move_number, m.phase, m.fen, m.uci, m.san, m.best_uci, m.best_san, "
           "m.loss, m.gap, m.grade, m.motifs, m.details, m.refutation, m.pv, m.mate_before, m.mate_after, m.eval_before, "
           "m.eval_after, m.win_before, m.win_after, m.time_spent, m.clock, m.time_pressure, g.user_color, g.opp_name, "
           "g.end_time, g.result")


def _rows(db: DB, where: str, params=()) -> list[dict]:
    return db.query(f"SELECT {COLUMNS} FROM moves m JOIN games g ON g.id=m.game_id WHERE g.status='done' AND {where} "
                    "ORDER BY g.end_time DESC, m.game_id, m.ply", params)


def _ref(r: dict) -> str:
    return f"{r['game_id']}:{r['ply']}"


def _concrete(r: dict) -> bool:
    """A mistake with something definite to point at, not a slow positional slip."""
    return any(f'"{tag}"' in (r["motifs"] or "") for tag in drills.CONCRETE)


def _previous(db: DB, r: dict) -> dict | None:
    return db.one("SELECT fen, uci FROM moves WHERE game_id=? AND ply=?", (r["game_id"], r["ply"] - 1))


def _recapture(prev: dict | None, board: chess.Board, uci: str) -> bool:
    move = chess.Move.from_uci(uci)
    if not prev or not board.is_capture(move):
        return False
    last = chess.Move.from_uci(prev["uci"])
    return chess.Board(prev["fen"]).is_capture(last) and last.to_square == move.to_square


def _base(r: dict, board: chess.Board) -> dict:
    return {"ref": _ref(r), "game_id": r["game_id"], "ply": r["ply"], "fen": r["fen"],
            "side": COLOUR[board.turn], "yours": bool(r["is_user"]), "game": profile.game_label(r),
            "number": r["move_number"], "check": board.is_check()}


# ---------------------------------------------------------------- which positions next

def _history(db: DB, exercise: str) -> dict:
    return {r["ref"]: r for r in db.query("SELECT ref, day, correct FROM exercise_answers WHERE exercise=? ORDER BY id", (exercise,))}


def _arrange(db: DB, exercise: str, candidates: list, count: int, day: str, rng, ref) -> list:
    """A few misses from earlier days first, then positions never seen; the rest only if nothing else is left."""
    seen = _history(db, exercise)
    retry, new, old, recent = [], [], [], []
    for c in candidates:
        h = seen.get(ref(c))
        if h is None:
            new.append(c)
        elif not h["correct"] and day > h["day"]:
            retry.append(c)
        elif day >= day_add(h["day"], FORGET_DAYS):
            old.append(c)
        else:
            recent.append(c)
    for group in (retry, new, old, recent):
        rng.shuffle(group)
    front = retry[:max(1, count // 3)]
    return front + new + old + retry[len(front):] + recent


def _take(ordered: list, count: int, build, per_game: int = 2) -> list[dict]:
    chosen, positions, games = [], set(), Counter()
    for r in ordered:
        if len(chosen) >= count:
            break
        key = " ".join(r["fen"].split()[:4])
        if key in positions or games[r["game_id"]] >= per_game:
            continue
        item = build(r)
        if item:
            chosen.append(item)
            positions.add(key)
            games[r["game_id"]] += 1
    return chosen


# ---------------------------------------------------------------- pick the safe move

def _pair_items(db: DB, count: int, day: str, rng) -> list[dict]:
    rows = [r for r in _rows(db, "m.loss>=? AND m.move_number>=6 AND m.grade<>'book' AND m.uci<>m.best_uci "
                                 "AND m.win_before BETWEEN 12 AND 94", (SLIP_LOSS,)) if _concrete(r)]

    def build(r):
        board = chess.Board(r["fen"])
        reply = json.loads(r["refutation"] or "[]")
        if board.legal_moves.count() < 6 or not reply:
            return None
        prev = _previous(db, r)
        if _recapture(prev, board, r["best_uci"]):
            return None  # taking back is too easy a choice
        options = [{"uci": r["uci"], "san": r["san"]}, {"uci": r["best_uci"], "san": r["best_san"]}]
        rng.shuffle(options)
        after = board.copy(stack=False)
        after.push_uci(r["uci"])
        return dict(_base(r, board), options=options, safe=r["best_uci"], bad=r["uci"], last=prev["uci"] if prev else None,
                    why=explain.why_bad(r, board, r["is_user"] == 1), line=explain.line_steps(after.fen(), reply, 6),
                    best_line=explain.line_steps(r["fen"], json.loads(r["pv"] or "[]"), 6))

    ordered = _arrange(db, "pair", rows, count, day, rng, _ref)
    return _take(ordered, count, build)


# ---------------------------------------------------------------- spot the slip

def _is_slip(m: dict) -> bool:
    return m["loss"] >= SLIP_LOSS and 12 <= m["win_before"] <= 94 and _concrete(m) and m["refutation"] not in (None, "", "[]")


def _window(moves: list[dict], i: int, before: int, after: int) -> tuple[int, int, list] | None:
    """A stretch around move i in which every other move is either clearly fine or clearly a blunder."""
    hi = min(i + after, len(moves) - 1)
    lo = min(i - before, hi - 5)  # at least six moves to look through
    if lo < 0 or moves[lo]["ply"] < 6:
        return None
    hits = []
    for j in range(lo, hi + 1):
        if _is_slip(moves[j]):
            hits.append(j)
        elif moves[j]["loss"] >= 8:
            return None  # half a mistake would make a fair answer a matter of opinion
    return (lo, hi, hits) if i in hits and len(hits) <= 2 else None


def _slip_items(db: DB, count: int, day: str, rng) -> list[dict]:
    games: dict[int, list] = {}
    for r in _rows(db, "g.id IN (SELECT id FROM games WHERE status='done' ORDER BY end_time DESC LIMIT 300)"):
        games.setdefault(r["game_id"], []).append(r)
    candidates = [{"ref": _ref(m), "game_id": gid, "i": i, "fen": m["fen"]}
                  for gid, moves in games.items() for i, m in enumerate(moves) if _is_slip(m) and m["move_number"] >= 6]

    def build(c):
        moves = games[c["game_id"]]
        layouts = [(b, a) for b in (2, 3, 4, 5) for a in (1, 2, 3)]
        rng.shuffle(layouts)
        found = next((w for b, a in layouts if (w := _window(moves, c["i"], b, a))), None)
        if not found:
            return None
        lo, hi, hits = found
        first = moves[lo]
        steps, answers = [], {}
        for j in range(lo, hi + 1):
            m = moves[j]
            board = chess.Board(m["fen"])
            board.push_uci(m["uci"])
            steps.append({"uci": m["uci"], "san": m["san"], "fen": board.fen(), "check": board.is_check(),
                          "number": f"{m['move_number']}{'.' if m['color'] == 'white' else '…'}", "yours": bool(m["is_user"])})
            if j in hits:
                before = chess.Board(m["fen"])
                answers[str(j - lo)] = {"why": explain.why_bad(m, before, m["is_user"] == 1), "best_uci": m["best_uci"],
                                        "best_san": m["best_san"], "fen": m["fen"],
                                        "line": explain.line_steps(board.fen(), json.loads(m["refutation"] or "[]"), 6)}
        prev = _previous(db, first)
        return {"ref": c["ref"], "game_id": c["game_id"], "ply": first["ply"], "fen": first["fen"], "side": first["user_color"],
                "game": profile.game_label(first), "check": chess.Board(first["fen"]).is_check(),
                "last": prev["uci"] if prev else None, "moves": steps, "answers": answers}

    ordered = _arrange(db, "slip", candidates, count, day, rng, lambda c: c["ref"])
    return _take(ordered, count, build, per_game=1)


# ---------------------------------------------------------------- threats

def threat(board: chess.Board) -> dict | None:
    """What the other side would do if it were their turn: a mate in one, or the capture that wins most."""
    if board.is_check():
        return None
    other = board.copy(stack=False)
    other.push(chess.Move.null())
    found = None
    for move in other.legal_moves:
        if other.gives_check(move):
            other.push(move)
            mate = other.is_checkmate()
            other.pop()
            if mate:
                return {"uci": move.uci(), "mate": True, "value": 100}
        if other.is_capture(move):
            value = tactics.see(other, move)
            if value >= 2 and (found is None or value > found["value"]):
                found = {"uci": move.uci(), "mate": False, "value": value}
    return found


def kind_of(board: chess.Board, best_uci: str, mate_before: int | None = None) -> str:
    """What sort of move the best one is: "defence", "attack" or "quiet"."""
    if board.is_check():
        return "defence"
    move = chess.Move.from_uci(best_uci)
    gain = tactics.see(board, move) if board.is_capture(move) else 0
    mating = bool(mate_before and mate_before > 0)
    coming = threat(board)
    if coming and not mating and not board.gives_check(move) and (coming["mate"] or gain < coming["value"]):
        return "defence"
    if mating or board.gives_check(move) or gain > 0 or move.promotion:
        return "attack"
    return "quiet"


# ---------------------------------------------------------------- best move, no hints

def _front(db: DB, r: dict, board: chess.Board, prev: dict | None) -> dict:
    """A position to solve. The answer is deliberately not included."""
    return dict(_base(r, board), legal=[m.uci() for m in board.legal_moves], last=prev["uci"] if prev else None,
                hint=r["best_uci"][:2])


def _find_items(db: DB, count: int, day: str, rng) -> list[dict]:
    rows = _rows(db, "m.gap>=? AND m.win_before BETWEEN 12 AND 92 AND m.move_number>=8 AND m.grade<>'book' "
                     "AND (m.is_user=1 OR g.platform<>'sparring')", (CLEAR,))
    ordered = _arrange(db, "find", rows, count, day, rng, _ref)
    quota = {"attack": (count * 3 + 4) // 8, "defence": count // 4}
    quota["quiet"] = count - quota["attack"] - quota["defence"]
    spare = []

    def build(r):
        board = chess.Board(r["fen"])
        prev = _previous(db, r)
        if board.legal_moves.count() < 5 or _recapture(prev, board, r["best_uci"]):
            return None
        kind = kind_of(board, r["best_uci"], r["mate_before"])
        item = _front(db, r, board, prev)
        if quota[kind] <= 0:
            spare.append(item)
            return None
        quota[kind] -= 1
        return item

    chosen = _take(ordered[:600], count, build)
    chosen += spare[:count - len(chosen)]  # not enough of one kind: fill with the others
    rng.shuffle(chosen)
    return chosen


def _opening_items(db: DB, count: int, day: str, rng) -> list[dict]:
    spots = drills.opening_spots(db, 60)
    ordered = _arrange(db, "openings", spots, count, day, rng, _ref)
    # The costly and repeated ones first among those not seen yet.
    seen = _history(db, "openings")
    ordered.sort(key=lambda s: (_ref(s) in seen, -s["times"] * s["loss"]))
    out = []
    for s in ordered[:count]:
        board = chess.Board(s["fen"])
        prev = _previous(db, s)
        out.append({"ref": _ref(s), "game_id": s["game_id"], "ply": s["ply"], "fen": s["fen"], "side": COLOUR[board.turn],
                    "check": board.is_check(), "legal": [m.uci() for m in board.legal_moves], "number": s["move_number"],
                    "last": prev["uci"] if prev else None, "opening": s["opening"], "times": s["times"],
                    "reached": s["reached"], "hint": s["best_uci"][:2]})
    return out


# ---------------------------------------------------------------- clock sense

def _clock_items(db: DB, count: int, day: str, rng) -> list[dict]:
    critical = _rows(db, "m.gap>=? AND m.win_before BETWEEN 12 AND 90 AND m.move_number>=8 AND m.grade<>'book'", (FORCED,))
    free = _rows(db, "m.gap<2 AND m.loss<2 AND m.win_before BETWEEN 20 AND 80 AND m.move_number BETWEEN 12 AND 40 "
                     "AND m.grade<>'book'")

    def build(least, quiet):
        def make(r):
            board = chess.Board(r["fen"])
            prev = _previous(db, r)
            if board.legal_moves.count() < least or (quiet and board.is_check()) or _recapture(prev, board, r["best_uci"]):
                return None
            item = _front(db, r, board, prev)
            del item["hint"]
            return item
        return make

    half = count // 2
    hard = _take(_arrange(db, "clock", critical, half, day, rng, _ref)[:400], count - half, build(8, False))
    easy = _take(_arrange(db, "clock", free, half, day, rng, _ref)[:400], half, build(20, True))
    if not hard or not easy:
        return []
    out = hard + easy
    rng.shuffle(out)
    return out


# ---------------------------------------------------------------- positions solved move by move

def level(db: DB, exercise: str) -> int:
    saved = db.get(f"level:{exercise}")
    return int(saved) if saved else max(600, puzzles.puzzle_target(db) - 150)


def _move_level(db: DB, exercise: str, rating: int, correct: bool) -> None:
    here = level(db, exercise)
    expected = 1 / (1 + 10 ** ((rating - here) / 400))
    db.set(f"level:{exercise}", round(max(500, min(2600, here + 28 * (int(correct) - expected)))))


def _pack_item(data: dict) -> dict:
    item = drills._playable(data)
    item["ref"] = f"p:{item.pop('id')}"
    return item


def _own_line(db: DB, r: dict) -> dict:
    """A position from a game that has exactly one good move, in the same shape as a puzzle."""
    board = chess.Board(r["fen"])
    prev = _previous(db, r)
    after = board.copy(stack=False)
    after.push_uci(r["best_uci"])
    step = {"fen": r["fen"], "legal": [m.uci() for m in board.legal_moves], "check": board.is_check(),
            "move": r["best_uci"], "mates": drills._mates(board), "after": after.fen(), "reply": None}
    coming = threat(board)
    return {"ref": _ref(r), "rating": None, "side": COLOUR[board.turn], "last": prev["uci"] if prev else None,
            "steps": [step], "game_id": r["game_id"], "ply": r["ply"], "game": profile.game_label(r),
            "yours": bool(r["is_user"]), "played": r["san"], "best_san": r["best_san"],
            "threat": coming["uci"] if coming else None}


def _threat_items(db: DB, count: int, day: str, rng) -> list[dict]:
    rows = _rows(db, "m.gap>=? AND m.win_before BETWEEN 12 AND 65 AND m.move_number>=8 AND m.grade<>'book' "
                     "AND (m.is_user=1 OR g.platform<>'sparring')", (FORCED,))

    def build(r):
        board = chess.Board(r["fen"])
        if board.is_check() or board.legal_moves.count() < 5 or _recapture(_previous(db, r), board, r["best_uci"]):
            return None
        if threat(board) is None or kind_of(board, r["best_uci"], r["mate_before"]) != "defence":
            return None
        return _own_line(db, r)

    mine = _take(_arrange(db, "threat", rows, count // 2, day, rng, _ref)[:300], count // 2, build)
    seen = _history(db, "threat")
    done = {ref[2:] for ref, h in seen.items() if ref.startswith("p:") and (h["correct"] or day <= h["day"])}
    again = [ref[2:] for ref, h in seen.items() if ref.startswith("p:") and not h["correct"] and day > h["day"]]
    found = [pack.as_dict(r) for r in _by_id(again[:2])]
    found += pack.sample(count - len(mine) - len(found), level(db, "threat"), lambda theme, themes: "defensiveMove" in themes,
                         exclude=done | set(again), rng=rng)
    out = mine
    for data in found:
        item = _pack_item(data)
        coming = threat(chess.Board(item["steps"][0]["fen"]))
        item["threat"] = coming["uci"] if coming else None
        out.append(item)
    rng.shuffle(out)
    return out[:count]


def _by_id(idents: list[str]) -> list:
    wanted = set(idents)
    return [r for r in pack.load() if r[1] in wanted] if wanted else []


def pattern_counts() -> dict:
    out = Counter()
    tags = {tag: ident for ident, _, tag, _ in PATTERNS if tag}
    for row in pack.load():
        if "mate" in row[6]:
            out["mixed"] += 1
            for theme in row[6]:
                if theme in tags:
                    out[tags[theme]] += 1
    return dict(out)


def _mate_items(db: DB, pattern: str, count: int, rng) -> list[dict]:
    tag = next((p[2] for p in PATTERNS if p[0] == pattern), False)
    if tag is False:
        raise ValueError("Unknown pattern.")
    found = pack.sample(count, level(db, "mates"), lambda theme, themes: "mate" in themes and (tag is None or tag in themes), rng=rng)
    return sorted((_pack_item(d) for d in found), key=lambda i: i["rating"])


@functools.lru_cache(maxsize=None)
def _sparse() -> tuple:
    """Mates in one with few enough pieces to carry in your head."""
    return tuple(r for r in pack.load() if "mateIn1" in r[6] and sum(c.isalpha() for c in r[2].split()[0]) <= 12)


def _blind_items(db: DB, count: int, day: str, rng) -> list[dict]:
    here = level(db, "blind")
    near = sorted(_sparse(), key=lambda r: abs(r[0] - here))[:max(40, count * 5)]
    ordered = _arrange(db, "blind", near, count, day, rng, lambda r: f"p:{r[1]}")
    return sorted((_pack_item(pack.as_dict(r)) for r in ordered[:count]), key=lambda i: i["rating"])


# ---------------------------------------------------------------- board vision

def _name(board: chess.Board, square: int) -> str:
    piece = board.piece_at(square)
    return f"{COLOUR[piece.color]} {PIECE_WORDS[piece.piece_type]}"


def _where(row, rng, step: int) -> dict | None:
    """Look, then say where a piece stood."""
    board = chess.Board(row[2])
    pieces = board.piece_map()
    if len(pieces) > 12 + 4 * step:
        return None
    kinds = Counter((p.color, p.piece_type) for p in pieces.values())
    single = [s for s, p in pieces.items() if p.piece_type != chess.PAWN and kinds[(p.color, p.piece_type)] == 1]
    if not single:
        return None
    square = rng.choice(single)
    return {"fen": board.fen(), "side": COLOUR[board.turn], "prompt": f"Where was the {_name(board, square)}?",
            "answer": [chess.square_name(square)], "seconds": max(5, min(14, round(3 + 0.4 * len(pieces))))}


def _checks(row, rng, step: int) -> dict | None:
    board = chess.Board(row[2])
    moves = {(m.from_square, m.to_square): m for m in board.legal_moves if board.gives_check(m)}
    if not 1 <= len(moves) <= 5 or (step < 1 and len(moves) > 3):
        return None
    return {"fen": board.fen(), "side": COLOUR[board.turn],
            "prompt": f"How many moves give check for {COLOUR[board.turn].title()}, who is to move?",
            "answer": len(moves), "show": [m.uci() for m in moves.values()]}


def _loose(row, rng, step: int) -> dict | None:
    board = chess.Board(row[2])
    color = rng.choice((chess.WHITE, chess.BLACK))
    loose = [s for s, p in board.piece_map().items()
             if p.color == color and p.piece_type not in (chess.PAWN, chess.KING) and not board.attackers(color, s)]
    if not 1 <= len(loose) <= 4:
        return None
    return {"fen": board.fen(), "side": COLOUR[board.turn],
            "prompt": f"Click every {COLOUR[color]} piece that nothing defends (pawns and king aside), then press Done.",
            "answer": sorted(chess.square_name(s) for s in loose)}


def _after(row, rng, step: int) -> dict | None:
    """The moves are only written; say where a piece has ended up."""
    wanted = min(4, 2 + step // 2)
    solution = row[3]
    if len(solution) < wanted:
        return None
    board = chess.Board(row[2])
    start, steps, moved = board.fen(), explain.line_steps(board.fen(), solution, wanted), {}
    for uci in solution[:wanted]:
        move = chess.Move.from_uci(uci)
        if board.is_castling(move) or move.promotion:
            return None
        moved.pop(move.to_square, None)  # whatever stood there is gone
        moved.pop(move.from_square, None)
        board.push(move)
        moved[move.to_square] = True
    kinds = Counter((p.color, p.piece_type) for s, p in board.piece_map().items() if s in moved)
    clear = [s for s in moved if kinds[(board.color_at(s), board.piece_type_at(s))] == 1]
    if not clear:
        return None
    square = rng.choice(clear)
    first = chess.Board(start)
    return {"fen": start, "side": COLOUR[first.turn], "moves": steps, "final": board.fen(),
            "prompt": f"Play these moves in your head. Where does the {_name(board, square)} that moved end up?",
            "answer": [chess.square_name(square)]}


VISION = (("where", _where), ("checks", _checks), ("loose", _loose), ("after", _after))


def _vision_items(count: int, rng) -> list[dict]:
    rows = pack.load()
    if not rows:
        return []
    out = []
    for i in range(count):
        kind, build = VISION[i % len(VISION)]
        step = i // len(VISION) + (1 if i >= count // 2 else 0)  # later ones ask more
        for _ in range(400):
            row = rows[rng.randrange(len(rows))]
            item = build(row, rng, step)
            if item:
                out.append(dict(item, ref=f"v:{row[1]}:{kind}", kind=kind))
                break
    return out


# ---------------------------------------------------------------- one door in

def start(db: DB, exercise: str, count: int | None = None, pattern: str | None = None, day: str | None = None,
          rng: random.Random | None = None) -> dict:
    """A set to work through."""
    if exercise not in EXERCISES:
        raise ValueError("Unknown exercise.")
    info = EXERCISES[exercise]
    rng = rng or random
    day = day or today()
    count = max(1, min(20, int(count or info["size"])))
    out = {"exercise": exercise, "label": info["label"], "text": info["text"]}
    if exercise == "mates":
        pattern = pattern or "mixed"
        items = _mate_items(db, pattern, count, rng)
        entry = next(p for p in PATTERNS if p[0] == pattern)
        out.update(pattern=pattern, label=f"Mate patterns: {entry[1].lower()}", text=entry[3],
                   best=(db.get("mate_best") or {}).get(pattern))
    elif exercise == "vision":
        items = _vision_items(count, rng)
    elif exercise == "clock":
        items = _clock_items(db, max(2, count), day, rng)
        out["seconds"] = CLOCK_SECONDS * len(items)
    else:
        maker = {"pair": _pair_items, "slip": _slip_items, "find": _find_items, "openings": _opening_items,
                 "threat": _threat_items, "blind": _blind_items}[exercise]
        items = maker(db, count, day, rng)
    out["items"] = items
    out["level"] = level(db, exercise) if exercise in LEVELLED else None
    return out


def record(db: DB, exercise: str, ref: str, correct: bool, seconds: float | None = None, kind: str | None = None,
           rating: int | None = None, day: str | None = None) -> dict:
    """Keep one answer. Rated positions move the exercise's own level."""
    if exercise not in EXERCISES and exercise != "endgames":
        raise ValueError("Unknown exercise.")
    ref = str(ref)[:40]
    if not ref:
        raise ValueError("Unknown position.")
    day = day or today()
    first = not db.one("SELECT id FROM exercise_answers WHERE exercise=? AND ref=? AND day=?", (exercise, ref, day))
    db.insert("exercise_answers", {
        "ts": now(), "day": day, "exercise": exercise, "ref": ref, "kind": str(kind)[:20] if kind else None,
        "correct": int(bool(correct)), "seconds": None if seconds is None else round(max(0.0, min(float(seconds), 3600.0)), 1),
        "rating": None if rating is None else max(0, min(int(rating), 3500))})
    if rating and first and exercise in LEVELLED:
        _move_level(db, exercise, int(rating), bool(correct))
    return {"level": level(db, exercise) if exercise in LEVELLED else None}


def _parse(ref: str) -> tuple[int, int]:
    try:
        game_id, ply = str(ref).split(":")
        return int(game_id), int(ply)
    except ValueError:
        raise ValueError("Unknown position.") from None


def judge(db: DB, engine, exercise: str, ref: str, uci: str | None, seconds: float | None = None, hinted: bool = False,
          day: str | None = None) -> dict:
    """Judge a move played in "best move", "opening fixer" or "clock sense"."""
    if exercise not in ("find", "openings", "clock"):
        raise ValueError("Unknown exercise.")
    game_id, ply = _parse(ref)
    found = _rows(db, "m.game_id=? AND m.ply=?", (game_id, ply))
    if not found:
        raise KeyError("That position is no longer there.")
    row = found[0]
    board = chess.Board(row["fen"])
    move = chess.Move.from_uci(uci) if uci else None
    if move is not None and not board.is_legal(move):
        raise ValueError("That move is not legal here.")

    margin = CLOCK_ACCEPT if exercise == "clock" else ACCEPT
    verdict, correct, also_good = None, False, False
    if uci:
        if uci == row["best_uci"]:
            correct = True
        else:
            verdict = analysis.analyse_single(engine, row["fen"], uci, CHECK_NODES)
            if verdict["loss"] <= margin and (uci != row["uci"] or row["loss"] <= margin):
                correct = also_good = True

    kind, note = None, None
    if exercise == "find":
        kind = kind_of(board, row["best_uci"], row["mate_before"])
        note = {"attack": "This one was an attacking chance.", "defence": "This one was about defending.",
                "quiet": "This one was a quiet move: nothing to capture, just the right idea."}[kind]
    elif exercise == "clock":
        kind = "critical" if (row["gap"] or 0) >= FORCED else "free"
        note = (f"A critical moment: nothing else came close to {row['best_san']}." if kind == "critical"
                else "A free moment: several moves were fine here, so a quick decision was right.")
    record(db, exercise, ref, correct and not hinted, seconds, kind, day=day)

    told = explain.explain(row, row["user_color"])
    if row["uci"] != row["best_uci"] and row["loss"] >= 2:
        best_why = told["better"]
    else:
        steps = explain.line_steps(row["fen"], json.loads(row["pv"] or "[]"))
        best_why = f"Main line: {explain.line_text(steps, 5)}." if steps else ""
    out = {
        "correct": correct, "also_good": also_good, "hinted": bool(correct and hinted), "kind": kind, "note": note,
        "best_uci": row["best_uci"], "best_san": row["best_san"], "best_why": best_why, "best_line": told["best_line"],
        "game": {"san": row["san"], "uci": row["uci"], "yours": bool(row["is_user"]), "good": row["loss"] < 5,
                 "why": told["why"], "line": told["punish_line"]},
        "your": None,
    }
    if uci and uci != row["best_uci"]:
        mine = explain.explain(verdict, verdict["color"])
        out["your"] = {"san": verdict["san"], "why": mine["why"], "line": mine["punish_line"], "in_game": uci == row["uci"]}
    return out


def finish(db: DB, exercise: str, score: int, total: int, seconds: float | None = None, pattern: str | None = None,
           day: str | None = None) -> dict:
    """Keep the result of a whole set."""
    if exercise not in EXERCISES:
        raise ValueError("Unknown exercise.")
    out = drills.finish(db, exercise, score, total, day=day)
    if exercise == "mates":
        if pattern not in {p[0] for p in PATTERNS}:
            raise ValueError("Unknown pattern.")
        times = db.get("mate_best") or {}
        before = times.get(pattern)
        clean = seconds is not None and int(total) >= 5 and int(score) == int(total)
        if clean and (before is None or float(seconds) < before):
            times[pattern] = round(float(seconds), 1)
            db.set("mate_best", times)
        out = {"time_best": times.get(pattern), "record": clean and before is not None and float(seconds) < before,
               "clean": clean}
    return out


# ---------------------------------------------------------------- endgames

def endgames(db: DB) -> list[dict]:
    played: dict[str, list] = {}
    for b in db.query("SELECT start_fen, result FROM bot_games WHERE status='finished' AND level='engine'"):
        played.setdefault(b["start_fen"], []).append(b["result"])
    out = []
    for e in ENDGAMES:
        tries = played.get(e["fen"], [])
        out.append(dict(e, tries=len(tries), solved=any(achieved(e["goal"], t) for t in tries)))
    return out


def achieved(goal: str, result: str) -> bool:
    return result == "win" or (goal == "draw" and result == "draw")


def ending(fen: str | None) -> dict | None:
    return next((e for e in ENDGAMES if e["fen"] == fen), None)


# ---------------------------------------------------------------- how it is going

def accuracy(db: DB, exercise: str) -> dict:
    """Share solved lately, and the same for the stretch before that."""
    rows = [r["correct"] for r in db.query("SELECT correct FROM exercise_answers WHERE exercise=? ORDER BY id DESC LIMIT ?",
                                           (exercise, 2 * RECENT))]
    share = lambda part: round(100 * sum(part) / len(part)) if part else None
    before = rows[RECENT:]
    return {"tries": len(rows), "recent": share(rows[:RECENT]), "before": share(before) if len(before) >= 10 else None}


def kinds(db: DB, exercise: str) -> list[dict]:
    """The same, split by what sort of position it was."""
    out: dict[str, list] = {}
    for r in db.query("SELECT kind, correct, seconds FROM exercise_answers WHERE exercise=? AND kind IS NOT NULL "
                      "ORDER BY id DESC LIMIT 120", (exercise,)):
        out.setdefault(r["kind"], []).append(r)
    return [{"kind": k, "tries": len(v), "share": round(100 * sum(r["correct"] for r in v) / len(v))} for k, v in sorted(out.items())]


def overview(db: DB) -> dict:
    analysed = bool(db.scalar("SELECT 1 FROM moves LIMIT 1"))
    listed = []
    for ident, info in EXERCISES.items():
        listed.append(dict(accuracy(db, ident), id=ident, label=info["label"], text=info["text"], size=info["size"],
                           ready=analysed or not info["own"], level=level(db, ident) if ident in LEVELLED else None,
                           best=drills.best(db, ident), kinds=kinds(db, ident) if ident == "find" else []))
    counts, times = pattern_counts(), db.get("mate_best") or {}
    return {"exercises": listed, "endgames": endgames(db),
            "patterns": [{"id": i, "label": label, "text": text, "count": counts.get(i, 0), "best": times.get(i)}
                         for i, label, _, text in PATTERNS if counts.get(i, 0) >= 10]}


# ---------------------------------------------------------------- for the daily plan

WORKOUTS = {
    "tactics": ("slip", "pair", "find"),
    "strategy": ("find", "slip", "vision"),
    "endgame": ("threat", "find", "pair"),
    "opening": ("openings", "find", "pair"),
    "time": ("clock", "pair", "vision"),
}


def workout(db: DB, area: str, day: str, minutes: int) -> dict | None:
    """One exercise for today's plan, chosen for the focus area; they take turns from day to day."""
    if not db.scalar("SELECT 1 FROM moves LIMIT 1"):
        return None
    choices = WORKOUTS.get(area, WORKOUTS["tactics"])
    turn = date.fromisoformat(day).toordinal() // 2
    for k in range(len(choices)):
        ident = choices[(turn + k) % len(choices)]
        info = EXERCISES[ident]
        count = max(3, min(info["size"], round(minutes * 60 / info["pace"])))
        if ident == "clock":
            count = max(4, count + count % 2)
        if len(start(db, ident, count, day=day, rng=random.Random(turn))["items"]) >= count:
            return {"exercise": ident, "count": count, "label": info["label"], "text": info["text"]}
    return None
