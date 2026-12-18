"""Level up: what players around your level, and players a step stronger, do in your positions.

The Maia networks (maia.py) say how likely a player of a given rating is to choose each move.
They are asked about every position of the analysed games where somebody slipped: how often a
player of your level finds the best move there, how often a stronger one does, and how many make
the very same mistake. That separates the mistakes that are cheap to fix from the ones that lie
between you and the next level, and turns both into positions to solve.

The percentages hold up: checked on a few thousand real moves, choices the networks gave a 40-60%
chance were made about 53% of the time, 60-80% about 70%, and 80-100% about 93%.
"""

from __future__ import annotations

import json
import random
import time
from collections import Counter

import chess

from . import adapt, analysis, explain, human, maia, tactics
from .db import DB, day_add, now, today
from .profile import game_label

MISTAKE = 10          # win-chance points lost: a move worth asking about
BLIND = 0.5           # most players at your level find the better move
NEXT_UP, NEXT_GAP = 0.3, 0.08
TRAP = 0.3            # this share of your level makes the same mistake
CLEAR = 7             # the best move beats the second by this much, so there is one answer to ask for
FINDABLE = 0.15       # a position to solve must not be beyond even the stronger players
ACCEPT = 4.0          # another move counts if it gives up at most this
CHECK_NODES = 400_000
STEP = 300            # how far above your level "stronger" is, as far as the networks reach
RECENT = 100          # games summed up on the page
SET_SIZE = 10
RETRY_DAYS = 4        # a position missed and then solved comes back once more after this

CATEGORIES = (
    ("blind", "Blind spots", "Most players around {you} find the better move here. These are the cheapest rating points you have."),
    ("next", "Next step", "Players around {up} find these noticeably more often. This is what lies between you and them."),
    ("trap", "Common traps", "Many players around {you} go wrong the very same way. Learn these and you pull ahead of them."),
    ("tough", "Tough ones", "Hard to see even for stronger players. Slipping here is normal."),
)
LABELS = {c: label for c, label, _ in CATEGORIES}
WEIGHT = {"blind": 3.0, "next": 3.0, "trap": 2.0, "tough": 0.5}  # how much each is worth practising
ADVICE = {
    "hanging": "Before you let go of a piece, ask what would be left undefended.",
    "fork": "Look for one move that hits two things, for both sides: knight moves and queen checks first.",
    "mate": "Look at every check, for both sides, before you move.",
    "pin": "Notice pieces lined up with a king or queen: they are not free to move.",
    "discovered": "Watch pieces standing in front of a rook, bishop or queen.",
    "material": "Count attackers and defenders on a square before you trade on it.",
    "defence": "When you are worse, find the opponent's threat before anything else.",
    "endgame": "In endings, bring the king forward and push passed pawns.",
    "opening": "Develop each piece once and castle before you attack.",
    "positional": "In quiet positions, find your worst-placed piece and improve it.",
}

_WHERE = ("FROM moves m JOIN games g ON g.id=m.game_id WHERE g.status='done' AND m.loss>=? AND m.grade<>'book' "
          "AND (m.is_user=1 OR g.platform<>'sparring')")  # a bot's slips say nothing about people
_MISSING = " AND NOT EXISTS(SELECT 1 FROM peer_notes n WHERE n.game_id=m.game_id AND n.ply=m.ply AND n.level=?)"


class Unavailable(Exception):
    """The networks could not be run."""


# ---------------------------------------------------------------- levels and words

def levels(db: DB) -> dict:
    """The network that stands for your level and the one a step up, with the ratings to call them by."""
    rating, _, platform = adapt.performance(db)
    wanted = human.lichess_rating(rating, platform)
    you = db.get("peer_level")
    if you not in maia.NETS or abs(wanted - you) > 70:  # some slack, so a few rating points change nothing
        you = max(maia.NETS[0], min(maia.NETS[-1] - 200, maia.nearest_net(wanted)))
        if you != db.get("peer_level"):
            db.set("peer_level", you)
    up = min(maia.NETS[-1], you + STEP)
    offset = 0 if platform == "lichess" else human.MAIA_OFFSET

    def shown(net: int) -> int:
        return int(round((net - offset) / 25) * 25)

    reach = "above" if wanted > up - 100 else "below" if wanted < you - 100 else None
    return {"you": you, "up": up, "you_rating": shown(you), "up_rating": shown(up), "rating": rating,
            "site": "Lichess" if platform == "lichess" else "Chess.com", "reach": reach}


