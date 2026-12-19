"""Engine analysis of a whole game, turned into structured mistake data."""

from __future__ import annotations

import io
import json
import math
import re
import statistics

import chess
import chess.pgn

from . import openings, tactics
from .engine import MATE_CP, Engine, move_accuracy, pov, win_percent

CLOCK_RE = re.compile(r"\[%clk\s+(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)\]")
ERROR_GRADES = ("inaccuracy", "miss", "mistake", "blunder")
BRILLIANT_LOSS = 2.0  # win-chance points a sacrifice may give away against the engine's choice
MISTAKE_LOSS = 7.0  # win-chance points from which a move is a mistake, not an inaccuracy
GRADING = 6  # raise when the grading rules change, so that stored games are graded again


def node_comment(node) -> str:
    """A PGN node's comment text: python-chess 1.x calls it `comment`, 2.x keeps a list in `comments`."""
    comment = getattr(node, "comment", None)
    return comment if comment is not None else " ".join(node.comments)


def parse_clock(comment: str):
    m = CLOCK_RE.search(comment or "")
    if not m:
        return None
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def parse_time_control(tc: str):
    """(base seconds, increment) or (None, 0) for correspondence / unknown."""
    if not tc or "/" in tc or tc in ("-", "?"):
        return None, 0.0
    base, _, inc = tc.partition("+")
    try:
        return float(base), float(inc or 0)
    except ValueError:
        return None, 0.0


def phase_of(board: chess.Board) -> str:
    pieces = sum(
        len(board.pieces(pt, c)) * tactics.VALUE[pt]
        for pt in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
        for c in chess.COLORS
    )
    if pieces <= 26 and (not board.pieces(chess.QUEEN, chess.WHITE) | board.pieces(chess.QUEEN, chess.BLACK) or pieces <= 20):
        return "endgame"
    if board.fullmove_number <= 10:
        return "opening"
    if board.fullmove_number <= 14:
        home = 0
        for color, rank in ((chess.WHITE, 0), (chess.BLACK, 7)):
            for f in (1, 2, 5, 6):
                p = board.piece_at(chess.square(f, rank))
                if p and p.color == color and p.piece_type in (chess.KNIGHT, chess.BISHOP):
                    home += 1
        if home >= 3:
            return "opening"
    return "middlegame"


def grade_for_loss(loss: float) -> str:
    if loss < 2:
        return "excellent"
    if loss < 5:
        return "good"
    if loss < MISTAKE_LOSS:
        return "inaccuracy"
    if loss < 20:
        return "mistake"
    return "blunder"


def is_brilliant(board: chess.Board, move: chess.Move, is_best: bool, loss: float,
                 win_before: float, win_after: float, gap: float, earlier: chess.Board | None = None) -> bool:
    """A sound sacrifice: material given up on purpose by the best move, or as good as it,
    in a position that is neither bad afterwards nor completely won without the sacrifice.

    `earlier` is the position right after the player's previous move: a piece that was already
    there for the taking then is not praised a second time."""
    if not (is_best or loss < BRILLIANT_LOSS) or move.promotion or board.legal_moves.count() < 2:
        return False
    if win_after < 45 or win_before - gap >= 97:
        return False
    if tactics.sacrifice(board, move) < 2:
        return False
    if tactics.trapped_grab(board, move) or tactics.forces_dead_draw(board, move):
        return False
    return earlier is None or not tactics.already_offered(earlier, board, move)


def top_grade(board: chess.Board, move: chess.Move, is_best: bool, win_after: float, gap: float,
              recapture: bool) -> str:
    """Grade of a move that is the engine's choice, or as good, and gives nothing up."""
    only = gap >= 15 and board.legal_moves.count() > 1 and not recapture and win_after >= 30
    if only and not (board.is_capture(move) and tactics.see(board, move) >= 2):
        return "great"
    return "best" if is_best else "excellent"


