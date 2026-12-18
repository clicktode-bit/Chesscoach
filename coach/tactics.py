"""Tactical pattern detection used to explain mistakes and to label training positions."""

from __future__ import annotations

import chess

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
SLIDERS = (chess.BISHOP, chess.ROOK, chess.QUEEN)


def piece_name(piece_type: int) -> str:
    return chess.piece_name(piece_type)


def _captured_value(board: chess.Board, move: chess.Move) -> int:
    if board.is_en_passant(move):
        return 1
    victim = board.piece_type_at(move.to_square)
    return VALUE[victim] if victim else 0


def see(board: chess.Board, move: chess.Move) -> int:
    """Static exchange evaluation: material the mover nets on the target square."""
    gain = _captured_value(board, move)
    if move.promotion:
        gain += VALUE[move.promotion] - 1
    board.push(move)
    try:
        return gain - _recapture(board, move.to_square)
    finally:
        board.pop()


def _recapture(board: chess.Board, square: int) -> int:
    captures = list(board.generate_legal_captures(to_mask=chess.BB_SQUARES[square]))
    if not captures:
        return 0
    cheapest = min(captures, key=lambda m: VALUE[board.piece_type_at(m.from_square)])
    return max(0, see(board, cheapest))


def best_capture(board: chess.Board) -> tuple[int, chess.Move | None]:
    """The most material the side to move can win with one capture."""
    best, move = 0, None
    for m in list(board.generate_legal_captures()):
        g = see(board, m)
        if g > best:
            best, move = g, m
    return best, move


def _gains(board: chess.Board) -> list[chess.Move]:
    """Moves of the side to move that can win material at once."""
    queening = [m for m in board.legal_moves if m.promotion == chess.QUEEN and not board.is_capture(m)]
    return list(board.generate_legal_captures()) + queening


def _offered(board: chess.Board, move: chess.Move) -> int:
    """Material the opponent can pocket after this move, less what the move itself took.

    Two pieces that already attack each other are a swap, not a gift: if what was hanging on
    the other side right after the move is worth about as much, nothing counts as offered.
    A win that only appears because the opponent took the bait does count.
    """
    gained = _captured_value(board, move) + (VALUE[move.promotion] - 1 if move.promotion else 0)
    after = board.copy(stack=False)
    after.push(move)
    ours = after.copy(stack=False)  # what we threaten if it were our turn again
    ours.turn = not ours.turn
    ours.ep_square = None
    standing = set(_gains(ours))
    worst = 0
    for reply in list(after.generate_legal_captures()):
        wins = see(after, reply)
        net = wins - gained
        # A knight or bishop for two pawns is only a point in the count, but it is a piece sacrifice.
        if net == 1 and gained == 1 and wins == 2 and after.piece_type_at(reply.to_square) in (chess.KNIGHT, chess.BISHOP):
            net = 2
        if net <= worst:
            continue
        then = after.copy(stack=False)
        then.push(reply)
        back = max((see(then, m) for m in _gains(then) if m in standing and m.to_square != reply.to_square), default=0)
        if back < wins - 1:
            worst = net
    return worst


def sacrifice(board: chess.Board, move: chess.Move) -> int:
    """How much material this move gives up of its own free will (0 when it gives up none).

    It counts the piece that moved and any other piece the move leaves to be taken, but not
    material that was going to be lost whatever was played.
    """
    offered = _offered(board, move)
    if offered < 2:
        return 0
    unavoidable = offered
    for other in board.legal_moves:
        if other == move or other.promotion:
            continue
        unavoidable = min(unavoidable, _offered(board, other))
        if unavoidable == 0:
            break
    return offered - unavoidable if offered - unavoidable >= 2 else 0


def offered_piece(board: chess.Board, move: chess.Move) -> tuple[str, str] | None:
    """(piece, square) of what the opponent is invited to take after a sacrifice."""
    after = board.copy(stack=False)
    after.push(move)
    wins = {r: see(after, r) for r in list(after.generate_legal_captures())}
    wins = {r: v for r, v in wins.items() if v > 0}
    if not wins:
        return None
    on_the_spot = [r for r, v in wins.items() if r.to_square == move.to_square and v >= 2]
    reply = max(on_the_spot or wins, key=wins.get)
    victim = chess.PAWN if after.is_en_passant(reply) else after.piece_type_at(reply.to_square)
    return piece_name(victim), chess.square_name(reply.to_square)


def already_offered(earlier: chess.Board, board: chess.Board, move: chess.Move) -> bool:
    """True when the piece this move leaves to be taken could already be taken after the
    player's previous move (`earlier`, opponent to move), so nothing new is being given up."""
    offer = offered_piece(board, move)
    if offer is None:
        return False
    square = chess.parse_square(offer[1])
    if square == move.to_square or board.piece_at(square) is None or earlier.piece_at(square) != board.piece_at(square):
        return False
    return any(see(earlier, m) >= 2 for m in earlier.generate_legal_captures(to_mask=chess.BB_SQUARES[square]))


