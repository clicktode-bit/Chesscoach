"""Choosing bot moves that go wrong about as often, and about as badly, as people of a rating do.

Stockfish's own strength limiter searches very shallowly at low ratings and then plays
close to engine moves mixed with strange ones, so its labels do not match how people play.

Up to a club level the bots instead use the Maia networks (maia.py), which predict the move a
person of that rating plays. Above that, and if Maia cannot run, every legal move is scored with
Stockfish, the bot draws *how big a mistake* this move should be from the spread seen in real
games at its rating, and picks the most natural looking move of that size.
"""

from __future__ import annotations

import math
import random

import chess

from . import maia, openings
from .analysis import phase_of
from .db import DB
from .engine import pov, win_percent

SEARCH_NODES = 250_000
EDGES = (2, 5, 10, 20, 35)  # win-chance points lost: where one band ends and the next begins

# Share of moves (%) in each band. 1000-1450 follows analysed Chess.com blitz games; the
# lower and higher ends are extrapolated from that trend.
TABLE = {
    400: (47, 12, 11, 12, 9, 9),
    700: (56, 12, 11, 10, 6, 5),
    1100: (66, 12.3, 9.4, 6.8, 3.4, 2.1),
    1300: (68.5, 12.9, 8.1, 5.0, 2.9, 2.6),
    1500: (73, 13.2, 6.5, 3.8, 2.0, 1.5),
    2000: (82, 11, 4.0, 2.0, 0.7, 0.3),
    2400: (90, 7.2, 1.9, 0.7, 0.15, 0.05),
    2800: (97, 2.6, 0.4, 0, 0, 0),
}
# A drawn band is not always on offer (a quiet position has no way to lose 30 points), so
# the error bands are asked for a little more often than they should come out. People also
# go wrong more in busy middlegames than the all-game spread suggests.
ASK_MORE = (1.0, 1.1, 1.25, 1.2, 1.35, 1.25)
PHASE_ERRORS = {"opening": 0.95, "middlegame": 2.0, "endgame": 0.95}
# The first six moves are far safer than the rest of the opening: factors per band.
FIRST_MOVES = 6
FIRST_ERRORS = (1.0, 0.9, 0.6, 0.3, 0.35, 0.3)
OPENING_MOVES = 10  # while this early, development and the centre look more natural
LICHESS_OFFSET = 200  # Lichess blitz numbers run roughly this far above Chess.com's
MIN_OBSERVED = 800
BOOK_STAY = 0.76  # how often real opponents keep to a known opening while one is on offer
MAIA_OFFSET = 325  # Chess.com rating + this = the network that plays most like that player
MAIA_TEMP = 0.75  # sharpens the network's spread; at 1.0 it errs more often than real opponents
MAIA_TOP = 1750  # Chess.com rating beyond which the networks are too weak


def band(loss: float) -> int:
    return sum(loss >= edge for edge in EDGES)


def table_profile(rating: float) -> list[float]:
    points = sorted(TABLE)
    rating = max(points[0], min(points[-1], rating))
    low = max(p for p in points if p <= rating)
    high = min(p for p in points if p >= rating)
    t = 0.0 if high == low else (rating - low) / (high - low)
    return [a + (b - a) * t for a, b in zip(TABLE[low], TABLE[high])]


def observed_profile(db: DB, rating: int, platform: str) -> tuple[list[int], int]:
    """How the user's own opponents near this rating actually played, as counts per band."""
    cases = " ".join(f"WHEN m.loss<{edge} THEN {i}" for i, edge in enumerate(EDGES))
    rows = db.query(
        f"SELECT CASE {cases} ELSE {len(EDGES)} END AS b, COUNT(*) AS n FROM moves m JOIN games g ON g.id=m.game_id "
        "WHERE m.is_user=0 AND m.grade<>'book' AND g.status='done' AND g.platform=? AND g.time_class IN ('blitz','rapid') "
        "AND g.opp_rating BETWEEN ? AND ? GROUP BY b", (platform, rating - 150, rating + 150))
    counts = [0] * (len(EDGES) + 1)
    for r in rows:
        counts[r["b"]] = r["n"]
    return counts, sum(counts)