def regrade(db, should_stop=None) -> int:
    """Bring the grades of already analysed games up to the current rules, without the engine."""
    if db.get("grading", 1) >= GRADING:
        return 0
    if db.scalar("SELECT 1 FROM games WHERE status='done' LIMIT 1"):
        # so that a bad rule change can be undone; an interrupted run must not replace it with a half-changed copy
        db.snapshot(f"before-grading-{GRADING}", keep_first=True)
    changed, rewritten = 0, False
    for game in db.query("SELECT id, summary, user_color FROM games WHERE status='done'"):
        if should_stop and should_stop():
            return changed
        rows = db.query("SELECT ply, color, fen, uci, best_uci, loss, win_before, win_after, gap, grade, accuracy, eval_before "
                        "FROM moves WHERE game_id=? ORDER BY ply", (game["id"],))
        updates, previous, earlier = {}, None, None
        for i, r in enumerate(rows):
            board, move = chess.Board(r["fen"]), chess.Move.from_uci(r["uci"])
            recapture = previous == move.to_square and board.is_capture(move)
            previous = move.to_square if board.is_capture(move) else None
            last, earlier = earlier, board  # the position before the opponent's move is the one after ours
            if r["grade"] == "book":
                continue
            is_best = r["uci"] == r["best_uci"]
            grade = r["grade"]
            if grade == "inaccuracy" and r["loss"] >= MISTAKE_LOSS:
                before = rows[i - 1] if i else None
                missed = before and before["loss"] >= 10 and r["win_after"] >= 100 - before["win_before"] - 5
                grade = "miss" if missed else "mistake"
            if is_brilliant(board, move, is_best, r["loss"], r["win_before"], r["win_after"], r["gap"] or 0.0, last):
                grade = "brilliant"
            elif grade == "brilliant":
                grade = (top_grade(board, move, is_best, r["win_after"], r["gap"] or 0.0, recapture)
                         if is_best or r["loss"] < 0.5 else grade_for_loss(r["loss"]))
            if grade != r["grade"]:
                updates[r["ply"]] = grade
        # the accuracy of every move follows the current curve, so a change to it reaches stored games too
        wins = [win_percent(r["eval_before"]) for r in rows]
        accuracy = {r["ply"]: round(100.0 if updates.get(r["ply"], r["grade"]) == "book" else move_accuracy(r["loss"]), 2)
                    for r in rows}
        summary = json.loads(game["summary"] or "{}")
        scores = {}
        for color in ("white", "black"):
            if color in summary:
                counts: dict[str, int] = {}
                mine = [(i, r) for i, r in enumerate(rows) if r["color"] == color]
                for _, r in mine:
                    grade = updates.get(r["ply"], r["grade"])
                    counts[grade] = counts.get(grade, 0) + 1
                summary[color]["counts"] = counts
                summary[color]["accuracy"] = scores[color] = game_accuracy([accuracy[r["ply"]] for _, r in mine], [wins[i] for i, _ in mine])
        with db.tx():
            for r in rows:
                if updates.get(r["ply"]) or accuracy[r["ply"]] != r["accuracy"]:
                    db.execute("UPDATE moves SET grade=?, accuracy=? WHERE game_id=? AND ply=?",
                               (updates.get(r["ply"], r["grade"]), accuracy[r["ply"]], game["id"], r["ply"]))
            fields = {"summary": json.dumps(summary)}
            if game["user_color"] in scores:
                fields["user_accuracy"] = scores[game["user_color"]]
                fields["opp_accuracy"] = scores["black" if game["user_color"] == "white" else "white"]
            db.update("games", "id", game["id"], fields)
        changed += len(updates)
        rewritten = rewritten or any(accuracy[r["ply"]] != r["accuracy"] for r in rows)
    db.set("grading", GRADING)
    if changed or rewritten:  # cached reports are keyed on the version, so they must not keep the old accuracies
        db.bump()
    return changed