def trapped_grab(board: chess.Board, move: chess.Move) -> bool:
    """A doomed raider taking what it can: a piece deep in enemy territory with no safe square,
    which grabs something on its way out. That is rescuing material, not sacrificing it."""
    piece = board.piece_at(move.from_square)
    if piece is None or piece.piece_type in (chess.PAWN, chess.KING) or not board.is_capture(move):
        return False
    rank = chess.square_rank(move.from_square)
    if (rank if piece.color == chess.WHITE else 7 - rank) < 5:
        return False
    offer = offered_piece(board, move)
    if offer is None or offer[1] != chess.square_name(move.to_square):
        return False
    for other in board.legal_moves:
        if other.from_square != move.from_square:
            continue
        after = board.copy(stack=False)
        after.push(other)
        taken = max((see(after, r) for r in after.generate_legal_captures(to_mask=chess.BB_SQUARES[other.to_square])), default=0)
        if taken - _captured_value(board, other) < 2:
            return False  # it could have got away
    return True


def forces_dead_draw(board: chess.Board, move: chess.Move) -> bool:
    """Taking what this move offers leaves nobody able to win: a way to a draw, not a sacrifice."""
    offer = offered_piece(board, move)
    if offer is None:
        return False
    after = board.copy(stack=False)
    after.push(move)
    for reply in list(after.generate_legal_captures(to_mask=chess.BB_SQUARES[chess.parse_square(offer[1])])):
        then = after.copy(stack=False)
        then.push(reply)
        if then.is_insufficient_material():
            return True
    return False


def fork_targets(board: chess.Board, move: chess.Move) -> list[int]:
    """Squares of enemy pieces forked by this move (empty if it is not a real fork)."""
    mover = board.turn
    piece = board.piece_type_at(move.from_square)
    if piece is None:
        return []
    if move.promotion:
        piece = move.promotion
    after = board.copy(stack=False)
    after.push(move)
    sq = move.to_square
    targets = []
    for t in after.attacks(sq):
        p = after.piece_at(t)
        if p is None or p.color == mover:
            continue
        if p.piece_type == chess.KING:
            targets.append(t)
        elif VALUE[p.piece_type] > VALUE[piece] or (p.piece_type != chess.PAWN and not after.attackers(not mover, t)):
            targets.append(t)
    if len(targets) < 2:
        return []
    # A forking piece that can simply be taken is no fork.
    for reply in list(after.generate_legal_captures(to_mask=chess.BB_SQUARES[sq])):
        if see(after, reply) > 0:
            return []
    return targets


def pin_or_skewer(board: chess.Board, move: chess.Move) -> tuple[str, int, int] | None:
    """('pin'|'skewer', front square, back square) if the moved slider creates one."""
    mover = board.turn
    piece = move.promotion or board.piece_type_at(move.from_square)
    if piece not in SLIDERS:
        return None
    after = board.copy(stack=False)
    after.push(move)
    s = move.to_square
    for back in chess.SquareSet(after.occupied_co[not mover]):
        df = chess.square_file(back) - chess.square_file(s)
        dr = chess.square_rank(back) - chess.square_rank(s)
        straight = df == 0 or dr == 0
        diagonal = abs(df) == abs(dr)
        if not ((straight and piece in (chess.ROOK, chess.QUEEN)) or (diagonal and piece in (chess.BISHOP, chess.QUEEN))):
            continue
        between = list(chess.SquareSet(chess.between(s, back) & after.occupied))
        if len(between) != 1:
            continue
        front = after.piece_at(between[0])
        target = after.piece_at(back)
        if front.color == mover:
            continue
        if any(see(after, r) > 0 for r in list(after.generate_legal_captures(to_mask=chess.BB_SQUARES[s]))):
            continue
        fv, bv = VALUE[front.piece_type], VALUE[target.piece_type]
        if bv > fv and front.piece_type != chess.PAWN and (target.piece_type == chess.KING or bv > VALUE[piece] or not after.attackers(not mover, back)):
            return "pin", between[0], back
        if fv > bv and bv > 1 and (front.piece_type == chess.KING or fv > VALUE[piece]) and (bv > VALUE[piece] or not after.attackers(not mover, back)):
            return "skewer", between[0], back
    return None


