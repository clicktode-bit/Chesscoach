"""What a move does, in plain words.

Everything here is read from the board itself (attacks, captures, defenders, pawns), so each
statement can be checked by looking. How good the move is comes from the engine, elsewhere.
"""

from __future__ import annotations

import chess

from . import tactics
from .tactics import VALUE, piece_name

CENTRE = chess.SquareSet([chess.D4, chess.E4, chess.D5, chess.E5])
MOST = 3                 # things said about one move
OPENING_UNTIL = 15       # move number up to which minor pieces are "developed"


def _turned(board: chess.Board) -> chess.Board | None:
    """The same position with the other side to move: what they could do if it were their turn."""
    if board.is_check():
        return None
    other = board.copy(stack=False)
    other.turn = not other.turn
    other.ep_square = None
    return other


def _winnable(board: chess.Board | None) -> dict[int, tuple[int, chess.Move]]:
    """square -> (gain, capture) for everything the side to move can take with profit."""
    found: dict[int, tuple[int, chess.Move]] = {}
    if board is None:
        return found
    for move in list(board.generate_legal_captures()):
        gain = tactics.see(board, move)
        if gain > found.get(move.to_square, (0, None))[0]:
            found[move.to_square] = (gain, move)
    return found


def _a(name: str) -> str:
    return f"{'an' if name[0] in 'aeiou' else 'a'} {name}"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _relative_rank(square: int, color: bool) -> int:
    rank = chess.square_rank(square)
    return rank if color == chess.WHITE else 7 - rank


def _passed(board: chess.Board, square: int, color: bool) -> bool:
    file, rank = chess.square_file(square), _relative_rank(square, color)
    return not any(abs(chess.square_file(p) - file) <= 1 and _relative_rank(p, color) > rank
                   for p in board.pieces(chess.PAWN, not color))


def _from_centre(square: int) -> float:
    return max(abs(chess.square_file(square) - 3.5), abs(chess.square_rank(square) - 3.5))


def _name_at(board: chess.Board, square: int) -> str:
    return f"{piece_name(board.piece_type_at(square))} on {chess.square_name(square)}"


def _capture(board: chess.Board, move: chess.Move, after: chess.Board, recapture_on: int | None) -> str:
    square = chess.square_name(move.to_square)
    if recapture_on == move.to_square:
        return f"takes back on {square}"
    victim = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
    mine, theirs = board.piece_type_at(move.from_square), piece_name(victim)
    if not any(after.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square])):
        return f"takes the undefended {theirs} on {square}"
    gain = tactics.see(board, move)
    if gain >= 2:
        return f"wins material by taking the {theirs} on {square}"
    if gain == 1:
        return f"wins a pawn on {square}"
    if gain == 0:
        if mine == victim:
            return f"trades {theirs}s on {square}"
        if VALUE[mine] == VALUE[victim]:
            return f"swaps the {piece_name(mine)} for the {theirs} on {square}"
        return f"takes the {theirs} on {square} in an even exchange"
    return f"gives up the {piece_name(mine)} for the {theirs} on {square}"


def _mate_threat(after: chess.Board) -> tuple[str, chess.Move] | None:
    mine = _turned(after)
    if mine is None:
        return None
    for move in list(mine.legal_moves):
        if not mine.gives_check(move):
            continue
        mine.push(move)
        mate = mine.is_checkmate()
        mine.pop()
        if mate:
            return mine.san(move), move
    return None


