"""Why a costly move is costly when nothing drops at once.

Two positions are compared: where the engine expects the played move to lead, and where its own
choice would have led. A reason is only given for a difference that can be seen on the board.
"""

from __future__ import annotations

import chess

from . import narrate, tactics
from .tactics import VALUE, piece_name

MOST = 2
# Things an answer can do that explain why allowing it hurts.
TELLING = ("attacks", "forks", "pins", "skewers", "threatens", "takes", "wins", "gives check", "double check",
           "uncovers", "passed pawn", "rook on the", "challenges", "pressure")
FORCING = ("forks", "pins", "skewers", "takes the undefended", "wins", "gives double check", "uncovers", "threatens mate")
HARMLESS = ("out of danger", "defends", "adds a defender", "escape square", "deals with", "get the king to safety",
            "king toward the centre", "moves the king out of check", "without a direct threat",
            "takes back", "even exchange", "trades", "swaps")
COUNT = {1: "a", 2: "two", 3: "three"}


def _quiet(board: chess.Board, ucis: list[str], limit: int) -> list[tuple[chess.Board, list[chess.Move]]]:
    """Every position along a line where no capture is still in the air, with the moves leading there."""
    after = board.copy(stack=False)
    played: list[chess.Move] = []
    found = []
    for i, u in enumerate(ucis[:limit]):
        move = chess.Move.from_uci(u)
        if not after.is_legal(move):
            break
        after.push(move)
        played.append(move)
        coming = chess.Move.from_uci(ucis[i + 1]) if i + 1 < len(ucis) else None
        busy = coming is not None and after.is_legal(coming) and (after.is_capture(coming) or coming.promotion)
        if not busy and not after.is_check() and tactics.best_capture(after)[0] <= 0:
            found.append((after.copy(stack=False), list(played)))
    return found


def settled(board: chess.Board, ucis: list[str], limit: int = 8) -> tuple[chess.Board, list[chess.Move]] | None:
    """The last quiet position along a line."""
    found = _quiet(board, ucis, limit)
    return found[-1] if found else None


def _traded(start: chess.Board, end: chess.Board, color: bool) -> tuple[int, dict, dict]:
    """(net value, pieces given up, pieces gained) for one side between two positions."""
    net, gave, got = 0, {}, {}
    for kind in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN):
        change = ((len(end.pieces(kind, color)) - len(start.pieces(kind, color)))
                  - (len(end.pieces(kind, not color)) - len(start.pieces(kind, not color))))
        net += change * VALUE[kind]
        if change < 0:
            gave[kind] = -change
        elif change > 0:
            got[kind] = change
    return net, gave, got


def _words(pieces: dict) -> str:
    parts = []
    for kind, n in pieces.items():
        name = piece_name(kind)
        parts.append(f"{COUNT.get(n, n)} {name}{'' if n == 1 else 's'}")
    return narrate._join(parts)


def _files(board: chess.Board, color: bool) -> list[int]:
    return [chess.square_file(s) for s in board.pieces(chess.PAWN, color)]


def _doubled(board: chess.Board, color: bool) -> set[int]:
    files = _files(board, color)
    return {f for f in files if files.count(f) > 1}


def _isolated(board: chess.Board, color: bool) -> dict[int, int]:
    """file -> square of a pawn with no friendly pawn on either neighbouring file."""
    files = set(_files(board, color))
    return {chess.square_file(s): s for s in board.pieces(chess.PAWN, color)
            if not files & {chess.square_file(s) - 1, chess.square_file(s) + 1}}


def _passers(board: chess.Board, color: bool) -> dict[int, int]:
    """file -> how far the most advanced passed pawn on it has come."""
    found: dict[int, int] = {}
    for s in board.pieces(chess.PAWN, color):
        if narrate._passed(board, s, color):
            file = chess.square_file(s)
            found[file] = max(found.get(file, 0), narrate._relative_rank(s, color))
    return found


def _open_by_king(board: chess.Board, color: bool) -> set[int]:
    """Files beside a king tucked in a corner on which its side has no pawn left."""
    king = board.king(color)
    if king is None or narrate._relative_rank(king, color) > 1 or 3 <= chess.square_file(king) <= 5:
        return set()
    near = {f for f in range(chess.square_file(king) - 1, chess.square_file(king) + 2) if 0 <= f <= 7}
    return near - set(_files(board, color))