def discovered_attack(board: chess.Board, move: chess.Move) -> tuple[int, int] | None:
    """(slider square, target square) when moving one piece uncovers an attack by another."""
    mover = board.turn
    after = board.copy(stack=False)
    after.push(move)
    for s in chess.SquareSet(after.occupied_co[mover]):
        if s == move.to_square or after.piece_type_at(s) not in SLIDERS:
            continue
        before_attacks = board.attacks(s)
        for t in after.attacks(s):
            p = after.piece_at(t)
            if p is None or p.color == mover or t in before_attacks:
                continue
            if not chess.between(s, t) & chess.BB_SQUARES[move.from_square]:
                continue
            if p.piece_type == chess.KING or VALUE[p.piece_type] > VALUE[after.piece_type_at(s)] or (p.piece_type != chess.PAWN and not after.attackers(not mover, t)):
                return s, t
    return None


def is_back_rank_mate(board: chess.Board, line: list[str]) -> bool:
    b = board.copy(stack=False)
    for u in line:
        m = chess.Move.from_uci(u)
        if not b.is_legal(m):
            return False
        b.push(m)
        if b.is_checkmate():
            king = b.king(b.turn)
            home = 0 if b.turn == chess.WHITE else 7
            return chess.square_rank(king) == home and b.piece_type_at(m.to_square) in (chess.ROOK, chess.QUEEN) and chess.square_rank(m.to_square) == home
    return False


def material(board: chess.Board, color: chess.Color) -> int:
    return sum(len(board.pieces(pt, color)) * v for pt, v in VALUE.items() if pt != chess.KING)


def line_swing(board: chess.Board, line: list[str], plies: int = 6) -> int:
    """Material change for the side to move after following a principal variation.

    Stops on a quiet position so a half-finished exchange is not counted.
    """
    color = board.turn
    b = board.copy(stack=False)
    start = material(b, color) - material(b, not color)
    result = 0
    for i, u in enumerate(line[: plies + 3]):
        m = chess.Move.from_uci(u)
        if not b.is_legal(m):
            break
        b.push(m)
        nxt = chess.Move.from_uci(line[i + 1]) if i + 1 < len(line) else None
        quiet = nxt is None or not (b.is_legal(nxt) and (b.is_capture(nxt) or nxt.promotion))
        if quiet and not b.is_check():
            result = material(b, color) - material(b, not color) - start
        if i + 1 >= plies and quiet:
            break
    return result


def threat_of(board: chess.Board, move: chess.Move) -> int | None:
    """Square of the most valuable enemy piece this move newly threatens to win."""
    mover = board.turn
    after = board.copy(stack=False)
    after.push(move)
    if any(see(after, r) > 0 for r in list(after.generate_legal_captures(to_mask=chess.BB_SQUARES[move.to_square]))):
        return None
    piece = after.piece_type_at(move.to_square)
    found = []
    for t in after.attacks(move.to_square):
        p = after.piece_at(t)
        if p is None or p.color == mover or p.piece_type == chess.KING:
            continue
        undefended = p.piece_type != chess.PAWN and not after.attackers(not mover, t)
        if VALUE[p.piece_type] > VALUE[piece] or undefended:
            found.append(t)
    return max(found, key=lambda t: VALUE[after.piece_type_at(t)]) if found else None


def best_move_motifs(board: chess.Board, best: chess.Move, pv: list[str], mate_for_mover: int | None):
    """Patterns that make the strongest move strong. Returns (tags, details)."""
    tags, details = [], {}
    if mate_for_mover and mate_for_mover > 0:
        tags.append("mate")
        details["mate_in"] = mate_for_mover
    t = fork_targets(board, best)
    if t:
        tags.append("fork")
        details["fork_piece"] = piece_name(board.piece_type_at(best.from_square))
        details["fork_targets"] = [[piece_name(board.piece_type_at(s)), chess.square_name(s)] for s in t]
    ps = pin_or_skewer(board, best)
    if ps:
        tags.append("pin")
        after = board.copy(stack=False)
        after.push(best)
        details["pin"] = [ps[0], piece_name(after.piece_type_at(ps[1])), chess.square_name(ps[1]),
                          piece_name(after.piece_type_at(ps[2])), chess.square_name(ps[2])]
    d = discovered_attack(board, best)
    if d:
        tags.append("discovered")
        after = board.copy(stack=False)
        after.push(best)
        details["discovered"] = [piece_name(after.piece_type_at(d[0])), piece_name(after.piece_type_at(d[1])), chess.square_name(d[1])]
    if board.is_capture(best):
        g = see(board, best)
        if g >= 2:
            tags.append("hanging")
            victim = chess.PAWN if board.is_en_passant(best) else board.piece_type_at(best.to_square)
            details["free"] = [piece_name(victim), chess.square_name(best.to_square)]
    swing = line_swing(board, pv)
    if swing >= 2 and not set(tags) & {"mate", "hanging"}:
        tags.append("material")
    if swing:
        details["best_swing"] = swing
    return tags, details


