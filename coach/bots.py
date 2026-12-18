"""Sparring bots around your rating, with a server-side chess clock."""

from __future__ import annotations

import json
import random
import threading
import time

import chess
import chess.pgn

from . import explain, human, openings, puzzles, room
from .db import DB, now, today

LEVELS = (
    ("rookie", "Rookie", -300, "Makes real mistakes. Good for practising punishment."),
    ("casual", "Casual", -150, "A little below you."),
    ("rival", "Rival", 0, "About your strength."),
    ("challenger", "Challenger", 150, "A step above you."),
    ("boss", "Boss", 300, "A real test."),
)
ENGINE = ("engine", "Stockfish", 0, "Plays the best moves. For endgame practice.")
ENGINE_ELO = 3200
ENGINE_NODES = 600_000
SPARRING_WEIGHT = 0.35
MIN_USER_MOVES = 5


def _level(ident: str) -> tuple:
    return next((l for l in LEVELS + (ENGINE,) if l[0] == ident), LEVELS[2])


def levels(db: DB) -> list[dict]:
    rating = puzzles.user_rating(db)
    return [{"id": i, "name": n, "elo": max(400, min(2800, rating + off)), "blurb": b} for i, n, off, b in LEVELS]


class BotManager:
    def __init__(self, db: DB, engine, on_finished=None, net=None):
        self.db = db
        self.engine = engine
        self.net = net  # maia.Maia, for bots that play like people
        self.lock = threading.RLock()
        self.on_finished = on_finished

    # ----- helpers -----
    def _row(self, gid: int) -> dict:
        r = self.db.one("SELECT * FROM bot_games WHERE id=?", (gid,))
        if not r:
            raise KeyError("That game does not exist.")
        return r

    @staticmethod
    def _board(row: dict) -> chess.Board:
        board = chess.Board(row["start_fen"]) if row["start_fen"] else chess.Board()
        for u in json.loads(row["moves"]):
            board.push_uci(u)
        return board

    def _clocks(self, row: dict, board: chess.Board):
        white, black = row["white_ms"], row["black_ms"]
        if row["base_sec"] and row["status"] == "playing" and row["turn_started"]:
            spent = int(max(0.0, time.time() - row["turn_started"]) * 1000)
            if board.turn == chess.WHITE:
                white = max(0, white - spent)
            else:
                black = max(0, black - spent)
        return white, black

    # ----- public -----
    def new(self, level: str, color: str = "random", base: int = 300, inc: int = 3, fen: str | None = None,
            plan_day=None, plan_item=None, label: str = "") -> dict:
        if level == ENGINE[0]:
            if not room.ending(fen):
                raise ValueError("Stockfish at full strength is only for the endgame positions.")
            info = {"elo": ENGINE_ELO}
        else:
            info = next((l for l in levels(self.db) if l["id"] == level), None)
        if not info:
            raise ValueError("Unknown bot level.")
        if fen:
            board = chess.Board(fen)
            if not board.is_valid() or board.is_game_over():
                raise ValueError("That position cannot be played.")
            if board.fen() == chess.STARTING_FEN:
                fen = None
        if color not in ("white", "black"):
            color = random.choice(("white", "black"))
        base, inc = max(0, min(int(base), 3600)), max(0, min(int(inc), 60))
        with self.lock:
            gid = self.db.insert("bot_games", {
                "ts": now(), "level": level, "elo": info["elo"], "user_color": color, "base_sec": base,
                "inc_sec": inc, "start_fen": fen, "white_ms": base * 1000, "black_ms": base * 1000,
                "turn_started": time.time(), "plan_day": plan_day, "plan_item": plan_item, "label": label,
            })
            row = self._row(gid)
            board = self._board(row)
            if (board.turn == chess.WHITE) != (color == "white"):
                self._bot_move(row, board)
        return self.view(gid)

    def view(self, gid: int) -> dict:
        with self.lock:
            row = self._row(gid)
            board = self._board(row)
            white, black = self._clocks(row, board)
            if row["status"] == "playing" and row["base_sec"]:
                mine = white if row["user_color"] == "white" else black
                if mine <= 0:
                    self._flag(row, board)
                    row = self._row(gid)
                    white, black = row["white_ms"], row["black_ms"]
        replay = chess.Board(row["start_fen"]) if row["start_fen"] else chess.Board()
        sans, fens, checks = [], [replay.fen()], [replay.is_check()]
        for u in json.loads(row["moves"]):
            m = chess.Move.from_uci(u)
            sans.append(replay.san(m))
            replay.push(m)
            fens.append(replay.fen())
            checks.append(replay.is_check())
        user_turn = row["status"] == "playing" and (replay.turn == chess.WHITE) == (row["user_color"] == "white")
        info = _level(row["level"])
        bot_moved_last = bool(sans) and (replay.turn == chess.WHITE) == (row["user_color"] == "white")
        wait = max(0.0, (row["turn_started"] or 0) - time.time()) if bot_moved_last else 0.0
        return {
            "wait_ms": int(wait * 1000), "prev_check": checks[-2] if len(checks) > 1 else False,
            "id": row["id"], "fen": replay.fen(), "fens": fens, "sans": sans, "moves": json.loads(row["moves"]),
            "user_color": row["user_color"], "level": row["level"], "bot_name": info[1], "elo": row["elo"],
            "base": row["base_sec"], "inc": row["inc_sec"], "white_ms": white, "black_ms": black,
            "status": row["status"], "result": row["result"], "reason": row["reason"], "user_turn": user_turn,
            "turn": "white" if replay.turn else "black", "check": replay.is_check(),
            "legal": [m.uci() for m in replay.legal_moves] if user_turn else [],
            "game_id": row["game_id"], "label": row["label"], "think_first": bool(self.db.get("think_first")),
        }

    def move(self, gid: int, uci: str) -> dict:
        with self.lock:
            row = self._row(gid)
            board = self._board(row)
            if row["status"] != "playing":
                raise ValueError("This game is over.")
            if (board.turn == chess.WHITE) != (row["user_color"] == "white"):
                raise ValueError("It is not your turn.")
            move = chess.Move.from_uci(uci)
            if not board.is_legal(move):
                raise ValueError("That move is not legal.")
            if row["base_sec"]:
                white, black = self._clocks(row, board)
                key = "white_ms" if row["user_color"] == "white" else "black_ms"
                left = white if key == "white_ms" else black
                if left <= 0:
                    self._flag(row, board)
                    return self.view(gid)
                row[key] = left + row["inc_sec"] * 1000
            self._push(row, board, move)
            if row["status"] == "playing":
                self._bot_move(row, board)
        return self.view(gid)

    def _bot_move(self, row: dict, board: chess.Board) -> None:
        began = time.time()
        if row["level"] == ENGINE[0]:
            line = self.engine.analyse(board, ENGINE_NODES)[0]["pv"]
            move = chess.Move.from_uci(line[0]) if line else next(iter(board.legal_moves))
        else:
            platform = puzzles.user_platform(self.db)
            shares = human.profile(self.db, row["elo"], platform)
            move = human.choose_move(self.engine, board, row["elo"], shares, net=self.net, platform=platform)
        key = "black_ms" if row["user_color"] == "white" else "white_ms"
        think = human.think_seconds(board, move, row["base_sec"], row["inc_sec"], row[key])
        if row["base_sec"]:
            row[key] = int(max(1000, row[key] - think * 1000) + row["inc_sec"] * 1000)
        # The move is only shown once the thinking time is over, and your clock starts then.
        self._push(row, board, move, began + think)

    def _push(self, row: dict, board: chess.Board, move: chess.Move, shown_at: float | None = None) -> None:
        board.push(move)
        moves = json.loads(row["moves"]) + [move.uci()]
        row["moves"] = json.dumps(moves)
        row["turn_started"] = max(time.time(), shown_at or 0.0)
        self.db.update("bot_games", "id", row["id"], {
            "moves": row["moves"], "turn_started": row["turn_started"],
            "white_ms": int(row["white_ms"]), "black_ms": int(row["black_ms"])})
        outcome = board.outcome(claim_draw=True)
        if outcome:
            if outcome.winner is None:
                result = "draw"
            else:
                result = "win" if (outcome.winner == chess.WHITE) == (row["user_color"] == "white") else "loss"
            reason = outcome.termination.name.lower().replace("_", " ")
            self._finish(row, result, reason)

    def _flag(self, row: dict, board: chess.Board) -> None:
        user_white = row["user_color"] == "white"
        bot_can_win = not board.has_insufficient_material(not user_white)
        row["white_ms" if user_white else "black_ms"] = 0
        self.db.update("bot_games", "id", row["id"], {"white_ms": row["white_ms"], "black_ms": row["black_ms"]})
        self._finish(row, "loss" if bot_can_win else "draw", "time")

    def resign(self, gid: int) -> dict:
        with self.lock:
            row = self._row(gid)
            if row["status"] == "playing":
                self.db.update("bot_games", "id", gid, {"turn_started": time.time()})  # show everything at once
                self._finish(row, "loss", "resignation")
        return self.view(gid)

    def abort(self, gid: int) -> dict:
        with self.lock:
            row = self._row(gid)
            if row["status"] == "playing":
                self.db.update("bot_games", "id", gid, {"status": "aborted", "turn_started": time.time()})
                row["status"] = "aborted"
        return self.view(gid)

    def _finish(self, row: dict, result: str, reason: str) -> None:
        row["status"] = "finished"
        fields = {"status": "finished", "result": result, "reason": reason}
        board = self._board(row)
        moves = [chess.Move.from_uci(u) for u in json.loads(row["moves"])]
        start = chess.Board(row["start_fen"]) if row["start_fen"] else chess.Board()
        user_white = row["user_color"] == "white"
        first_is_user = (start.turn == chess.WHITE) == user_white
        user_moves = (len(moves) + (1 if first_is_user else 0)) // 2
        if row["level"] == ENGINE[0]:
            # An endgame exercise: it counts as training, not as one of your games.
            target = room.ending(row["start_fen"])
            if target and user_moves:
                room.record(self.db, "endgames", target["id"], room.achieved(target["goal"], result))
        elif user_moves >= MIN_USER_MOVES or (board.is_checkmate() and user_moves >= 1):
            fields["game_id"] = self._store(row, result, reason, start, moves)
        self.db.update("bot_games", "id", row["id"], fields)
        if fields.get("game_id") and self.on_finished:
            self.on_finished()

    def _store(self, row, result, reason, start, moves):
        info = _level(row["level"])
        game = chess.pgn.Game()
        if row["start_fen"]:
            game.setup(start)
        user_white = row["user_color"] == "white"
        bot = f"{info[1]} bot"
        game.headers["Event"] = "Sparring"
        game.headers["White"] = "You" if user_white else bot
        game.headers["Black"] = bot if user_white else "You"
        score = {"draw": "1/2-1/2", "win": "1-0" if user_white else "0-1", "loss": "0-1" if user_white else "1-0"}[result]
        game.headers["Result"] = score
        game.headers["TimeControl"] = f"{row['base_sec']}+{row['inc_sec']}" if row["base_sec"] else "-"
        node = game
        for m in moves:
            node = node.add_variation(m)
        pgn = game.accept(chess.pgn.StringExporter(headers=True, variations=False, comments=False))
        term = {"time": "time", "resignation": "resignation", "checkmate": "checkmate"}.get(reason, "draw" if result == "draw" else reason)
        return self.db.insert("games", {
            "platform": "sparring", "platform_id": f"bot-{row['id']}-{row['ts']}", "pgn": pgn,
            "user_color": row["user_color"], "result": result, "termination": term, "time_class": "sparring",
            "time_control": game.headers["TimeControl"], "end_time": now(), "url": "",
            "opening": (openings.name_for(moves) if not row["start_fen"] else "Practice position") or "Unknown",
            "user_name": "You", "user_rating": None, "opp_name": bot, "opp_rating": row["elo"], "rated": 0,
            "ply_count": len(moves), "status": "pending", "priority": 10, "weight": SPARRING_WEIGHT, "imported_at": now(),
        })

    def recent(self, limit: int = 10) -> list[dict]:
        return self.db.query(
            "SELECT b.id, b.ts, b.level, b.elo, b.user_color, b.status, b.result, b.reason, b.game_id, b.base_sec, b.inc_sec, "
            "g.user_accuracy, g.status AS analysis FROM bot_games b LEFT JOIN games g ON g.id=b.game_id "
            "WHERE b.status<>'aborted' ORDER BY b.id DESC LIMIT ?", (limit,))

    def review(self, gid: int) -> dict:
        row = self._row(gid)
        if row["level"] == ENGINE[0]:
            target = room.ending(row["start_fen"])
            if row["status"] != "finished" or not target:
                return {"status": "none", "text": ""}
            done = room.achieved(target["goal"], row["result"])
            aim = "win" if target["goal"] == "win" else "draw"
            return {"status": "none", "text": f"Goal reached: you {'won' if row['result'] == 'win' else 'held'} it. "
                                             "Try the next one." if done else f"The goal was to {aim} this. {target['tip']}"}
        if not row["game_id"]:
            return {"status": "none", "text": "The game was too short to review."}
        game = self.db.one("SELECT * FROM games WHERE id=?", (row["game_id"],))
        if not game:
            return {"status": "none", "text": "That game was deleted."}
        if game["status"] != "done":
            return {"status": game["status"], "text": game["error"] or "The coach is reviewing your game…", "game_id": game["id"]}
        moves = self.db.query("SELECT * FROM moves WHERE game_id=? AND is_user=1 ORDER BY ply", (game["id"],))
        bad = sorted((m for m in moves if m["loss"] >= 8), key=lambda m: -m["loss"])[:3]
        good = [m for m in moves if m["grade"] in ("brilliant", "great")]
        picks = bad[:]
        if good and len(picks) < 3:
            picks.append(good[0])
        moments = []
        for m in sorted(picks, key=lambda m: m["ply"]):
            e = explain.explain(m, game["user_color"])
            moments.append({"ply": m["ply"], "headline": e["headline"], "grade": m["grade"], "why": e["why"],
                            "better": e["better"], "fen": m["fen"], "uci": m["uci"], "best_uci": m["best_uci"]})
        if not bad:
            note = "A clean game: no serious errors. Try the next bot level."
        else:
            phase = bad[0]["phase"]
            note = f"The key moment came in the {phase}. Work through the moments below before your next game."
        return {"status": "done", "game_id": game["id"], "accuracy": game["user_accuracy"],
                "opp_accuracy": game["opp_accuracy"], "moments": moments, "note": note, "day": today()}