def _second_rank_rooks(board: chess.Board, color: bool) -> int:
    """Enemy rooks sitting on this side's second rank."""
    return sum(narrate._relative_rank(s, color) == 1 for s in board.pieces(chess.ROOK, not color))


def _at_home(board: chess.Board, color: bool) -> int:
    home = 0 if color == chess.WHITE else 7
    return sum(1 for f in (1, 2, 5, 6)
               if (p := board.piece_at(chess.square(f, home))) and p.color == color and p.piece_type in (chess.KNIGHT, chess.BISHOP))


def _safe_squares(board: chess.Board, square: int) -> int | None:
    """How many squares the piece there could go to without being lost, were it its side's turn."""
    piece = board.piece_at(square)
    if board.turn != piece.color:
        if board.is_check():
            return None
        board = board.copy(stack=False)
        board.turn = piece.color
        board.ep_square = None
    return sum(1 for m in list(board.legal_moves) if m.from_square == square and tactics.see(board, m) >= 0)


def _tempo(board: chess.Board, move: chess.Move, answers: list[str], labels: list[str], poss: str) -> str | None:
    """The answer attacks the piece that just moved, or drives the king off, and it must move again."""
    if len(answers) < 2:
        return None
    after = board.copy(stack=False)
    after.push(move)
    reply, then = chess.Move.from_uci(answers[0]), chess.Move.from_uci(answers[1])
    if not after.is_legal(reply) or after.is_capture(reply):
        return None
    hit = after.copy(stack=False)
    hit.push(reply)
    if not hit.is_legal(then):
        return None
    mover = board.turn
    if (hit.is_check() and then.from_square == hit.king(mover) and not hit.is_castling(then)
            and after.has_castling_rights(mover)):
        return f"{labels[0]} drives {poss} king out with check, and castling is gone."
    piece = board.piece_type_at(move.from_square)
    if piece in (chess.PAWN, chess.KING) or then.from_square != move.to_square or move.to_square not in hit.attacks(reply.to_square):
        return None
    if VALUE[hit.piece_type_at(reply.to_square)] >= VALUE[piece] and hit.attackers(mover, move.to_square):
        return None
    return f"{labels[0]} chases the {piece_name(piece)} at once, so it has to move again."