def describe(board: chess.Board, move: chess.Move, phase: str = "middlegame", recapture_on: int | None = None,
             lost_anyway: int | None = None) -> tuple[list[str], list[str]]:
    """(what the move does, as verb phrases; the captures or mate it now threatens, as moves).

    `recapture_on` is the square the previous move captured on, if it did. `lost_anyway` is a square
    the engine's answer takes regardless, so the move is not praised for protecting it.
    """
    mover = board.turn
    piece = board.piece_type_at(move.from_square)
    name = piece_name(piece)
    after = board.copy(stack=False)
    after.push(move)
    if after.is_checkmate():
        return ["delivers checkmate"], []
    said: list[str] = []
    threats: list[str] = []
    to, number = move.to_square, board.fullmove_number
    capture = board.is_capture(move)
    castle = board.is_castling(move)
    before_theirs = _winnable(_turned(board))      # what the opponent was threatening
    after_theirs = _winnable(after)                # what they can take now
    exposed = to in after_theirs

    if castle:
        side = "kingside" if chess.square_file(to) > 4 else "queenside"
        said.append(f"castles {side} to get the king to safety")
    if board.is_check():
        if piece == chess.KING:
            said.append("moves the king out of check")
        elif to in board.checkers():
            said.append("removes the piece that was giving check")
        else:
            said.append("blocks the check")
    if capture:
        said.append(_capture(board, move, after, recapture_on))
    if move.promotion:
        said.append(f"promotes to {_a(piece_name(move.promotion))}")
    if after.is_check():
        checkers = after.checkers()
        said.append("gives double check" if len(checkers) > 1 else "gives check" if to in checkers or castle else "uncovers a check")
    if not capture and not castle and piece != chess.KING and move.from_square in before_theirs and not exposed:
        said.append(f"moves the {name} out of danger")

    forked = tactics.fork_targets(board, move)
    if forked:
        said.append("forks the " + _join([_name_at(after, s) for s in forked[:3]]))
        threats += [chess.Move(to, s).uci() for s in forked[:3] if after.piece_type_at(s) != chess.KING]
    pinned = tactics.pin_or_skewer(board, move)
    if pinned:
        kind, front, back = pinned
        said.append(f"pins the {_name_at(after, front)} against the {piece_name(after.piece_type_at(back))}" if kind == "pin"
                    else f"skewers the {_name_at(after, front)} with the {piece_name(after.piece_type_at(back))} behind it")
        threats.append(chess.Move(to, front).uci())

    mate = _mate_threat(after)
    if mate:
        said.append(f"threatens mate with {mate[0]}")
        threats.append(mate[1].uci())
    if not after.is_check() and not forked:
        mine_now = _winnable(_turned(after))
        mine_before = _winnable(board)
        fresh = sorted((s for s in mine_now if s not in mine_before),
                       key=lambda s: -VALUE[after.piece_type_at(s) or chess.PAWN])
        for square in fresh[:2]:
            hit = mine_now[square][1]
            if hit.from_square == to and exposed:
                continue  # an attack from a piece that can simply be taken is not much of one
            if after.piece_at(square) is None:
                continue
            if board.is_check() and hit.from_square != to and square in board.attacks(hit.from_square):
                continue  # it was attacked all along; the check only stopped it being taken
            loose = "" if after.attackers(not mover, square) else "undefended "
            what = f"the {loose}{_name_at(after, square)}"
            if square in after.attacks(to) and not exposed:
                said.append(f"attacks {what}")
                threats.append(chess.Move(to, square).uci())
                continue
            if square not in board.attacks(hit.from_square):
                said.append(f"uncovers an attack on {what}")
            else:
                said.append(f"now threatens {what}")
            threats.append(hit.uci())
        if not capture and not threats:
            value = VALUE[move.promotion or piece]
            for square in after.attacks(to):
                other = after.piece_at(square)
                if (other and other.color != mover and other.piece_type not in (chess.PAWN, chess.KING)
                        and VALUE[other.piece_type] == value and square not in board.attacks(move.from_square)
                        and after.attackers(mover, to)):
                    said.append(f"offers a trade of {name}s" if other.piece_type == piece
                                else f"offers to swap the {name} for the {_name_at(after, square)}")
                    threats.append(chess.Move(to, square).uci())
                    break

    saved = sorted((s for s in before_theirs if s != move.from_square and s not in after_theirs and s != lost_anyway
                    and (p := after.piece_at(s)) and p.color == mover),
                   key=lambda s: -VALUE[after.piece_type_at(s)])
    if saved:
        square = saved[0]
        said.append(f"defends the {_name_at(after, square)}" if square in after.attacks(to)
                    else f"deals with the threat to the {_name_at(after, square)}")
    elif not castle:
        backed = [s for s in after.attacks(to) if (p := after.piece_at(s)) and p.color == mover and p.piece_type != chess.KING
                  and board.attackers(not mover, s) and s not in board.attacks(move.from_square)]
        if backed and not exposed:
            said.append(f"adds a defender to the {_name_at(after, max(backed, key=lambda s: VALUE[after.piece_type_at(s)]))}")

    home = 0 if mover == chess.WHITE else 7
    opening = number <= OPENING_UNTIL and phase != "endgame"
    if opening and piece in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(move.from_square) == home:
        if piece == chess.BISHOP and chess.square_file(to) in (1, 6) and _relative_rank(to, mover) == 1:
            said.append("fianchettoes the bishop onto the long diagonal")
        else:
            central = 2 <= chess.square_file(to) <= 5 and 2 <= chess.square_rank(to) <= 5
            said.append(f"develops the {name}" + (" toward the centre" if central else ""))
    if piece == chess.QUEEN and number <= 8 and chess.square_rank(move.from_square) == home and _relative_rank(to, mover) > 1:
        said.append("brings the queen out early")
    if piece == chess.PAWN and not capture and phase != "endgame":
        if to in CENTRE:
            said.append("puts a pawn in the centre")
        elif number <= 12 and chess.square_file(to) in (2, 5) and _relative_rank(to, mover) == 3:
            said.append("challenges the centre from the side")
        elif number <= 12:
            opened = [s for s in after.pieces(chess.BISHOP, mover) | after.pieces(chess.QUEEN, mover)
                      if chess.square_rank(s) == home and len(after.attacks(s)) - len(board.attacks(s)) >= 2]
            if opened:
                names = sorted({piece_name(after.piece_type_at(s)) for s in opened})     # bishop before queen
                said.append(f"opens lines for the {' and the '.join(names)}" if len(names) > 1 else f"opens a line for the {names[0]}")
    if piece == chess.ROOK and not capture and (chess.square_file(to) != chess.square_file(move.from_square)):
        file = chess.square_file(to)
        on_file = lambda c: any(chess.square_file(p) == file for p in after.pieces(chess.PAWN, c))
        if not on_file(mover):
            said.append(f"puts the rook on the {'half-open' if on_file(not mover) else 'open'} {chess.FILE_NAMES[file]}-file")
    if piece == chess.PAWN and not move.promotion and _passed(after, to, mover):
        rank = _relative_rank(to, mover) + 1
        if not capture and _passed(board, move.from_square, mover):
            said.append("pushes the passed pawn" + (f" to the {rank}th rank" if rank >= 6 else ""))
        elif phase == "endgame" or rank >= 5:
            said.append("creates a passed pawn")
    king = after.king(mover)
    if (piece == chess.PAWN and not capture and phase != "endgame" and number > 10 and king is not None
            and chess.square_rank(king) == home and chess.square_file(king) in (0, 1, 2, 6, 7)
            and chess.square_file(to) in (0, 1, 6, 7)          # moving the f-pawn loosens the king instead
            and abs(chess.square_file(king) - chess.square_file(to)) <= 1 and _relative_rank(move.from_square, mover) == 1
            and (board.pieces(chess.ROOK, not mover) or board.pieces(chess.QUEEN, not mover))):
        said.append("gives the king an escape square")
    if piece == chess.KING and phase == "endgame" and not capture and _from_centre(to) < _from_centre(move.from_square):
        said.append("brings the king toward the centre")
    enemy = after.king(not mover)
    if piece not in (chess.PAWN, chess.KING) and not capture and phase == "middlegame" and enemy is not None and not exposed:
        zone = chess.SquareSet(chess.BB_KING_ATTACKS[enemy])
        if len(zone & after.attacks(to)) >= 2 > len(zone & board.attacks(move.from_square)):
            said.append("aims at the squares around the enemy king")
    if not said or (len(said) == 1 and opening):
        pressed = [s for s in CENTRE if (p := after.piece_at(s)) and p.color != mover and p.piece_type == chess.PAWN
                   and s in after.attacks(to) and s not in board.attacks(move.from_square)
                   and chess.Move(to, s).uci() not in threats]       # not if it is already said
        if pressed and not exposed:
            said.append(f"puts pressure on the {_name_at(after, pressed[0])}")
    if piece == chess.PAWN and not capture and (not said or number > 6):
        for square in after.attacks(to):
            if after.piece_at(square) is None:
                kept = [s for s in after.attackers(not mover, square) if after.piece_type_at(s) in (chess.KNIGHT, chess.BISHOP, chess.QUEEN)]
                if kept and _relative_rank(square, mover) >= 3 and 1 <= chess.square_file(square) <= 6 and not said:
                    said.append(f"keeps the enemy {piece_name(after.piece_type_at(kept[0]))} out of {chess.square_name(square)}")
    if not said:
        backward = piece not in (chess.PAWN, chess.KING) and _relative_rank(to, mover) < _relative_rank(move.from_square, mover)
        room = lambda b, s: len(b.attacks(s) & ~chess.SquareSet(b.occupied_co[mover]))
        if backward:
            said.append(f"drops the {name} back to {chess.square_name(to)}")
        elif piece != chess.PAWN and room(after, to) - room(board, move.from_square) >= 3:
            said.append(f"gives the {name} more room on {chess.square_name(to)} ({room(after, to)} squares instead of {room(board, move.from_square)})")
        elif piece == chess.PAWN:
            said.append(f"advances the pawn to {chess.square_name(to)}")
        else:
            said.append(f"repositions the {name} to {chess.square_name(to)} without a direct threat")
    return said[:MOST], list(dict.fromkeys(threats))


def plain(phrases: list[str]) -> bool:
    """True when there is nothing to say beyond where the piece went."""
    return len(phrases) == 1 and ("without a direct threat" in phrases[0] or phrases[0].startswith("advances the pawn"))


def sentence(phrases: list[str]) -> str:
    text = _join(phrases)
    return text[0].upper() + text[1:] + "."


def clauses(phrases: list[str]) -> str:
    return _join(phrases)


def material(board: chess.Board, color: bool) -> int:
    """Material balance from one side's point of view."""
    return sum(VALUE[t] * (len(board.pieces(t, color)) - len(board.pieces(t, not color))) for t in VALUE if t != chess.KING)


def outcome_of_line(board: chess.Board, ucis: list[str]) -> int | None:
    """Material the mover is ahead by (compared with now) once the line has gone quiet, or None."""
    after = board.copy(stack=False)
    quiet = None
    for u in ucis[:8]:
        move = chess.Move.from_uci(u)
        if not after.is_legal(move):
            break
        after.push(move)
        if tactics.best_capture(after)[0] <= 0 and not after.is_check():
            quiet = material(after, board.turn)
    return None if quiet is None else quiet - material(board, board.turn)
