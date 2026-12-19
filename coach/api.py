"""Everything the interface can ask for. Calls are made directly inside the app: there is no server."""

from __future__ import annotations

import json
import logging
import re
import sys
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import chess

from . import __version__, adapt, analysis, bots, cards, chat, drills, explain, human, importers, maia, openings, peers, plan, profile, progress, puzzles, report, room, story, tactics
from .db import DB, now, today
from .engine import APP_DIR, Engine, EngineMissing, default_workers, find_stockfish, format_eval, win_percent
from .jobs import Jobs

log = logging.getLogger("coach")
MAX_BODY = 6 * 1024 * 1024
SEARCH_SECONDS = 15.0  # longest the analysis board thinks about one position
QUEUE = 10             # how many recent games with mistakes the home page asks you to review
REVIEWED = "EXISTS(SELECT 1 FROM reviews v WHERE v.game_id=games.id)"
HAS_MISTAKE = ("EXISTS(SELECT 1 FROM moves m WHERE m.game_id=games.id AND m.color=games.user_color "
               f"AND m.loss>={story.COSTLY} AND m.uci<>m.best_uci)")


class EngineProxy:
    """Creates the engine on first use and follows changes of the configured path."""

    def __init__(self, db: DB, hash_mb: int = 64):
        self.db, self.hash_mb = db, hash_mb
        self._engine = None
        self._lock = threading.Lock()

    def get(self) -> Engine:
        with self._lock:
            path = find_stockfish(self.db.get("engine_path"))
            if self._engine is None or self._engine.path != path:
                if self._engine:
                    self._engine.close()
                self._engine = Engine(path, self.hash_mb, low_priority=False)
            return self._engine

    def analyse(self, *a, **k):
        return self.get().analyse(*a, **k)

    def search(self, *a, **k):
        return self.get().search(*a, **k)

    def close(self):
        if self._engine:
            self._engine.close()