def find(row: dict, board: chess.Board, answers: list[str], labels: list[str], written, best_line: list[str],
         motifs: list[str], you: bool) -> tuple[list[str], list[str]]:
    """(what goes wrong, lesser things that also change). `answers` is the expected line after the
    move, `labels` its moves one by one, `written(n)` its first n moves as text and `best_line` the
    engine's line from before the move."""
    mover = board.turn
    move = chess.Move.from_uci(row["uci"])
    subj, obj, poss = ("you", "you", "your") if you else ("they", "them", "their")
    them = "Black" if mover == chess.WHITE else "White"
    best = row["best_san"]
    phase = row["phase"]
    quiet = _quiet(board, [row["uci"]] + answers, 9)
    got = quiet[-1] if quiet else None
    instead = settled(board, best_line)
    said: list[str] = []
    lesser: list[str] = []

    if got and instead:
        end, other = got[0], instead[0]
        net, gave, gained = _traded(board, end, mover)
        better, _, wins = _traded(board, other, mover)
        # A single pawn can easily come back, so a line too short to show that proves nothing.
        if net <= -1 and better > net and len(got[1]) > 1 and (net <= -2 or len(answers) >= 3):
            # Quote the line only as far as the point where the balance stops changing.
            first_there = got
            for earlier in reversed(quiet):
                if _traded(board, earlier[0], mover)[0] != net:
                    break
                first_there = earlier
            _, gave, gained = _traded(board, first_there[0], mover)
            what = f"give up {_words(gave)} for {_words(gained)}" if gained else f"come out {_words(gave)} down"
            said.append(f"In the expected line {subj} {what}: {written(len(first_there[1]) - 1)}.")
        elif better >= 1 and better > net and not any(m.startswith("missed_") for m in motifs):
            said.append(f"It lets a chance go: after {best} {subj} would have come out {_words(wins)} ahead.")

    tempo = _tempo(board, move, answers, labels, poss)
    if tempo:
        said.append(tempo)

    piece = board.piece_type_at(move.from_square)
    after = board.copy(stack=False)
    after.push(move)
    if piece in (chess.KNIGHT, chess.BISHOP, chess.QUEEN) and phase != "opening" and not after.is_check():
        free = _safe_squares(after, move.to_square)
        if free == 0 and (_safe_squares(board, move.from_square) or 0) >= 2:
            said.append(f"The {piece_name(piece)} on {chess.square_name(move.to_square)} is left without a safe square to move to.")

    # Changes to the shape of the position are compared a few moves in, and no further into one
    # line than the other one reaches.
    depth = min(5, len(best_line) + 1)
    near, rival = settled(board, [row["uci"]] + answers, depth), settled(board, best_line, depth)
    if near and rival:
        end, other = near[0], rival[0]
        files = chess.FILE_NAMES
        stayed = board.king(mover) == end.king(mover) == other.king(mover)
        opened = _open_by_king(end, mover) & set(_files(board, mover)) & set(_files(other, mover)) if stayed else set()
        if opened and phase != "endgame" and end.pieces(chess.ROOK, not mover) | end.pieces(chess.QUEEN, not mover):
            said.append(f"It leaves the {files[min(opened)]}-file open next to {poss} king.")
        if _second_rank_rooks(end, mover) > max(_second_rank_rooks(board, mover), _second_rank_rooks(other, mover)):
            said.append(f"It lets a {them} rook onto {poss} second rank.")
        if (len(board.pieces(chess.BISHOP, mover)) == 2 and len(other.pieces(chess.BISHOP, mover)) == 2
                and len(end.pieces(chess.BISHOP, mover)) < 2 and _traded(board, end, mover)[0] == 0
                and len(end.pieces(chess.BISHOP, not mover)) == len(board.pieces(chess.BISHOP, not mover))
                and phase != "endgame"):
            lesser.append(f"It gives up {poss} pair of bishops.")
        theirs = _passers(end, not mover)
        fresh = set(theirs) - set(_passers(board, not mover)) - set(_passers(other, not mover))
        if fresh and phase != "opening":
            said.append(f"It gives {them} a passed pawn on the {files[min(fresh)]}-file.")
        elif phase == "endgame":
            kept = _passers(other, not mover)
            ahead = [f for f in theirs if f in kept and theirs[f] > kept[f]]
            if ahead:
                said.append(f"It lets the passed pawn on the {files[ahead[0]]}-file get further than it had to.")
        twice = _doubled(end, mover) - _doubled(board, mover) - _doubled(other, mover)
        alone = _isolated(end, mover)
        new = set(alone) - set(_isolated(board, mover)) - set(_isolated(other, mover))
        if twice:
            weak = ", isolated" if min(twice) in new else ""
            lesser.append(f"It leaves {obj} with doubled{weak} pawns on the {files[min(twice)]}-file.")
            new -= {min(twice)}
        if new:
            square = alone[min(new)]
            lesser.append(f"It leaves {poss} pawn on {chess.square_name(square)} isolated, with no pawn beside it to support it.")

    first = chess.Move.from_uci(row["best_uci"])
    best_piece = board.piece_type_at(first.from_square)
    home = 0 if mover == chess.WHITE else 7
    if (phase == "opening" and best_piece in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(first.from_square) == home
            and not (piece in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(move.from_square) == home)
            and _at_home(board, mover) >= 2):
        said.append(f"It does nothing for development, while {best} brings another piece out.")
    later = got[1][2::2] if got else []
    if board.is_castling(first) and not board.is_castling(move) and not any(board.is_castling(m) for m in later):
        said.append(f"It leaves {poss} king in the middle when {best} would have castled it to safety.")
    if (phase == "endgame" and best_piece == chess.KING and piece != chess.KING
            and narrate._from_centre(first.to_square) < narrate._from_centre(first.from_square)):
        said.append(f"The king was needed: {best} brings it toward the centre.")

    if not said and not lesser and answers:
        reply = chess.Move.from_uci(answers[0])
        if after.is_legal(reply):
            taken = move.to_square if board.is_capture(move) else None
            does, _ = narrate.describe(after, reply, phase, taken)
            telling = [d for d in does if any(w in d for w in TELLING) and not any(w in d for w in HARMLESS)]
            if telling == ["gives check"]:       # a check on its own explains nothing
                telling = []
            if telling:
                forcing = any(d.startswith(FORCING) for d in telling)
                (said if forcing else lesser).append(f"It lets {them} answer {labels[0]}, which {narrate.clauses(telling)}.")
    return said[:MOST], lesser[:MOST]