def share(p: float) -> str:
    if p < 0.05:
        return "almost none"
    if p >= 0.95:
        return "nearly all"
    return f"about {max(1, round(p * 10))} in 10"


def crowd(p: float) -> str:
    words = share(p)
    return {"almost none": "Almost no players", "nearly all": "Nearly all players"}.get(words, f"{words.capitalize()} players")


def classify(find: float, find_up: float, trap: float) -> str:
    if find >= BLIND:
        return "blind"
    if find_up >= NEXT_UP and find_up - find >= NEXT_GAP:
        return "next"
    if trap >= TRAP:
        return "trap"
    return "tough"


def theme_of(row: dict) -> str:
    theme = tactics.theme_of(json.loads(row["motifs"] or "[]"), row["phase"])
    if theme == "positional":
        if row["phase"] == "opening":
            return "opening"
        if row["win_before"] < 45:
            return "defence"
    return theme


# ---------------------------------------------------------------- asking the networks

def _replay(db: DB, game_id: int):
    """(board before the move, stored row) for a whole game. The board keeps its history,
    which the networks look at."""
    board = None
    for row in db.query("SELECT ply, fen, uci, best_uci, loss, grade, is_user FROM moves WHERE game_id=? ORDER BY ply", (game_id,)):
        if board is None or board.fen() != row["fen"]:
            board = chess.Board(row["fen"])
        yield board, row
        board.push_uci(row["uci"])


def _measure(net, board: chess.Board, row: dict, lv: dict) -> dict:
    best, played = chess.Move.from_uci(row["best_uci"]), chess.Move.from_uci(row["uci"])
    if board.legal_moves.count() < 2:
        return {"find": 1.0, "find_up": 1.0, "trap": 0.0, "popular": row["best_uci"], "popular_p": 1.0}
    mine, stronger = net.policy(board, lv["you"]), net.policy(board, lv["up"])
    if mine is None or stronger is None:
        raise Unavailable()
    top = max(mine, key=mine.get)
    return {"find": mine.get(best, 0.0), "find_up": stronger.get(best, 0.0), "trap": mine.get(played, 0.0),
            "popular": top.uci(), "popular_p": mine[top]}


def _keep(db: DB, game_id: int, ply: int, lv: dict, note: dict) -> None:
    fields = dict(game_id=game_id, ply=ply, level=lv["you"], up=lv["up"], **note)
    marks = ", ".join("?" * len(fields))
    db.execute(f"INSERT OR REPLACE INTO peer_notes({', '.join(fields)}) VALUES({marks})", tuple(fields.values()))


def pending(db: DB, lv: dict | None = None) -> int:
    lv = lv or levels(db)
    return db.scalar(f"SELECT COUNT(*) {_WHERE}{_MISSING}", (MISTAKE, lv["you"]))


def work(db: DB, net, seconds: float | None = None, should_stop=None) -> int:
    """Ask about positions not asked about yet, newest games first. Returns how many were done."""
    lv = levels(db)
    games = db.query(f"SELECT DISTINCT m.game_id AS id, g.end_time {_WHERE}{_MISSING} ORDER BY g.end_time DESC, g.id DESC",
                     (MISTAKE, lv["you"]))
    end = time.monotonic() + seconds if seconds else None
    done = 0
    for game in games:
        wanted = {r["ply"] for r in db.query(f"SELECT m.ply {_WHERE}{_MISSING} AND m.game_id=?", (MISTAKE, lv["you"], game["id"]))}
        try:
            for board, row in _replay(db, game["id"]):
                if row["ply"] not in wanted:
                    continue
                if (should_stop and should_stop()) or (end and time.monotonic() > end):
                    return done
                _keep(db, game["id"], row["ply"], lv, _measure(net, board, row, lv))
                done += 1
        except Unavailable:
            return done
        except ValueError:
            continue  # a stored game that cannot be replayed
        except Exception:
            if db.one("SELECT id FROM games WHERE id=?", (game["id"],)):
                raise
    return done


def _note(db: DB, lv: dict, game_id: int, ply: int) -> dict | None:
    return db.one("SELECT * FROM peer_notes WHERE game_id=? AND ply=? AND level=?", (game_id, ply, lv["you"]))