def profile(db: DB | None, rating: int, platform: str = "chesscom") -> list[float]:
    """The spread the bot aims for: the general table, leaning on real opponents when there are enough."""
    base = table_profile(rating - (LICHESS_OFFSET if platform == "lichess" else 0))
    if db is None:
        return base
    counts, n = observed_profile(db, rating, platform)
    if n < MIN_OBSERVED:
        return base
    trust = n / (n + 1500)
    return [(1 - trust) * b + trust * 100 * c / n for b, c in zip(base, counts)]


def _recapture(board: chess.Board, move: chess.Move) -> bool:
    if not board.move_stack:
        return False
    before = board.copy()
    last = before.pop()
    return before.is_capture(last) and move.to_square == last.to_square and board.is_capture(move)


def think_seconds(board: chess.Board, move: chess.Move, base: int, inc: int, left_ms: int,
                  rng: random.Random | None = None) -> float:
    """How long a person would look at this before moving: quick in the opening and on forced or
    obvious moves, longer in busy positions, and quicker as the clock runs down."""
    rng = rng or random
    usual = min(9.0, max(2.5, base / 60 * 0.8 + inc * 0.5)) if base else 3.5
    legal = board.legal_moves.count()
    if legal == 1:
        factor = 0.35
    elif _recapture(board, move):
        factor = 0.45
    elif board.fullmove_number <= FIRST_MOVES:
        factor = 0.55
    elif board.is_check():
        factor = 0.8
    else:
        factor = 0.75 if board.fullmove_number <= OPENING_MOVES else 1.25 if legal > 35 else 1.0
        if rng.random() < 0.08:  # now and then something needs a long look
            factor *= 2.2
    seconds = min(20.0, max(1.3, usual * factor * rng.lognormvariate(0.0, 0.4)))
    if base:  # never so long that the clock suffers; in time trouble people speed up a lot
        left = left_ms / 1000
        seconds = min(seconds, max(0.5 if left < 15 else 1.2, left / 15))
    return seconds


def _opening_taste(board: chess.Board, move: chess.Move) -> float:
    """How like a person's opening move this is: develop, take the centre, leave the edges alone."""
    piece = board.piece_type_at(move.from_square)
    file = chess.square_file(move.to_square)
    home = chess.square_rank(move.from_square) == (0 if board.turn else 7)
    if board.is_castling(move):
        return 2.5
    if board.is_capture(move):
        return 1.2
    if piece == chess.PAWN:
        return (0.2, 0.45, 0.9, 1.5, 1.5, 0.45, 0.5, 0.2)[file]
    if piece in (chess.KNIGHT, chess.BISHOP):
        rim = 0.25 if piece == chess.KNIGHT and file in (0, 7) else 1.0
        return (1.7 if home else 0.7) * rim
    return {chess.QUEEN: 0.45, chess.ROOK: 0.35, chess.KING: 0.12}.get(piece, 1.0)


def _scores(engine, board: chess.Board, count: int, **limit) -> dict:
    """{move: (win chance, centipawns)} for the side to move."""
    color = "white" if board.turn else "black"
    out = {}
    for line in engine.analyse(board, multipv=count, **limit):
        if line["pv"]:
            cp = pov(line["cp"], color)
            out[chess.Move.from_uci(line["pv"][0])] = (win_percent(cp), cp)
    return out


def lichess_rating(rating: float, platform: str) -> float:
    """The Maia networks are numbered in Lichess ratings."""
    return rating if platform == "lichess" else rating + MAIA_OFFSET


