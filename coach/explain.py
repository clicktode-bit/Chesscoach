"""Plain-language explanations built from the engine data of one move."""

from __future__ import annotations

import json

import chess

from . import narrate, reasons, tactics
from .engine import MATE_CP, format_eval, pov

BIG = 20.0          # a loss of winning chances too large for a small change in the position to explain
GRADE_TEXT = {
    "brilliant": "Brilliant", "great": "Great move", "best": "Best move", "excellent": "Excellent",
    "good": "Good", "book": "Book move", "inaccuracy": "Inaccuracy", "mistake": "Mistake",
    "miss": "Missed chance", "blunder": "Blunder",
}


def line_steps(fen: str, ucis: list[str], limit: int = 8) -> list[dict]:
    """A principal variation as a list of {uci, san, fen, number} for stepping through."""
    board = chess.Board(fen)
    steps = []
    for u in ucis[:limit]:
        move = chess.Move.from_uci(u)
        if not board.is_legal(move):
            break
        san = board.san(move)
        number = f"{board.fullmove_number}{'.' if board.turn == chess.WHITE else '...'}"
        board.push(move)
        steps.append({"uci": u, "san": san, "fen": board.fen(), "number": number})
    return steps


def line_text(steps: list[dict], count: int = 5) -> str:
    out = []
    for i, s in enumerate(steps[:count]):
        if i == 0 or s["number"].endswith("...") is False:
            out.append(f"{s['number']} {s['san']}")
        else:
            out.append(s["san"])
    return " ".join(out)


def standing(win: float) -> str:
    if win >= 97:
        return "completely winning"
    if win >= 80:
        return "winning"
    if win >= 62:
        return "better"
    if win >= 38:
        return "about equal"
    if win >= 20:
        return "worse"
    if win >= 3:
        return "losing"
    return "completely lost"


def _list(pairs) -> str:
    names = [f"{p} on {s}" for p, s in pairs]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def _positional_hints(board: chess.Board, move: chess.Move, phase: str, you: bool = True) -> list[str]:
    hints = []
    piece = board.piece_type_at(move.from_square)
    mover = board.turn
    home = 0 if mover == chess.WHITE else 7
    if phase == "opening":
        if piece == chess.QUEEN and board.fullmove_number <= 6:
            hints.append("Bringing the queen out early usually lets the opponent develop by attacking it.")
        undeveloped = sum(
            1 for f in (1, 2, 5, 6)
            if (p := board.piece_at(chess.square(f, home))) and p.color == mover and p.piece_type in (chess.KNIGHT, chess.BISHOP)
        )
        if undeveloped >= 2 and piece in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(move.from_square) != home and not board.is_capture(move):
            hints.append(f"{'You' if you else 'They'} moved an already developed piece while others were still at home.")
        if undeveloped >= 2 and piece == chess.PAWN and chess.square_file(move.from_square) in (0, 7):
            hints.append("A rook-pawn move does not help development or the centre.")
    if piece == chess.PAWN and board.king(mover) is not None:
        king = board.king(mover)
        if chess.square_rank(king) == home and chess.square_file(king) in (6, 7, 1, 2) and abs(chess.square_file(king) - chess.square_file(move.from_square)) <= 1 and phase != "endgame":
            hints.append("This pawn move loosens the squares around your king.")
    if piece == chess.KING and phase != "endgame" and not board.is_castling(move) and board.has_castling_rights(mover):
        hints.append("Moving the king gives up the right to castle.")
    if phase == "endgame":
        hints.append("In endgames, ask first: can my king become more active, and can a passed pawn advance?")
    return hints


# What a move that lets a tactic go missed, named by the tactic; the "Better" line shows how.
MISSED = {"missed_fork": "a fork", "missed_pin": "a pin", "missed_discovered": "a discovered attack",
          "missed_capture": "free material", "missed_material": "a way to win material"}