def _at(db: DB, net, lv: dict, game_id: int, ply: int):
    """(board with history, note) for one move, asking the networks now if need be."""
    for board, row in _replay(db, game_id):
        if row["ply"] == ply:
            note = _note(db, lv, game_id, ply)
            if note is None and net is not None and net.available():
                try:
                    _keep(db, game_id, ply, lv, _measure(net, board, row, lv))
                except Unavailable:
                    pass
                note = _note(db, lv, game_id, ply)
            return board, note
    return None, None


def who_finds(lv: dict, find: float, find_up: float, what: str) -> str:
    """How often your level finds `what`, and the stronger one when it does at least as well. (Now and
    then the stronger network likes a move less; that says little, so it is left out.)"""
    text = f"{crowd(find)} around {lv['you_rating']} find {what}"
    if find_up >= find - 0.05:
        text += f"; around {lv['up_rating']}, {share(find_up)}"
    return text + "."


def sentence(lv: dict, row: dict, note: dict) -> str:
    """One line on how people of your level, and stronger ones, handle this position."""
    text = who_finds(lv, note["find"], note["find_up"], row["best_san"])
    if note["trap"] >= 0.2 and row["uci"] != row["best_uci"]:
        text += f" {crowd(note['trap'])} around {lv['you_rating']} play {row['san']}."
    return text


def describe(db: DB, net, game_id: int, ply: int) -> dict | None:
    lv = levels(db)
    row = db.one("SELECT * FROM moves WHERE game_id=? AND ply=?", (game_id, ply))
    if not row:
        return None
    _, note = _at(db, net, lv, game_id, ply)
    if note is None:
        return None
    category = classify(note["find"], note["find_up"], note["trap"])
    return {"category": category, "label": LABELS[category], "text": sentence(lv, row, note)}


def game_lines(db: DB, game_id: int) -> dict:
    """{ply: sentence} for the slips of one game that have been asked about already."""
    lv = levels(db)
    rows = db.query("SELECT m.ply, m.uci, m.san, m.best_uci, m.best_san, n.find, n.find_up, n.trap FROM peer_notes n "
                    "JOIN moves m ON m.game_id=n.game_id AND m.ply=n.ply WHERE n.game_id=? AND n.level=? AND m.loss>=? "
                    "AND m.grade<>'book'", (game_id, lv["you"], MISTAKE))
    return {r["ply"]: sentence(lv, r, r) for r in rows}


# ---------------------------------------------------------------- the summary

def _mine(db: DB, lv: dict) -> tuple[list[dict], int]:
    """Your slips in recent games that have been asked about, newest first, and how many games."""
    games = db.query("SELECT id FROM games WHERE status='done' AND platform<>'sparring' ORDER BY end_time DESC LIMIT ?", (RECENT,))
    if not games:
        return [], 0
    marks = ",".join("?" * len(games))
    rows = db.query(
        "SELECT m.game_id, m.ply, m.color, m.move_number, m.san, m.best_san, m.loss, m.motifs, m.phase, m.win_before, "
        "m.time_spent, m.time_pressure, m.clock, n.find, n.find_up, n.trap, g.opp_name, g.end_time, g.result "
        "FROM peer_notes n JOIN moves m ON m.game_id=n.game_id AND m.ply=n.ply JOIN games g ON g.id=n.game_id "
        f"WHERE n.level=? AND m.is_user=1 AND m.loss>=? AND m.grade<>'book' AND n.game_id IN ({marks}) "
        "ORDER BY g.end_time DESC, m.ply", (lv["you"], MISTAKE, *[g["id"] for g in games]))
    for r in rows:
        r["category"] = classify(r["find"], r["find_up"], r["trap"])
        r["theme"] = theme_of(r)
    return rows, len(games)