def game_accuracy(accs: list[float], wins: list[float]) -> float | None:
    """Blend of a volatility-weighted mean and a harmonic mean, so blunders count properly."""
    if not accs:
        return None
    window = max(2, min(8, len(wins) // 10))
    weights = []
    for i in range(len(accs)):
        seg = wins[max(0, i - window // 2): i + window // 2 + 1]
        weights.append(max(0.5, min(12.0, statistics.pstdev(seg) if len(seg) > 1 else 0.5)))
    weighted = sum(a * w for a, w in zip(accs, weights)) / sum(weights)
    harmonic = len(accs) / sum(1.0 / max(a, 1.0) for a in accs)
    return round(0.75 * weighted + 0.25 * harmonic, 1)  # the mix that fitted Chess.com's numbers best


def _mover_mate(mate, color: str, cp: int):
    if mate is None:
        return None
    if mate == 0:
        return 0
    return mate if color == "white" else -mate


def read_pgn(pgn: str):
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None or game.errors:
        raise ValueError("The PGN could not be read.")
    if game.headers.get("Variant", "Standard").lower() not in ("standard", "from position"):
        raise ValueError("Only standard chess games are supported.")
    return game


def analyse_game(row: dict, engine: Engine, nodes: int, cache: dict | None = None, should_stop=None):
    """Return (move rows, summary) for one stored game."""
    game = read_pgn(row["pgn"])
    nodes_list = list(game.mainline())
    start = game.board()
    if not nodes_list:
        raise ValueError("The game has no moves.")
    boards = [start.copy()]
    for n in nodes_list:
        b = boards[-1].copy(stack=False)
        b.push(n.move)
        boards.append(b)

    evals = []
    for i, board in enumerate(boards):
        if should_stop and should_stop():
            raise InterruptedError()
        key = (board.fen(), nodes) if i < 16 else None
        if key and cache is not None and key in cache:
            evals.append(cache[key])
            continue
        res = engine.analyse(board, nodes, multipv=2, game=row.get("id"))
        evals.append(res)
        if key and cache is not None and len(cache) < 5000:
            cache[key] = res

    base, inc = parse_time_control(row.get("time_control") or game.headers.get("TimeControl", ""))
    threshold = max(10.0, min(60.0, base * 0.1)) if base else None
    clocks = {"white": base, "black": base}

    rows = []
    book_open = start.fen() == chess.STARTING_FEN
    prev_loss, prev_win_for_next, prev_capture_sq = 0.0, None, None
    for ply, node in enumerate(nodes_list):
        board, after = boards[ply], boards[ply + 1]
        move = node.move
        color = "white" if board.turn == chess.WHITE else "black"
        lines = evals[ply]
        best = lines[0]
        nxt = evals[ply + 1][0]
        best_uci = best["pv"][0] if best["pv"] else move.uci()
        is_best = move.uci() == best_uci or after.is_checkmate()
        if after.is_checkmate():
            best_uci = move.uci()

        eval_before, eval_after = best["cp"], nxt["cp"]
        win_before = win_percent(pov(eval_before, color))
        win_after = win_percent(pov(eval_after, color))
        if is_best:
            loss, cp_loss = 0.0, 0
        else:
            loss = max(0.0, win_before - win_after)
            clamp = lambda v: max(-1500, min(1500, v))
            cp_loss = max(0, clamp(pov(eval_before, color)) - clamp(pov(eval_after, color)))

        legal = board.legal_moves.count()
        if legal == 1:
            gap = 0.0
        elif len(lines) > 1:
            gap = max(0.0, win_before - win_percent(pov(lines[1]["cp"], color)))
        else:
            gap = 0.0

        book_open = book_open and openings.in_book(after)
        recapture = prev_capture_sq == move.to_square and board.is_capture(move)
        if book_open and loss < 10:
            grade = "book"
        elif is_brilliant(board, move, is_best, loss, win_before, win_after, gap, boards[ply - 1] if ply else None):
            grade = "brilliant"
        elif is_best or loss < 0.5:
            grade = top_grade(board, move, is_best, win_after, gap, recapture)
        else:
            grade = grade_for_loss(loss)
            if (grade in ("mistake", "blunder") and prev_loss >= 10 and prev_win_for_next is not None
                    and win_after >= prev_win_for_next - 5):
                grade = "miss"  # the opponent offered a chance and it went by

        phase = phase_of(board)
        motifs, details = [], {}
        mate_b = _mover_mate(best["mate"], color, eval_before)
        mate_a = _mover_mate(nxt["mate"], color, eval_after)
        if mate_a == 0:
            mate_a = 0
        if not is_best and loss >= 5:
            best_move = chess.Move.from_uci(best_uci)
            motifs, details = tactics.mistake_motifs(
                board, move, best_move, best["pv"], nxt["pv"], mate_b, mate_a)
        mistake_type = None
        if grade in ERROR_GRADES:
            if phase == "endgame":
                mistake_type = "endgame"
            elif set(motifs) & tactics.TACTICAL_TAGS:
                mistake_type = "tactical"
            else:
                mistake_type = "positional"

        clock_after = parse_clock(node_comment(node))
        clock_before = clocks[color]
        spent = None
        if clock_after is not None:
            if clock_before is not None:
                spent = max(0.0, round(clock_before - clock_after + inc, 1))
            clocks[color] = clock_after
        pressure = int(bool(threshold and clock_after is not None and clock_before is not None and clock_before <= threshold))

        rows.append({
            "ply": ply, "color": color, "is_user": int(color == row["user_color"]),
            "move_number": board.fullmove_number, "fen": board.fen(), "uci": move.uci(),
            "san": board.san(move), "best_uci": best_uci,
            "best_san": board.san(chess.Move.from_uci(best_uci)),
            "eval_before": eval_before, "eval_after": eval_after,
            "mate_before": mate_b, "mate_after": mate_a,
            "win_before": round(win_before, 2), "win_after": round(win_after, 2),
            "loss": round(loss, 2), "cp_loss": int(cp_loss),
            "accuracy": round(100.0 if grade == "book" else move_accuracy(loss), 2),
            "grade": grade, "phase": phase, "mistake_type": mistake_type,
            "motifs": json.dumps(motifs), "details": json.dumps(details),
            "pv": json.dumps(best["pv"]), "refutation": json.dumps(nxt["pv"]),
            "gap": round(gap, 2), "clock": clock_after, "time_spent": spent,
            "time_pressure": pressure, "piece": chess.piece_name(board.piece_type_at(move.from_square)),
        })
        prev_loss = loss
        prev_win_for_next = 100 - win_before
        prev_capture_sq = move.to_square if board.is_capture(move) else None

    summary = summarise(rows)
    return rows, summary


def analyse_single(engine: Engine, fen: str, uci: str, nodes: int) -> dict:
    """Judge one move from one position. Returns a row shaped like the stored move rows."""
    board = chess.Board(fen)
    move = chess.Move.from_uci(uci)
    if not board.is_legal(move):
        raise ValueError("That move is not legal here.")
    color = "white" if board.turn == chess.WHITE else "black"
    after = board.copy(stack=False)
    after.push(move)
    lines = engine.analyse(board, nodes, multipv=2)
    best = lines[0]
    best_uci = best["pv"][0] if best["pv"] else uci
    nxt = engine.analyse(after, nodes)[0]
    is_best = uci == best_uci or after.is_checkmate()
    if after.is_checkmate():
        best_uci = uci
    win_before = win_percent(pov(best["cp"], color))
    win_after = win_percent(pov(nxt["cp"], color))
    loss = 0.0 if is_best else max(0.0, win_before - win_after)
    gap = max(0.0, win_before - win_percent(pov(lines[1]["cp"], color))) if len(lines) > 1 else 0.0
    if is_brilliant(board, move, is_best, loss, win_before, win_after, gap):
        grade = "brilliant"
    else:
        grade = "best" if is_best else grade_for_loss(loss)
    mate_b = _mover_mate(best["mate"], color, best["cp"])
    mate_a = _mover_mate(nxt["mate"], color, nxt["cp"])
    motifs, details = [], {}
    if not is_best and loss >= 5:
        motifs, details = tactics.mistake_motifs(
            board, move, chess.Move.from_uci(best_uci), best["pv"], nxt["pv"], mate_b, mate_a)
    return {
        "color": color, "fen": fen, "uci": uci, "san": board.san(move), "best_uci": best_uci,
        "best_san": board.san(chess.Move.from_uci(best_uci)), "move_number": board.fullmove_number,
        "eval_before": best["cp"], "eval_after": nxt["cp"], "win_before": win_before,
        "win_after": win_after, "loss": loss, "gap": gap, "grade": grade,
        "phase": phase_of(board), "motifs": json.dumps(motifs), "details": json.dumps(details),
        "pv": json.dumps(best["pv"]), "refutation": json.dumps(nxt["pv"]),
        "time_spent": None, "time_pressure": 0, "clock": None,
    }


def summarise(rows: list[dict]) -> dict:
    out = {}
    wins = [win_percent(r["eval_before"]) for r in rows]
    for color in ("white", "black"):
        mine = [(i, r) for i, r in enumerate(rows) if r["color"] == color]
        counts: dict[str, int] = {}
        for _, r in mine:
            counts[r["grade"]] = counts.get(r["grade"], 0) + 1
        out[color] = {
            "accuracy": game_accuracy([r["accuracy"] for _, r in mine], [wins[i] for i, _ in mine]),
            "acpl": round(sum(min(r["cp_loss"], 1000) for _, r in mine) / len(mine)) if mine else 0,
            "counts": counts,
        }
    return out