def why_bad(row: dict, board: chess.Board, you: bool, taken: int | None = None) -> str:
    """Why a move was worse than the best one. `taken` is the square the move before it captured on."""
    motifs = json.loads(row["motifs"] or "[]")
    d = json.loads(row["details"] or "{}")
    after = board.copy(stack=False)
    move = chess.Move.from_uci(row["uci"])
    after.push(move)
    refutation = line_steps(after.fen(), json.loads(row["refutation"] or "[]"))
    reply = refutation[0]["san"] if refutation else "the reply"
    your = "your" if you else "the"
    parts = []
    if "allowed_mate" in motifs:
        text = f"It allows a forced mate in {d.get('mated_in')}, starting with {reply}."
        if "back_rank" in motifs:
            text += " The king is trapped on its back rank."
        parts.append(text)
    if "missed_mate" in motifs:
        parts.append(f"There was a forced mate in {d.get('mate_in')} and this lets it slip.")
    if "hung_piece" in motifs and "allowed_mate" not in motifs:
        target = f"{your} {d.get('lost_piece')} on {d.get('lost_square')}"
        how = f"puts {target} where it can be taken" if d.get("moved_into") else f"leaves {target} under-protected"
        parts.append(f"This {how}: {reply} wins it.")
    if "allowed_fork" in motifs:
        parts.append(f"It walks into a fork: {reply} lets the {d.get('enemy_fork_piece')} hit the {_list(d.get('enemy_fork_targets', []))}.")
    elif "allowed_pin" in motifs and len(parts) == 0:
        parts.append(f"{reply} now creates a pin or skewer.")
    elif "allowed_discovered" in motifs and len(parts) == 0:
        parts.append(f"{reply} uncovers an attack from a piece behind.")
    if "bad_exchange" in motifs and "hung_piece" not in motifs:
        parts.append("The exchange loses material once all the recaptures are made.")
    if "loses_material" in motifs and not parts:
        parts.append(f"After {line_text(refutation, 4)} material is lost.")
    if "allowed_threat" in motifs and not parts:
        if d.get("threat"):
            piece, square = d["threat"]
            parts.append(f"It allows {reply}, which hits {your} {piece} on {square}. Line: {line_text(refutation, 4)}.")
        else:
            parts.append(f"It allows a sequence that wins material: {line_text(refutation, 5)}.")
    best_move = chess.Move.from_uci(row["best_uci"])
    if (not parts and row["loss"] >= 5 and taken is not None and best_move.to_square == taken
            and board.is_capture(best_move) and move.to_square != taken):
        lost = board.piece_at(taken)
        what = f"the {chess.piece_name(lost.piece_type)} on {chess.square_name(taken)}" if lost else chess.square_name(taken)
        parts.append(f"It does not take back {what}, which has just captured. {row['best_san']} recaptures.")
    missed = [MISSED[m] for m in motifs if m in MISSED]
    if not parts and missed and row["loss"] >= 5:
        parts.append(f"The problem is what it misses: there was {missed[0]} here.")
    if not parts:
        if row["loss"] >= 5:
            labels = [line_text([s], 1) for s in refutation]
            main, lesser = reasons.find(row, board, [s["uci"] for s in refutation], labels,
                                        lambda n: line_text(refutation, n), json.loads(row["pv"] or "[]"), motifs, you)
            hints = _positional_hints(board, move, row["phase"], you)
            # A doubled pawn does not explain a large swing by itself, so say that first.
            if main or (lesser and row["loss"] < BIG):
                found = (main + lesser)[:reasons.MOST]
                # General advice adds little once there is a concrete reason.
                extra = [h for h in hints if not h.startswith("In endgames")
                         and not (h.startswith("This pawn move loosens") and any("open next to" in f for f in found))]
                parts += found + extra[:1]
            else:
                after_this = f" after {line_text(refutation, 4)}" if refutation else ""
                parts.append(f"No single threat explains it, but the engine likes the position clearly less{after_this}.")
                lesser = [f for f in lesser if not f.startswith("It lets ")][:1]       # a quiet answer adds nothing here
                parts += lesser + hints[:2 - len(lesser)]
        else:
            parts.append("This keeps the position healthy.")
    return " ".join(parts)


def why_best(row: dict, board: chess.Board) -> str:
    motifs = json.loads(row["motifs"] or "[]")
    d = json.loads(row["details"] or "{}")
    steps = line_steps(row["fen"], json.loads(row["pv"] or "[]"))
    best = row["best_san"]
    if "missed_mate" in motifs:
        return f"{best} starts the mate: {line_text(steps, 7)}."
    if "missed_fork" in motifs:
        return f"{best} forks the {_list(d.get('fork_targets', []))}."
    if "missed_capture" in motifs and d.get("free"):
        return f"{best} simply wins the {d['free'][0]} on {d['free'][1]}."
    if "missed_pin" in motifs and d.get("pin"):
        kind, front, fsq, back, bsq = d["pin"]
        return f"{best} {kind}s the {front} on {fsq} against the {back} on {bsq}."
    if "missed_discovered" in motifs and d.get("discovered"):
        slider, target, sq = d["discovered"]
        return f"{best} uncovers your {slider} against the {target} on {sq}."
    if "missed_material" in motifs:
        return f"{best} wins material: {line_text(steps, 5)}."
    move = chess.Move.from_uci(row["best_uci"])
    does, _ = narrate.describe(board, move, row["phase"])
    ideas = [f"{best} is stronger." if narrate.plain(does) else f"{best} is stronger: it {narrate.clauses(does)}."]
    if row["loss"] >= 5 and "hung_piece" in motifs:
        ideas.append("It also keeps every piece protected.")
    ideas.append(f"Main line: {line_text(steps, 5)}.")
    return " ".join(ideas)


def captured_on(before: dict | None) -> int | None:
    """The square the previous move captured on, if it captured."""
    if not before:
        return None
    board, move = chess.Board(before["fen"]), chess.Move.from_uci(before["uci"])
    return move.to_square if board.is_capture(move) else None