def coaching(lv: dict, rows: list[dict], games: int) -> list[str]:
    """What the numbers say, in plain words."""
    total = len(rows)
    if not total:
        return []
    by = Counter(r["category"] for r in rows)
    out = []
    if by["blind"]:
        out.append(f"In your last {games} games, {by['blind']} of your {total} costly moves had a better one that most players "
                   f"around {lv['you_rating']} find. Cutting those out is the quickest way up.")
    if by["next"]:
        out.append(f"{by['next']} more are where players around {lv['up_rating']} pull ahead: they see the right move "
                   "noticeably more often.")
    fixable = [r for r in rows if r["category"] in ("blind", "next")]
    themes = Counter(r["theme"] for r in fixable if r["theme"] != "positional")
    if themes:
        theme, count = themes.most_common(1)[0]
        if count >= 3:
            out.append(f"{round(100 * count / len(fixable))}% of those two groups are about "
                       f"{tactics.THEME_LABELS[theme].lower()}. {ADVICE[theme]}")
    blind = [r for r in rows if r["category"] == "blind"]
    fast = [r for r in blind if r["time_spent"] is not None and r["time_spent"] <= 5 and not r["time_pressure"]]
    if len(blind) >= 5 and len(fast) / len(blind) >= 0.25:
        out.append(f"{len(fast)} of the blind spots were played in 5 seconds or less with time on the clock. "
                   "Those you would very likely have seen with a second look.")
    if by["tough"] >= total * 0.3:
        out.append(f"{by['tough']} were hard even for stronger players. Do not lose sleep over those.")
    return out


def scoreboard(db: DB, limit: int = 50) -> dict | None:
    """Your latest first tries against what the networks expect of each level in the same positions."""
    rows = db.query("SELECT correct, hinted, find, find_up FROM peer_reviews WHERE first=1 ORDER BY id DESC LIMIT ?", (limit,))
    if not rows:
        return None
    return {"tries": len(rows), "solved": sum(1 for r in rows if r["correct"] and not r["hinted"]),
            "you": round(sum(r["find"] for r in rows)), "up": round(sum(r["find_up"] for r in rows))}


def overview(db: DB, net, seconds: float = 2.5) -> dict:
    lv = levels(db)
    available = net.available()
    if available:
        work(db, net, seconds=seconds)
        available = net.available()
    rows, games = _mine(db, lv)
    groups = []
    for key, label, text in CATEGORIES:
        found = [r for r in rows if r["category"] == key]
        themes = Counter(r["theme"] for r in found)
        examples = [{"game_id": r["game_id"], "ply": r["ply"], "color": r["color"], "move_number": r["move_number"], "san": r["san"],
                     "game": game_label(r), "find": round(100 * r["find"]), "find_up": round(100 * r["find_up"]),
                     "best": r["best_san"]} for r in found[:6]]
        groups.append({"id": key, "label": label, "text": text.format(you=lv["you_rating"], up=lv["up_rating"]),
                       "count": len(found), "examples": examples,
                       "themes": [{"label": tactics.THEME_LABELS[t], "count": n} for t, n in themes.most_common(3)]})
    ready = _ready(db, lv, today())
    return {"level": lv, "available": available, "games": games, "mistakes": len(rows), "pending": pending(db, lv),
            "groups": groups, "coaching": coaching(lv, rows, games), "score": scoreboard(db),
            "ready": {"new": sum(1 for c in ready if c["state"] == "new"), "due": sum(1 for c in ready if c["state"] == "due")}}


def brief(db: DB) -> dict:
    """The headline for the home page. Only what has been worked out already."""
    lv = levels(db)
    rows, games = _mine(db, lv)
    by = Counter(r["category"] for r in rows)
    return {"level": lv, "games": games, "mistakes": len(rows), "blind": by["blind"], "next": by["next"]}


# ---------------------------------------------------------------- positions to solve

def _state(tries: list[dict], day: str) -> str:
    """new, due, wait or done, from the first tries of each day."""
    firsts = [t for t in tries if t["first"]]
    if not firsts:
        return "new"
    solved = [bool(t["correct"] and not t["hinted"]) for t in firsts]
    last = firsts[-1]["day"]
    if not solved[-1]:
        return "due" if day > last else "wait"
    if False in solved and solved[::-1].index(False) < 2:  # solved once since a miss: once more, later
        return "due" if day >= day_add(last, RETRY_DAYS) else "wait"
    return "done"