def mistake_motifs(board: chess.Board, played: chess.Move, best: chess.Move, best_pv: list[str],
                   refutation: list[str], mate_before: int | None, mate_after: int | None):
    """Why the played move was a mistake. Mate values are from the mover's point of view."""
    tags, details = [], {}
    mover = board.turn
    after = board.copy(stack=False)
    after.push(played)

    had_mate = mate_before is not None and mate_before > 0
    still_mate = mate_after is not None and (mate_after > 0 or (mate_after == 0 and after.is_checkmate()))
    if had_mate and not still_mate:
        tags.append("missed_mate")
        details["mate_in"] = mate_before
    if mate_after is not None and mate_after < 0 and not (mate_before is not None and mate_before < 0):
        tags.append("allowed_mate")
        details["mated_in"] = -mate_after
        if is_back_rank_mate(after, refutation):
            tags.append("back_rank")

    if refutation:
        reply = chess.Move.from_uci(refutation[0])
        if after.is_legal(reply):
            if after.is_capture(reply) and see(after, reply) >= 2:
                tags.append("hung_piece")
                sq = reply.to_square
                victim = chess.PAWN if after.is_en_passant(reply) else after.piece_type_at(sq)
                details["lost_piece"] = piece_name(victim)
                details["lost_square"] = chess.square_name(sq)
                details["moved_into"] = sq == played.to_square
            ft = fork_targets(after, reply)
            if ft:
                tags.append("allowed_fork")
                details["enemy_fork_piece"] = piece_name(after.piece_type_at(reply.from_square))
                details["enemy_fork_targets"] = [[piece_name(after.piece_type_at(s)), chess.square_name(s)] for s in ft]
            if pin_or_skewer(after, reply):
                tags.append("allowed_pin")
            if discovered_attack(after, reply):
                tags.append("allowed_discovered")

    if board.is_capture(played) and see(board, played) <= -2:
        tags.append("bad_exchange")

    swing = -line_swing(after, refutation) if refutation else 0
    gained = _captured_value(board, played)
    net_loss = swing - gained
    if net_loss >= 2 and not set(tags) & {"hung_piece", "allowed_mate"}:
        tags.append("loses_material")
    if net_loss > 0:
        details["net_loss"] = net_loss

    # A reply that comes with a threat or a profitable capture is still a tactical oversight.
    if refutation and not set(tags) & TACTICAL_TAGS:
        reply = chess.Move.from_uci(refutation[0])
        if after.is_legal(reply):
            target = threat_of(after, reply)
            if target is not None:
                tags.append("allowed_threat")
                details["threat"] = [piece_name(after.piece_type_at(target)), chess.square_name(target)]
            elif net_loss >= 1:
                tags.append("allowed_threat")

    if best != played:
        best_tags, best_details = best_move_motifs(board, best, best_pv, mate_before)
        pays = best_details.get("best_swing", 0) >= 1 or "mate" in best_tags
        if "fork" in best_tags and pays:
            tags.append("missed_fork")
        if "pin" in best_tags and pays:
            tags.append("missed_pin")
        if "discovered" in best_tags and pays:
            tags.append("missed_discovered")
        if "hanging" in best_tags:
            tags.append("missed_capture")
        if "material" in best_tags:
            tags.append("missed_material")
        for k in ("fork_piece", "fork_targets", "pin", "discovered", "free", "best_swing"):
            if k in best_details:
                details[k] = best_details[k]
    return tags, details


THEME_ORDER = [
    ("mate", ("mate", "missed_mate", "allowed_mate", "back_rank")),
    ("fork", ("fork", "missed_fork", "allowed_fork")),
    ("pin", ("pin", "missed_pin", "allowed_pin")),
    ("discovered", ("discovered", "missed_discovered", "allowed_discovered")),
    ("hanging", ("hanging", "hung_piece", "missed_capture")),
    ("material", ("material", "loses_material", "missed_material", "bad_exchange", "allowed_threat")),
]

THEME_LABELS = {
    "mate": "Checkmates", "fork": "Forks", "pin": "Pins & skewers", "discovered": "Discovered attacks",
    "hanging": "Hanging pieces", "material": "Winning & losing material", "defence": "Finding the only move",
    "endgame": "Endgames", "opening": "Opening positions", "positional": "Quiet strong moves", "mix": "Mixed",
    "tactics": "Your tactical weak spots",
}

TACTICAL_TAGS = {t for _, group in THEME_ORDER for t in group}


def theme_of(tags, phase: str = "") -> str:
    for theme, group in THEME_ORDER:
        if any(t in tags for t in group):
            return theme
    if phase == "endgame":
        return "endgame"
    return "positional"