def likely_reply(row: dict, board: chess.Board, punish: list[dict]) -> str:
    """The answer the engine expects, and what that answer does."""
    if not punish:
        return ""
    move = chess.Move.from_uci(row["uci"])
    after = board.copy(stack=False)
    taken = move.to_square if board.is_capture(move) else None
    after.push(move)
    reply = chess.Move.from_uci(punish[0]["uci"])
    does, _ = narrate.describe(after, reply, row["phase"], taken)
    return f"Expected next: {punish[0]['san']}, which {narrate.clauses(does)}."


TRICKY_GAP = 15  # win-chance points between the opponent's best reply and their second best


def tricky(row: dict, reply: dict | None) -> str:
    """Chess.com: "a Good move or an Inaccuracy that puts your opponent in a hard spot". The rest of its rule is
    not published; "hard spot" is read here as the opponent having one good answer (second best 15+ points worse).
    `reply` is the next move."""
    if not reply or row["grade"] not in ("good", "inaccuracy"):
        return ""
    if (reply.get("gap") or 0) < TRICKY_GAP or not reply.get("best_san"):
        return ""
    found = reply["uci"] == reply["best_uci"]
    return f"Only {reply['best_san']} holds the position here, and the reply {'found it' if found else 'missed it'}."


def explain(row: dict, user_color: str, before: dict | None = None, reply: dict | None = None) -> dict:
    """Everything the interface needs to discuss one analysed move. `before` is the move before it, `reply` the one after."""
    board = chess.Board(row["fen"])
    color = row["color"]
    you = color == user_color
    grade = row["grade"]
    best_line = line_steps(row["fen"], json.loads(row["pv"] or "[]"))
    after = board.copy(stack=False)
    after.push_uci(row["uci"])
    punish_line = line_steps(after.fen(), json.loads(row["refutation"] or "[]"))
    subject = "You" if you else "Your opponent"
    out = {
        "headline": f"{row['move_number']}{'.' if color == 'white' else '...'} {row['san']} — {GRADE_TEXT.get(grade, grade)}",
        "grade": grade, "why": "", "better": "", "swing": "", "does": "", "idea": "", "reply": "", "threats": [], "tricky": tricky(row, reply),
        "best_line": best_line, "punish_line": punish_line,
        "eval_before": format_eval(row["eval_before"]), "eval_after": format_eval(row["eval_after"]),
    }
    move = chess.Move.from_uci(row["uci"])
    taken = captured_on(before)
    lost = chess.Move.from_uci(punish_line[0]["uci"]).to_square if punish_line and row["loss"] >= 10 else None
    does, threats = narrate.describe(board, move, row["phase"], taken, lost)
    out["does"] = narrate.sentence(does)
    out["threats"] = threats
    out["reply"] = likely_reply(row, board, punish_line)
    if row["uci"] != row["best_uci"] and row["loss"] < 2 and grade != "book":
        other, _ = narrate.describe(board, chess.Move.from_uci(row["best_uci"]), row["phase"], taken)
        if not narrate.plain(other):
            out["idea"] = f"The engine's choice, {row['best_san']}, {narrate.clauses(other)}."
    if row["loss"] < 5 and not board.is_capture(move) and punish_line:
        ahead = narrate.outcome_of_line(board, [row["uci"]] + [s["uci"] for s in punish_line])
        if ahead is not None and ahead >= 2:
            out["does"] += " In the expected line this wins material."
    if row["uci"] != row["best_uci"] and row["loss"] >= 2 and grade != "book":  # theory is not criticised
        out["why"] = why_bad(row, board, you, taken)
        out["better"] = why_best(row, board)
        a, b = standing(row["win_before"]), standing(row["win_after"])
        if a != b:
            out["swing"] = f"{subject} went from {a} to {b}."
    elif grade == "brilliant":
        bait = tactics.offered_piece(board, chess.Move.from_uci(row["uci"]))
        offer = f"the {bait[0]} on {bait[1]} is left to be taken" if bait else "material is offered"
        out["why"] = f"A sound sacrifice: {offer}, and the engine still likes the position."
    elif grade == "great":
        out["why"] = "The only move that keeps this level of advantage. Finding it matters."
    elif grade == "book":
        out["why"] = "A well-known opening move."
    elif row["uci"] == row["best_uci"]:
        out["why"] = "This matches the engine's first choice."
    else:
        out["why"] = f"A fine move. The engine slightly preferred {row['best_san']}."
    if row.get("time_spent") is not None and row["loss"] >= 10:
        if row["time_pressure"]:
            out["swing"] += " Played in time trouble."
        elif row["time_spent"] <= 3 and (row.get("clock") or 0) > 60:
            out["swing"] += f" Played in {row['time_spent']:.0f}s with plenty of time left: slow down in moments like this."
    out["swing"] = out["swing"].strip()
    return out