def _ready(db: DB, lv: dict, day: str) -> list[dict]:
    """Every position fit to be solved, each with its state."""
    rows = db.query(
        "SELECT n.game_id, n.ply, n.find, n.find_up, n.trap, m.fen, m.uci, m.best_uci, m.is_user, m.phase, m.motifs, "
        "m.win_before, m.move_number, g.opp_name, g.end_time, g.result, "
        "(SELECT COUNT(*) FROM cards c WHERE c.game_id=n.game_id AND c.ply=n.ply) AS carded "
        "FROM peer_notes n JOIN moves m ON m.game_id=n.game_id AND m.ply=n.ply JOIN games g ON g.id=n.game_id "
        "WHERE n.level=? AND g.status='done' AND m.loss>=? AND m.grade<>'book' AND m.gap>=? AND m.win_before BETWEEN 8 AND 95 "
        "AND (n.find>=? OR n.find_up>=?) AND (m.is_user=1 OR g.platform<>'sparring') ORDER BY g.end_time DESC, n.game_id, n.ply",
        (lv["you"], MISTAKE, CLEAR, FINDABLE, FINDABLE))
    tries: dict[tuple, list] = {}
    for t in db.query("SELECT game_id, ply, day, correct, hinted, first FROM peer_reviews ORDER BY id"):
        tries.setdefault((t["game_id"], t["ply"]), []).append(t)
    for r in rows:
        r["category"] = classify(r["find"], r["find_up"], r["trap"])
        r["state"] = _state(tries.get((r["game_id"], r["ply"]), []), day)
    return rows


def _previous(db: DB, game_id: int, ply: int) -> dict | None:
    return db.one("SELECT fen, uci FROM moves WHERE game_id=? AND ply=?", (game_id, ply - 1))


def _obvious(db: DB, row: dict) -> bool:
    """Taking straight back is no puzzle, unless you yourself missed it."""
    prev = _previous(db, row["game_id"], row["ply"])
    if row["is_user"] or not prev:
        return False
    board, best = chess.Board(row["fen"]), chess.Move.from_uci(row["best_uci"])
    last = chess.Move.from_uci(prev["uci"])
    return board.is_capture(best) and chess.Board(prev["fen"]).is_capture(last) and last.to_square == best.to_square