class App:
    def __init__(self, data_dir: Path):
        data_dir = Path(data_dir)
        self.db = DB(data_dir / "coach.db")
        self.jobs = Jobs(self.db)
        self.engine = EngineProxy(self.db, 128)
        self.bot_engine = EngineProxy(self.db, 32)
        self.live_engine = EngineProxy(self.db, 128)
        self.latest_search = 0
        self.maia = maia.Maia(low_priority=False)
        self.bots = bots.BotManager(self.db, self.bot_engine, on_finished=self.jobs.notify, net=self.maia)
        self.plan_lock = threading.Lock()

    def close(self):
        self.latest_search += 1
        self.jobs.stop()
        self.engine.close()
        self.bot_engine.close()
        self.live_engine.close()
        self.maia.close()
        self.db.close()  # the last connection to close folds the write-ahead log back into coach.db

    # ------------------------------------------------------------ general
    def state(self):
        accounts = self.db.query("SELECT a.*, (SELECT COUNT(*) FROM games g WHERE g.account_id=a.id) AS games FROM accounts a")
        total = self.db.scalar("SELECT COUNT(*) FROM games")
        engine_ok, engine_path, engine_error = True, "", None
        try:
            engine_path = find_stockfish(self.db.get("engine_path"))
        except EngineMissing as exc:
            engine_ok, engine_error = False, str(exc)
        out = {
            "app": "chesscoach", "version": __version__, "today": today(),
            "data_folder": str(Path(self.db.path).parent),
            "onboarded": bool(accounts or total or self.db.get("onboarded", False)),
            "accounts": accounts, "games": total, "settings": self.db.settings(),
            "jobs": self.jobs.status(), "cards_due": cards.stats(self.db, today())["due"], "week": plan.week(self.db),
            "notices": self.db.query("SELECT * FROM notices WHERE seen=0 ORDER BY id DESC LIMIT 5"),
            "engine": {"ok": engine_ok, "path": engine_path, "error": engine_error or self.jobs.engine_error,
                       "human": self.maia.available()},
            "auto_workers": default_workers(),
        }
        if not accounts:
            out["suggestion"] = self._suggested_username()
        return out


    @staticmethod
    def _suggested_username():
        """If the sister tool 'weakfinder' sits next door, offer the name typed there."""
        start = Path(sys.executable) if getattr(sys, "frozen", False) else APP_DIR
        for folder in start.parents:
            try:
                data = json.loads((folder / "weakfinder" / "gui_settings.json").read_text(encoding="utf-8"))
                name = str(data.get("user", "")).strip()
                return name if importers.NAME_RE.match(name) else None
            except (OSError, ValueError):
                continue
        return None

    def add_account(self, body):
        platform = body.get("platform")
        if not isinstance(platform, str) or platform not in importers.PLATFORMS:  # a list would crash the lookup
            raise ValueError("Choose Chess.com or Lichess.")
        name = importers.verify_user(platform, str(body.get("username", "")))
        if self.db.one("SELECT id FROM accounts WHERE platform=? AND lower(username)=lower(?)", (platform, name)):
            raise ValueError("That account is already linked.")
        self.db.insert("accounts", {"platform": platform, "username": name, "linked_at": now()})
        self.db.set("onboarded", True)
        self.jobs.trigger_sync()
        return self.state()

    def remove_account(self, body):
        aid = int(body.get("id", 0))
        with self.db.tx():
            if body.get("delete_games"):
                self.db.execute("DELETE FROM games WHERE account_id=?", (aid,))
            else:
                self.db.execute("UPDATE games SET account_id=NULL WHERE account_id=?", (aid,))
            self.db.execute("DELETE FROM accounts WHERE id=?", (aid,))
        self.db.bump()
        return self.state()

    def save_settings(self, body):
        checks = {
            "budget": lambda v: v in (10, 15, 30),
            "backfill": lambda v: isinstance(v, int) and 10 <= v <= 500,
            "time_classes": lambda v: isinstance(v, list) and v and set(v) <= {"rapid", "blitz", "bullet", "daily"},
            "sync_hours": lambda v: v in (0, 1, 3, 6, 12, 24),
            "quality": lambda v: v in ("fast", "standard", "deep"),
            "workers": lambda v: isinstance(v, int) and 0 <= v <= 12,
            "theme": lambda v: v in ("auto", "light", "dark"),
            "board": lambda v: v in ("slate", "green", "walnut", "blue"),
            "pieces": lambda v: v in ("chesscom", "classic", "chessnut", "merida", "fantasy", "rhosgfx", "papercut"),
            "sounds": lambda v: isinstance(v, bool),
            "colorblind": lambda v: isinstance(v, bool),
            "coach_voice": lambda v: v in ("coach", "hikaru"),
            "think_first": lambda v: isinstance(v, bool),
            "depth": lambda v: isinstance(v, int) and 8 <= v <= 30,
            "online_puzzles": lambda v: isinstance(v, bool),
            "engine_path": lambda v: isinstance(v, str) and (v == "" or Path(v).is_file()),
            "paused": lambda v: isinstance(v, bool),
            "onboarded": lambda v: isinstance(v, bool),
        }
        for key, value in body.items():
            if key not in checks or not checks[key](value):
                raise ValueError("The Stockfish path does not point to a file." if key == "engine_path" else f"Invalid value for {key}.")
        old = self.db.get("time_classes")
        for key, value in body.items():
            self.db.set(key, value)
        if "time_classes" in body and set(body["time_classes"]) - set(old):
            self.db.execute("UPDATE accounts SET backfilled=0")
            self.jobs.trigger_sync()
        if "engine_path" in body:
            self.jobs.engine_error = None
        self.jobs.notify()
        return self.state()

    def import_pgn(self, body):
        names = {a["username"].lower() for a in self.db.query("SELECT username FROM accounts")}
        color = body.get("color", "auto")
        if color not in ("auto", "white", "black"):
            raise ValueError("Invalid colour.")
        games = importers.parse_pgn_text(str(body.get("pgn", "")), color, names)
        added = importers.store_games(self.db, games)
        if added:
            self.db.execute("UPDATE games SET priority=5 WHERE platform='pgn' AND status='pending'")
        self.db.set("onboarded", True)
        self.jobs.notify()
        ids = [self.db.scalar("SELECT id FROM games WHERE platform='pgn' AND platform_id=?", (g["platform_id"],)) for g in games]
        return {"added": added, "duplicates": len(games) - added, "ids": ids}

    # ------------------------------------------------------------ games
    def list_games(self, query):
        where, args = ["1=1"], []
        if query.get("result") in ("win", "loss", "draw"):
            where.append("result=?")
            args.append(query["result"])
        if query.get("time") in ("rapid", "blitz", "bullet", "daily", "otb", "sparring"):
            where.append("time_class=?")
            args.append(query["time"])
        if query.get("q"):
            where.append("(opp_name LIKE ? ESCAPE '\\' OR opening LIKE ? ESCAPE '\\')")
            like = query["q"].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            args += [f"%{like}%"] * 2
        if query.get("review") == "todo":
            where.append(f"status='done' AND {HAS_MISTAKE} AND NOT {REVIEWED}")
        elif query.get("review") == "done":
            where.append(REVIEWED)
        clause = " AND ".join(where)
        offset = max(0, int(query.get("offset", 0)))
        rows = self.db.query(
            "SELECT id, platform, user_color, result, termination, time_class, time_control, end_time, url, opening, "
            "user_name, user_rating, opp_name, opp_rating, status, error, user_accuracy, opp_accuracy, summary, ply_count, "
            "(SELECT COUNT(*) FROM cards c WHERE c.game_id=games.id) AS cards, "
            f"{REVIEWED} AS reviewed, (status='done' AND {HAS_MISTAKE}) AS has_mistakes, "
            "(SELECT found FROM reviews v WHERE v.game_id=games.id) AS found, "
            "(SELECT total FROM reviews v WHERE v.game_id=games.id) AS total "
            f"FROM games WHERE {clause} ORDER BY end_time DESC, id DESC LIMIT 50 OFFSET ?", (*args, offset))
        for r in rows:
            summary = json.loads(r.pop("summary") or "{}")
            counts = (summary.get(r["user_color"]) or {}).get("counts", {})
            r["blunders"] = counts.get("blunder", 0)
            r["mistakes"] = counts.get("mistake", 0) + counts.get("miss", 0)
            r["brilliant"] = counts.get("brilliant", 0)
        return {"games": rows, "total": self.db.scalar(f"SELECT COUNT(*) FROM games WHERE {clause}", args), "offset": offset}

    def game(self, gid):
        g = self.db.one("SELECT * FROM games WHERE id=?", (gid,))
        if not g:
            raise KeyError("That game does not exist.")
        g["summary"] = json.loads(g["summary"] or "null")
        rows = self.db.query("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (gid,))
        carded = {c["ply"] for c in self.db.query("SELECT ply FROM cards WHERE game_id=?", (gid,))}
        crowd = peers.game_lines(self.db, gid)
        moves = []
        overview = None
        if rows and g["status"] == "done":
            overview = story.build(g, rows)
            overview["opening_record"] = story.opening_record(self.db, g)
            overview["tricky"] = {"white": {}, "black": {}}  # Good moves and Inaccuracies that are Tricky, by colour
            for before, r, reply in zip([None] + rows, rows, rows[1:] + [None]):
                e = explain.explain(r, g["user_color"], before, reply)
                if e["tricky"]:
                    overview["tricky"][r["color"]][r["grade"]] = overview["tricky"][r["color"]].get(r["grade"], 0) + 1
                moves.append({
                    "ply": r["ply"], "color": r["color"], "number": r["move_number"], "san": r["san"], "uci": r["uci"],
                    "fen": r["fen"], "best_uci": r["best_uci"], "best_san": r["best_san"], "grade": r["grade"],
                    "eval": r["eval_after"], "eval_before": r["eval_before"], "loss": r["loss"], "phase": r["phase"],
                    "clock": r["clock"], "time_spent": r["time_spent"], "mistake_type": r["mistake_type"],
                    "card": r["ply"] in carded, "explain": e, "peers": crowd.get(r["ply"]),
                })
        else:
            if g["status"] == "pending" and g["priority"] < 20:
                self.db.update("games", "id", gid, {"priority": 20})
                self.jobs.notify()
            pgn = analysis.read_pgn(g["pgn"])
            board = pgn.board()
            for i, node in enumerate(pgn.mainline()):
                moves.append({"ply": i, "color": "white" if board.turn else "black", "number": board.fullmove_number,
                              "san": board.san(node.move), "uci": node.move.uci(), "fen": board.fen(), "grade": None})
                board.push(node.move)
        final = None
        if moves:
            b = chess.Board(moves[-1]["fen"])
            b.push_uci(moves[-1]["uci"])
            final = b.fen()
        return {"game": g, "moves": moves, "final_fen": final, "overview": overview, "review": self._review(gid)}

    def _review(self, gid):
        return self.db.one("SELECT ts, found, total FROM reviews WHERE game_id=?", (gid,))

    def mark_reviewed(self, gid, body):
        """You went through your mistakes in a game; `found` of `total` when you replayed them."""
        if not self.db.one("SELECT id FROM games WHERE id=? AND status='done'", (gid,)):
            raise ValueError("That game has not been analysed yet.")
        found, total = body.get("found"), body.get("total")
        if total is not None or found is not None:
            if not (type(found) is int and type(total) is int and 0 <= found <= total <= 1000):
                raise ValueError("Bad request.")
        self.db.execute("INSERT INTO reviews(game_id, ts, found, total) VALUES(?,?,?,?) ON CONFLICT(game_id) DO UPDATE SET "
                        "ts=excluded.ts, found=COALESCE(excluded.found, found), total=COALESCE(excluded.total, total)",
                        (gid, now(), found, total))
        return {"review": self._review(gid)}

    def accuracy_if(self, gid, body):
        """What the game's accuracy would have been had the given plies been played as the engine's choice."""
        g = self.db.one("SELECT user_color, user_accuracy FROM games WHERE id=? AND status='done'", (gid,))
        plies = body.get("plies")
        if not g:
            raise ValueError("That game has not been analysed yet.")
        if not (isinstance(plies, list) and len(plies) <= 1000 and all(type(p) is int for p in plies)):
            raise ValueError("Bad request.")
        rows = self.db.query("SELECT ply, color, accuracy, eval_before, cp_loss, grade FROM moves WHERE game_id=? ORDER BY ply", (gid,))
        fixed = [dict(r, accuracy=100.0, cp_loss=0) if r["ply"] in plies and r["color"] == g["user_color"] else r for r in rows]
        return {"now": g["user_accuracy"], "if_found": analysis.summarise(fixed)[g["user_color"]]["accuracy"]}

    def delete_game(self, gid):
        self.db.execute("DELETE FROM games WHERE id=?", (gid,))
        self.db.bump()
        return {"ok": True}

    def analyse_again(self, gid):
        self.db.execute("UPDATE games SET status='pending', priority=20, error=NULL WHERE id=? AND status<>'running'", (gid,))
        self.jobs.notify()
        return {"ok": True}

    # ------------------------------------------------------------ board helpers
    def position(self, body):
        board = chess.Board(body.get("fen") or chess.STARTING_FEN)
        if not board.is_valid():
            raise ValueError("That is not a legal chess position.")
        san = None
        if body.get("uci"):
            move = chess.Move.from_uci(body["uci"])
            if not board.is_legal(move):
                raise ValueError("That move is not legal.")
            san = board.san(move)
            board.push(move)
        outcome = board.outcome()
        return {"fen": board.fen(), "san": san, "legal": [m.uci() for m in board.legal_moves],
                "check": board.is_check(), "over": outcome.result() if outcome else None}

    def search(self, body):
        """The analysis board: the best few continuations from one position.

        A newer request makes an older one give up, so stepping through moves stays quick.
        """
        board = chess.Board(body.get("fen") or chess.STARTING_FEN)
        if not board.is_valid():
            raise ValueError("That is not a legal chess position.")
        depth = max(6, min(30, int(body.get("depth", 18))))
        count = max(1, min(5, int(body.get("lines", 3))))
        mine = int(body.get("ticket", 0))
        self.latest_search = max(self.latest_search, mine)
        found = self.live_engine.search(board, max(1, min(count, board.legal_moves.count())), depth, SEARCH_SECONDS,
                                        lambda: self.latest_search > mine)
        if found is None:
            return {"stale": True}
        outcome = board.outcome()
        return {
            "fen": board.fen(), "depth": found[0]["depth"], "over": outcome.result() if outcome else None,
            "lines": [{"cp": l["cp"], "mate": l["mate"], "win": win_percent(l["cp"]),
                       "steps": explain.line_steps(board.fen(), l["pv"], 12)} for l in found],
        }

    def stop_search(self, body):
        self.latest_search = max(self.latest_search, int(body.get("ticket", 0)))
        return {"ok": True}

    def read_moves(self, body):
        """The moves of a pasted game, for stepping through on the analysis board without saving it."""
        try:
            game = analysis.read_pgn(str(body.get("pgn", "")))
        except ValueError:
            raise ValueError("That is neither a position (FEN) nor a game (PGN).") from None
        start = game.board().fen()
        ucis = [m.uci() for m in game.mainline_moves()]
        if not ucis:
            raise ValueError("That is neither a position (FEN) nor a game (PGN).")
        return {"fen": start, "steps": explain.line_steps(start, ucis, len(ucis))}

    def human_moves(self, body):
        """What players around the user's rating tend to play in a position (Maia)."""
        board = chess.Board(body.get("start") or chess.STARTING_FEN)
        history = body.get("history") or []
        if not board.is_valid() or not isinstance(history, list) or len(history) > 600:
            raise ValueError("That is not a legal chess position.")
        for u in history:
            board.push_uci(str(u))
        rating, platform = puzzles.user_rating(self.db), puzzles.user_platform(self.db)
        policy = self.maia.policy(board, human.lichess_rating(rating, platform))
        if policy is None:
            return {"available": self.maia.available(), "rating": rating, "moves": []}
        top = sorted(policy.items(), key=lambda kv: -kv[1])[:5]
        return {"available": True, "rating": rating, "fen": board.fen(),
                "moves": [dict(explain.line_steps(board.fen(), [m.uci()])[0], share=round(100 * p)) for m, p in top if p >= 0.02]}

    def judge(self, body):
        row = analysis.analyse_single(self.engine.get(), body["fen"], body["uci"], 350_000)
        before = body.get("previous")
        if before is not None:
            if not isinstance(before, dict) or not chess.Board(before["fen"]).is_legal(chess.Move.from_uci(before["uci"])):
                raise ValueError("Bad request.")
        e = explain.explain(row, row["color"], before)
        return {"grade": row["grade"], "san": row["san"], "cp": row["eval_after"], "text": format_eval(row["eval_after"]),
                "why": e["why"], "better": e["better"], "best_uci": row["best_uci"], "best_san": row["best_san"],
                "headline": e["headline"], "punish_line": e["punish_line"], "does": e["does"], "idea": e["idea"],
                "reply": e["reply"], "threats": e["threats"]}

    def coach_home(self):
        """The coach's overview for the home page: where you stand and what your latest game says."""
        opening = chat.briefing(self.db)
        latest = None
        game = self.db.one("SELECT * FROM games WHERE status='done' ORDER BY end_time DESC, id DESC LIMIT 1")
        if game:
            told = story.build(game, self.db.query("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (game["id"],)))
            if told:
                moment = max((m for m in told["moments"] if m["mine"] and m["grade"] != "brilliant"),
                             key=lambda m: m["ply"] == (told["lesson"] or {}).get("ply"), default=None)
                latest = {"id": game["id"], "headline": told["headline"], "opponent": game["opp_name"], "when": game["end_time"],
                          "moment": moment, "lesson": told["lesson"], "mistakes": len(told["mistakes"]),
                          "reviewed": self._review(game["id"]) is not None}
        text = [line for line in opening["text"].split("\n") if line not in ("**Where you stand**",) and not line.startswith("Ask me anything")]
        return {"text": "\n".join(text) if self.db.scalar("SELECT 1 FROM games WHERE status='done' LIMIT 1") else None,
                "latest": latest, "questions": opening["follow"], "queue": self._review_queue()}

    def _review_queue(self):
        """How many of the latest games with mistakes are still unreviewed, and which to take next."""
        rows = self.db.query(f"SELECT id, opp_name AS opponent, result, {REVIEWED} AS reviewed FROM games "
                             f"WHERE status='done' AND {HAS_MISTAKE} ORDER BY end_time DESC, id DESC LIMIT {QUEUE}")
        if not rows:
            return None
        left = [r for r in rows if not r["reviewed"]]
        # A lost game usually has the most to teach, so those come first.
        upcoming = next((r for r in left if r["result"] == "loss"), left[0] if left else None)
        return {"left": len(left), "of": len(rows), "next": upcoming}

    # ------------------------------------------------------------ training
    def today_plan(self, force=False):
        with self.plan_lock:
            return plan.today_plan(self.db, force=force)

    def card_overview(self, query):
        stats = cards.stats(self.db, today())
        theme = query.get("theme") or None
        ids = cards.queue(self.db, today(), 200, theme=theme)
        if theme:
            keep = {r["id"] for r in self.db.query("SELECT id FROM cards WHERE theme=?", (theme,))}
            ids = [i for i in ids if i in keep]
        stats["queue"] = ids[:15]
        stats["theme_labels"] = tactics.THEME_LABELS
        return stats

    def add_card(self, body):
        gid, ply = int(body["game_id"]), int(body["ply"])
        row = self.db.one("SELECT m.*, g.user_color FROM moves m JOIN games g ON g.id=m.game_id WHERE m.game_id=? AND m.ply=?", (gid, ply))
        if not row:
            raise ValueError("That move has not been analysed yet.")
        if row["color"] != row["user_color"]:
            raise ValueError("Cards are made from your own moves.")
        if row["uci"] == row["best_uci"]:
            raise ValueError("That was already the best move.")
        row.pop("user_color")
        cards.add_card(self.db, row, manual=True)
        self.db.bump()
        return {"ok": True}

    def delete_card(self, cid):
        self.db.execute("DELETE FROM cards WHERE id=?", (cid,))
        return {"ok": True}

    def answer_card(self, cid, body):
        out = cards.answer(self.db, self.engine.get(), cid, body.get("uci"), hinted=bool(body.get("hinted")))
        card = self.db.one("SELECT game_id, ply FROM cards WHERE id=?", (cid,))
        found = peers.describe(self.db, self.maia, card["game_id"], card["ply"]) if card else None
        out["peers"] = found["text"] if found else None
        return out

    def level_positions(self, body):
        ids = body.get("ids")
        if ids is not None and not isinstance(ids, list):
            raise ValueError("Bad request.")
        return peers.positions(self.db, self.maia, body.get("group") or None,
                               max(1, min(20, int(body.get("count", peers.SET_SIZE)))), ids)

    def room_start(self, body):
        count = body.get("count")
        return room.start(self.db, str(body.get("exercise", "")), None if count is None else int(count), body.get("pattern") or None)

    def room_answer(self, body):
        """An answer the screen has judged itself (the right one came with the position)."""
        seconds, rating = body.get("seconds"), body.get("rating")
        return room.record(self.db, str(body.get("exercise", "")), str(body.get("ref", "")), bool(body.get("correct")),
                           None if seconds is None else float(seconds), body.get("kind"), None if rating is None else int(rating))

    def room_move(self, body):
        """A move that needs the engine to judge it."""
        seconds = body.get("seconds")
        return room.judge(self.db, self.engine.get(), str(body.get("exercise", "")), str(body.get("ref", "")), body.get("uci") or None,
                          None if seconds is None else float(seconds), bool(body.get("hinted")))

    def room_finish(self, body):
        seconds = body.get("seconds")
        return room.finish(self.db, str(body.get("exercise", "")), body.get("score", 0), body.get("total", 0),
                           None if seconds is None else float(seconds), body.get("pattern"))

    def puzzle_overview(self):
        out = puzzles.stats(self.db, today())
        out["labels"] = tactics.THEME_LABELS
        out["you"] = adapt.summary(self.db)
        return out

    def puzzle_set(self, body):
        theme = str(body.get("theme") or "mix")
        count = max(1, min(20, int(body.get("count", 8))))
        return {"ids": puzzles.pick(self.db, theme, count)}

    def bot_overview(self):
        playing = self.db.one("SELECT id FROM bot_games WHERE status='playing' ORDER BY id DESC LIMIT 1")
        return {"levels": bots.levels(self.db), "recent": self.bots.recent(), "playing": playing["id"] if playing else None,
                "think_first": bool(self.db.get("think_first"))}

    def new_bot_game(self, body):
        return self.bots.new(body.get("level", "rival"), body.get("color", "random"), body.get("base", 300),
                             body.get("inc", 3), body.get("fen") or None, body.get("plan_day"),
                             body.get("plan_item"), str(body.get("label", ""))[:80])

    def chat_history(self):
        rows = self.db.query("SELECT * FROM chat ORDER BY id DESC LIMIT 60")[::-1]
        for r in rows:
            r["data"] = json.loads(r["data"] or "{}")
        opening = None if rows else chat.briefing(self.db)
        return {"messages": rows, "suggestions": chat.SUGGESTIONS,
                "briefing": opening and {"role": "coach", "text": opening["text"],
                                         "data": {"actions": opening["actions"], "follow": opening["follow"]}}}

    def ask(self, body):
        text = str(body.get("text", "")).strip()[:500]
        if not text:
            raise ValueError("Type a question first.")
        reply = chat.answer(self.db, text, body.get("context"))
        self.db.insert("chat", {"ts": now(), "role": "you", "text": text, "data": "{}"})
        self.db.insert("chat", {"ts": now(), "role": "coach", "text": reply["text"],
                                "data": json.dumps({k: reply.get(k) for k in ("links", "actions", "follow", "topic")})})
        return self.chat_history()


def routes(app: App):
    return [
        ("GET", r"/api/state", lambda b, q: app.state()),
        ("POST", r"/api/accounts", lambda b, q: app.add_account(b)),
        ("POST", r"/api/accounts/remove", lambda b, q: app.remove_account(b)),
        ("POST", r"/api/sync", lambda b, q: (app.jobs.trigger_sync(), {"ok": True})[1]),
        ("POST", r"/api/settings", lambda b, q: app.save_settings(b)),
        ("POST", r"/api/notices/seen", lambda b, q: (app.db.execute("UPDATE notices SET seen=1"), {"ok": True})[1]),
        ("POST", r"/api/pgn", lambda b, q: app.import_pgn(b)),
        ("GET", r"/api/games", lambda b, q: app.list_games(q)),
        ("GET", r"/api/games/(\d+)", lambda b, q, i: app.game(int(i))),
        ("POST", r"/api/games/(\d+)/delete", lambda b, q, i: app.delete_game(int(i))),
        ("POST", r"/api/games/(\d+)/analyze", lambda b, q, i: app.analyse_again(int(i))),
        ("POST", r"/api/games/(\d+)/accuracy_if", lambda b, q, i: app.accuracy_if(int(i), b)),
        ("POST", r"/api/games/(\d+)/reviewed", lambda b, q, i: app.mark_reviewed(int(i), b)),
        ("POST", r"/api/analysis/retry", lambda b, q: (app.db.execute("UPDATE games SET status='pending', error=NULL WHERE status='error'"), app.jobs.notify(), {"ok": True})[2]),
        ("POST", r"/api/analysis/redo", lambda b, q: (app.db.execute("UPDATE games SET status='pending' WHERE status IN ('done','error')"), app.db.bump(), app.jobs.notify(), {"ok": True})[3]),
        ("POST", r"/api/position", lambda b, q: app.position(b)),
        ("POST", r"/api/search", lambda b, q: app.search(b)),
        ("POST", r"/api/search/stop", lambda b, q: app.stop_search(b)),
        ("POST", r"/api/moves", lambda b, q: app.read_moves(b)),
        ("POST", r"/api/judge", lambda b, q: app.judge(b)),
        ("POST", r"/api/human", lambda b, q: app.human_moves(b)),
        ("GET", r"/api/drills", lambda b, q: drills.overview(app.db)),
        ("GET", r"/api/room", lambda b, q: room.overview(app.db)),
        ("POST", r"/api/room/start", lambda b, q: app.room_start(b)),
        ("POST", r"/api/room/answer", lambda b, q: app.room_answer(b)),
        ("POST", r"/api/room/move", lambda b, q: app.room_move(b)),
        ("POST", r"/api/room/finish", lambda b, q: app.room_finish(b)),
        ("POST", r"/api/drills/rush", lambda b, q: drills.rush(app.db, str(b.get("mode", "")))),
        ("POST", r"/api/drills/check", lambda b, q: drills.check(app.db)),
        ("POST", r"/api/drills/finish", lambda b, q: drills.finish(app.db, str(b.get("kind", "")), b.get("score", 0), b.get("total", 0), b.get("top", 0))),
        ("GET", r"/api/profile", lambda b, q: profile.compute(app.db)),
        ("GET", r"/api/today", lambda b, q: app.today_plan()),
        ("POST", r"/api/today/new", lambda b, q: app.today_plan(force=True)),
        ("GET", r"/api/cards", lambda b, q: app.card_overview(q)),
        ("POST", r"/api/cards/add", lambda b, q: app.add_card(b)),
        ("GET", r"/api/cards/(\d+)", lambda b, q, i: cards.view(app.db, int(i))),
        ("POST", r"/api/cards/(\d+)/answer", lambda b, q, i: app.answer_card(int(i), b)),
        ("GET", r"/api/level", lambda b, q: peers.overview(app.db, app.maia)),
        ("GET", r"/api/level/brief", lambda b, q: peers.brief(app.db)),
        ("POST", r"/api/level/positions", lambda b, q: app.level_positions(b)),
        ("POST", r"/api/level/answer", lambda b, q: peers.answer(app.db, app.engine.get(), app.maia, str(b.get("id", "")),
                                                              b.get("uci"), hinted=bool(b.get("hinted")))),
        ("POST", r"/api/cards/(\d+)/delete", lambda b, q, i: app.delete_card(int(i))),
        ("GET", r"/api/puzzles", lambda b, q: app.puzzle_overview()),
        ("POST", r"/api/puzzles/set", lambda b, q: app.puzzle_set(b)),
        ("GET", r"/api/puzzles/(\d+)", lambda b, q, i: puzzles.view(app.db, int(i))),
        ("POST", r"/api/puzzles/(\d+)/move", lambda b, q, i: puzzles.attempt(app.db, app.engine.get(), int(i), b.get("moves") or [], bool(b.get("giveup")),
                                                                          hinted=bool(b.get("hinted")))),
        ("GET", r"/api/bots", lambda b, q: app.bot_overview()),
        ("POST", r"/api/bots/new", lambda b, q: app.new_bot_game(b)),
        ("GET", r"/api/bots/(\d+)", lambda b, q, i: app.bots.view(int(i))),
        ("POST", r"/api/bots/(\d+)/move", lambda b, q, i: app.bots.move(int(i), str(b.get("uci", "")))),
        ("POST", r"/api/bots/(\d+)/resign", lambda b, q, i: app.bots.resign(int(i))),
        ("POST", r"/api/bots/(\d+)/abort", lambda b, q, i: app.bots.abort(int(i))),
        ("GET", r"/api/bots/(\d+)/review", lambda b, q, i: app.bots.review(int(i))),
        ("GET", r"/api/progress", lambda b, q: progress.report(app.db)),
        ("GET", r"/api/report", lambda b, q: report.build(app.db, q.get("pool"), q.get("days"))),
        ("GET", r"/api/coach", lambda b, q: app.coach_home()),
        ("GET", r"/api/chat", lambda b, q: app.chat_history()),
        ("GET", r"/api/chat/moment/(\d+)/(\d+)", lambda b, q, g, p: chat.moment(app.db, int(g), int(p))),
        ("POST", r"/api/chat", lambda b, q: app.ask(b)),
        ("POST", r"/api/chat/clear", lambda b, q: (app.db.execute("DELETE FROM chat"), app.chat_history())[1]),
    ]


class Router:
    """Turns (method, path, body) from the interface into a (status, data) answer."""

    def __init__(self, app: App):
        self.app = app
        self.table = [(m, re.compile(p + r"$"), f) for m, p, f in routes(app)]

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        url = urlsplit(str(path))
        body = {} if body is None else body
        if not isinstance(body, dict):
            return 400, {"error": "Bad request."}
        if len(str(body.get("pgn", ""))) > MAX_BODY:
            return 413, {"error": "That is too large."}
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        for m, pattern, fn in self.table:
            match = pattern.match(url.path)
            if m == method and match:
                try:
                    return 200, fn(body, query, *match.groups())
                except KeyError as exc:
                    return 404, {"error": str(exc.args[0]) if exc.args else "Not found."}
                except (ValueError, importers.ImportError_, EngineMissing) as exc:
                    return 400, {"error": str(exc)}
                except Exception:
                    log.exception("%s %s", method, url.path)
                    return 500, {"error": "Something went wrong. Details are in coach.log in the data folder."}
        return 404, {"error": "Not found."}