def maia_settings(rating: int, platform: str):
    """(network rating, temperature, floor, share of the top move) or None above the networks' reach.

    Fitted so that sampled moves lose as much, and blunder as often, as the user's real opponents
    did in the same positions (Chess.com blitz, roughly 1050 to 1450). Other levels are scaled
    from that.
    """
    chesscom = rating - (LICHESS_OFFSET if platform == "lichess" else 0)
    if chesscom > MAIA_TOP:
        return None
    net = lichess_rating(rating, platform)
    if net < maia.NETS[0]:  # weaker than the weakest network: let it wander more
        return maia.NETS[0], min(2.0, MAIA_TEMP + (maia.NETS[0] - net) / 350), 0.004, 0.0
    temperature = MAIA_TEMP + (0.15 if platform == "lichess" else 0.0)
    if net > maia.NETS[-1]:
        temperature = max(0.5, temperature - (net - maia.NETS[-1]) / 800)
    return net, temperature, 0.02, 0.08


def sample_policy(policy: dict, temperature: float, floor: float, relative: float,
                  rng: random.Random) -> chess.Move:
    top = max(policy.values())
    moves = [m for m, p in policy.items() if p >= floor and p >= relative * top] or [max(policy, key=policy.get)]
    return rng.choices(moves, weights=[policy[m] ** (1 / temperature) for m in moves])[0]


def _quick_mate(board: chess.Board, rating: int, rng) -> chess.Move | None:
    for move in board.legal_moves:  # mate in one is rarely missed, and less often the stronger the player
        board.push(move)
        mate = board.is_checkmate()
        board.pop()
        if mate and rng.random() < min(1.0, 0.7 + rating / 4500):
            return move
    return None


def choose_move(engine, board: chess.Board, rating: int, shares: list[float] | None = None,
                rng: random.Random | None = None, net=None, platform: str = "chesscom") -> chess.Move:
    """`net` is a maia.Maia; without it (or above its range) the move is chosen with Stockfish."""
    rng = rng or random
    legal = list(board.legal_moves)
    if len(legal) == 1:
        return legal[0]
    mate = _quick_mate(board, rating, rng)
    if mate:
        return mate
    settings = maia_settings(rating, platform) if net else None
    if settings:
        policy = net.policy(board, settings[0])
        if policy:
            return sample_policy(policy, *settings[1:], rng)
    shares = shares or table_profile(rating)

    # Openings come from memory, so known moves are mostly played as known.
    known = openings.continuations(board)
    if known and rng.random() < BOOK_STAY:
        return rng.choices(list(known), weights=list(known.values()))[0]

    deep = _scores(engine, board, len(legal), nodes=SEARCH_NODES)
    if not deep:
        return rng.choice(legal)
    best = max(deep, key=lambda m: deep[m])
    best_win, best_cp = deep[best]
    losses = {m: max(0.0, best_win - w) for m, (w, _) in deep.items()}

    # Taking back the piece that was just taken is something almost nobody forgets.
    others = [losses[m] for m in deep if m != best]
    if _recapture(board, best) and others and min(others) >= 15 and rng.random() < min(0.99, 0.82 + rating / 12000):
        return best

    busy = PHASE_ERRORS[phase_of(board)]
    asked = [s * f * (busy if i else 1.0) for i, (s, f) in enumerate(zip(shares, ASK_MORE))]
    if board.fullmove_number <= FIRST_MOVES:
        asked = [a * f for a, f in zip(asked, FIRST_ERRORS)]
    wanted = rng.choices(range(len(asked)), weights=asked)[0]
    candidates = []
    while not candidates:
        candidates = [m for m in deep if band(losses[m]) == wanted]
        wanted -= 1

    # What looks good at a glance is what a person is likely to play, right or wrong.
    glance = _scores(engine, board, len(legal), depth=2)
    look = {m: glance.get(m, deep[m])[0] for m in candidates}
    top = max(look.values())
    weights = []
    for m in candidates:
        weight = math.exp((look[m] - top) / 9.0) + 0.02
        if losses[m] < EDGES[0]:
            # Among sound moves prefer the better one; this also keeps won games moving forward.
            weight *= math.exp(-losses[m] / 1.2) * math.exp(-min(2000, max(0, best_cp - deep[m][1])) / 250.0)
        if board.fullmove_number <= OPENING_MOVES:
            weight *= _opening_taste(board, m)
        weights.append(weight + 1e-9)
    return rng.choices(candidates, weights=weights)[0]