def choose(db: DB, count: int, category: str | None = None, day: str | None = None,
           rng: random.Random | None = None, lv: dict | None = None) -> list[dict]:
    """Which positions to put next: the ones due again, then new ones worth the most."""
    rng = rng or random
    day = day or today()
    lv = lv or levels(db)
    ready = [c for c in _ready(db, lv, day) if category in (None, c["category"])]
    due = [c for c in ready if c["state"] == "due"]
    new = [c for c in ready if c["state"] == "new"]
    order = {id(c): i for i, c in enumerate(new)}

    def worth(c):
        recent = 1.5 * (1 - order[id(c)] / max(1, len(new)))
        return WEIGHT[c["category"]] + (0.7 if c["is_user"] else 0.0) - (1.0 if c["carded"] else 0.0) + recent + 2.0 * rng.random()

    new.sort(key=worth, reverse=True)
    chosen, seen, per_game = [], set(), Counter()

    def take(pool, limit):
        for c in pool:
            if len(chosen) >= limit:
                return
            key = " ".join(c["fen"].split()[:4])
            if key in seen or per_game[c["game_id"]] >= 2 or _obvious(db, c):
                continue
            if any(o["game_id"] == c["game_id"] and abs(o["ply"] - c["ply"]) <= 2 for o in chosen):
                continue  # neighbouring moves give each other away
            chosen.append(c)
            seen.add(key)
            per_game[c["game_id"]] += 1

    take(due, max(1, (count * 2) // 5))
    take(new, count)
    take(due, count)
    rng.shuffle(chosen)
    return chosen


def _front(db: DB, lv: dict, row: dict) -> dict:
    """A position to solve. The answer is deliberately not included."""
    board = chess.Board(row["fen"])
    prev = _previous(db, row["game_id"], row["ply"])
    return {
        "id": f"{row['game_id']}:{row['ply']}", "game_id": row["game_id"], "ply": row["ply"], "fen": row["fen"],
        "side": "white" if board.turn else "black", "legal": [m.uci() for m in board.legal_moves], "check": board.is_check(),
        "last": prev["uci"] if prev else None, "number": row["move_number"], "yours": bool(row["is_user"]),
        "game": game_label(row), "category": row["category"], "label": LABELS[row["category"]],
        "find": round(100 * row["find"]), "find_up": round(100 * row["find_up"]),
        "odds": who_finds(lv, row["find"], row["find_up"], "the best move here"),
        "hint": row["best_uci"][:2], "again": row["state"] == "due",
    }


def _parse(position: str) -> tuple[int, int]:
    try:
        game_id, ply = str(position).split(":")
        return int(game_id), int(ply)
    except ValueError:
        raise ValueError("Unknown position.") from None


def positions(db: DB, net, category: str | None = None, count: int = SET_SIZE, ids: list | None = None,
              day: str | None = None, rng: random.Random | None = None) -> dict:
    """A set to solve: chosen now, or the ones named in `ids` (today's plan)."""
    if category is not None and category not in LABELS:
        raise ValueError("Unknown group.")
    day = day or today()
    lv = levels(db)
    if ids is None:
        if net.available() and len(_ready(db, lv, day)) < count * 3:
            work(db, net, seconds=4.0)
        chosen = choose(db, count, category, day, rng, lv)
    else:
        ready = {(c["game_id"], c["ply"]): c for c in _ready(db, lv, day)}
        chosen = [ready[key] for key in (_parse(i) for i in ids[:30]) if key in ready]
    return {"level": lv, "positions": [_front(db, lv, c) for c in chosen]}


def plan_ids(db: DB, count: int, day: str) -> list[str]:
    return [f"{c['game_id']}:{c['ply']}" for c in choose(db, count, day=day)]


def _verdict(lv: dict, find: float, find_up: float, correct: bool) -> str:
    here, above = lv["you_rating"], lv["up_rating"]
    if correct:
        if find < 0.3:
            return f"Strong: {share(find)} players around {here} find this."
        if find < 0.6:
            return f"Good: {share(find)} players around {here} find this."
        return f"Right. {crowd(find)} around {here} find this one, so make it automatic."
    if find >= BLIND:
        return f"{crowd(find)} around {here} find this one, so it is worth a second look."
    if find_up - find >= NEXT_GAP:
        return f"{crowd(find)} around {here} find this, {share(find_up)} around {above}. Moves like it separate the two."
    return f"A hard one: {share(find)} players around {here} find it."


def answer(db: DB, engine, net, position: str, uci: str | None, hinted: bool = False, day: str | None = None) -> dict:
    """Judge a try. Only the first try of a day counts towards the score and the schedule."""
    day = day or today()
    game_id, ply = _parse(position)
    row = db.one("SELECT m.*, g.user_color FROM moves m JOIN games g ON g.id=m.game_id WHERE m.game_id=? AND m.ply=?", (game_id, ply))
    if not row:
        raise KeyError("That position is no longer there.")
    user_color = row.pop("user_color")
    lv = levels(db)
    board, note = _at(db, net, lv, game_id, ply)
    if note is None:
        raise ValueError("The neural networks could not be run on this position.")
    move = chess.Move.from_uci(uci) if uci else None
    if move is not None and not board.is_legal(move):
        raise ValueError("That move is not legal here.")

    verdict, correct, also_good = None, False, False
    if uci:
        if uci == row["best_uci"]:
            correct = True
        else:
            verdict = analysis.analyse_single(engine, row["fen"], uci, CHECK_NODES)
            if uci != row["uci"] and verdict["loss"] <= ACCEPT:
                correct = also_good = True
    first = not db.one("SELECT id FROM peer_reviews WHERE game_id=? AND ply=? AND day=?", (game_id, ply, day))
    db.insert("peer_reviews", {"game_id": game_id, "ply": ply, "ts": now(), "day": day, "correct": int(correct),
                               "hinted": int(bool(hinted)), "first": int(first), "uci": uci or "",
                               "find": note["find"], "find_up": note["find_up"]})

    told = explain.explain(row, user_color)
    best = chess.Move.from_uci(row["best_uci"])
    out = {
        "correct": correct, "also_good": also_good, "hinted": bool(correct and hinted), "counted": first,
        "verdict": _verdict(lv, note["find"], note["find_up"], correct),
        "best_uci": row["best_uci"], "best_san": board.san(best), "best_why": told["better"], "best_line": told["best_line"],
        "game": {"san": row["san"], "uci": row["uci"], "yours": bool(row["is_user"]), "why": told["why"], "line": told["punish_line"],
                 "share": share(note["trap"])},
        "your": None,
    }
    if uci and uci != row["best_uci"]:
        mine = None
        if net.available():
            policy = net.policy(board, lv["you"])
            mine = policy.get(move, 0.0) if policy else None
        e = explain.explain(verdict, verdict["color"])
        out["your"] = {"san": verdict["san"], "why": e["why"], "line": e["punish_line"],
                       "share": None if mine is None else share(mine), "in_game": uci == row["uci"]}
    return out
