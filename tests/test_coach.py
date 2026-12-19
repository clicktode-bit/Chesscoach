"""Tests for Chess Coach. No network. Engine tests are skipped if Stockfish is missing."""

import json
import random
import re
import shutil
import tempfile
import unittest
import unittest.mock
from datetime import datetime
from pathlib import Path

import chess

from coach import analysis, bots, cards, chat, human, importers, openings, plan, profile, progress, puzzles, report, tactics, window
from coach.db import DB, day_add, now, today
from coach.engine import Engine, EngineMissing, find_stockfish, move_accuracy, win_percent
from coach.jobs import Jobs
from coach.api import App, Router

SCHOLAR = ('[Event "t"]\n[White "Alice"]\n[Black "Bob"]\n[Result "1-0"]\n[Date "2026.11.30"]\n\n'
           "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0\n")

try:
    STOCKFISH = find_stockfish()
except EngineMissing:
    STOCKFISH = None


def uci(board_fen, move):
    return chess.Board(board_fen), chess.Move.from_uci(move)


class TempDB(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.db = DB(self.dir / "t.db")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def add_game(self, n=1, end=None, status="done", result="loss", platform="chesscom"):
        return self.db.insert("games", {
            "platform": platform, "platform_id": f"{platform}-{n}", "pgn": SCHOLAR, "user_color": "black",
            "result": result, "termination": "checkmate", "time_class": "rapid", "time_control": "600",
            "end_time": end or now(), "opening": "King's Pawn Game", "opp_name": "Alice", "status": status,
            "user_rating": 900, "user_accuracy": 60.0, "opp_accuracy": 90.0, "weight": 1.0, "ply_count": 7})

    def add_move(self, game, ply, **over):
        row = {"game_id": game, "ply": ply, "color": "black" if ply % 2 else "white", "is_user": ply % 2,
               "move_number": ply // 2 + 1, "fen": chess.STARTING_FEN, "uci": "e2e4", "san": "e4",
               "best_uci": "d2d4", "best_san": "d4", "eval_before": 0, "eval_after": 0, "win_before": 50,
               "win_after": 50, "loss": 0, "cp_loss": 0, "accuracy": 100, "grade": "best", "phase": "middlegame",
               "mistake_type": None, "motifs": "[]", "details": "{}", "pv": "[]", "refutation": "[]", "gap": 0,
               "clock": None, "time_spent": None, "time_pressure": 0, "piece": "pawn"}
        row.update(over)
        self.db.insert("moves", row)


class TacticsTests(unittest.TestCase):
    def test_see_counts_the_whole_exchange(self):
        board, move = uci("4k3/8/2p5/3p4/8/8/3Q4/4K3 w - - 0 1", "d2d5")
        self.assertEqual(tactics.see(board, move), 1 - 9)

    def test_knight_fork(self):
        board, move = uci("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7")
        self.assertEqual(len(tactics.fork_targets(board, move)), 2)

    def test_attacked_forker_is_not_a_fork(self):
        board, move = uci("r2qk3/8/8/3N4/8/8/8/4K3 w - - 0 1", "d5c7")
        self.assertEqual(tactics.fork_targets(board, move), [])

    def test_pin(self):
        board, move = uci("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "f1b5")
        self.assertEqual(tactics.pin_or_skewer(board, move)[0], "pin")

    def test_hung_piece_motif(self):
        board = chess.Board("4k3/8/4p3/8/8/2N5/8/4K3 w - - 0 1")
        tags, details = tactics.mistake_motifs(board, chess.Move.from_uci("c3d5"), chess.Move.from_uci("c3e4"),
                                               ["c3e4"], ["e6d5"], None, None)
        self.assertIn("hung_piece", tags)
        self.assertEqual(details["lost_piece"], "knight")

    def test_win_percent(self):
        self.assertAlmostEqual(win_percent(0), 50)
        self.assertEqual(win_percent(9999), 100)
        self.assertLess(win_percent(-300), 30)


class SacrificeTests(unittest.TestCase):
    def given_up(self, fen, move):
        return tactics.sacrifice(*uci(fen, move))

    def test_greek_gift(self):
        self.assertEqual(self.given_up("r1bq1rk1/pppn1ppp/4p3/3pP3/3P4/3B1N2/PPP2PPP/R2QK2R w KQ - 0 1", "d3h7"), 2)

    def test_queen_put_where_it_can_be_taken(self):
        self.assertEqual(self.given_up("6k1/5ppp/8/8/8/5Q2/5PPP/3R2K1 w - - 0 1", "f3f6"), 9)

    def test_exchange_sacrifice(self):
        self.assertEqual(self.given_up("2r1k3/pp3ppp/8/8/8/2N5/PPP2PPP/4K3 b - - 0 1", "c8c3"), 2)

    def test_knight_for_two_pawns_is_a_piece_sacrifice(self):
        # Morphy's 10.Nxb5 in the Opera game: cxb5 Bxb5+ leaves White two pawns for the knight.
        self.assertEqual(self.given_up("rn2kb1r/p3qppp/2p2n2/1p2p1B1/2B1P3/1QN5/PPP2PPP/R3K2R w KQkq - 0 10", "c3b5"), 2)

    def test_even_trade_is_not_a_sacrifice(self):
        self.assertEqual(self.given_up("4k3/8/2p5/3q4/8/8/3Q4/4K3 w - - 0 1", "d2d5"), 0)

    def test_piece_that_is_lost_anyway_is_not_a_sacrifice(self):
        self.assertEqual(self.given_up("N7/1k6/8/p7/8/8/8/6K1 w - - 0 1", "a8c7"), 0)

    def test_leaving_another_piece_to_be_taken(self):
        # The knight on d5 can step back, but a bishop move ignores the pawn that attacks it.
        self.assertEqual(self.given_up("4k3/8/4p3/3N4/8/8/8/2B1K3 w - - 0 1", "c1f4"), 3)

    def test_when_it_counts_as_brilliant(self):
        board, move = uci("r1bq1rk1/pppn1ppp/4p3/3pP3/3P4/3B1N2/PPP2PPP/R2QK2R w KQ - 0 1", "d3h7")
        good = (board, move, True, 0.0, 70.0, 70.0, 10.0)
        self.assertTrue(analysis.is_brilliant(*good))
        self.assertTrue(analysis.is_brilliant(board, move, False, 1.5, 70.0, 68.5, 10.0))
        self.assertFalse(analysis.is_brilliant(board, move, False, 6.0, 70.0, 64.0, 10.0))  # not good enough
        self.assertFalse(analysis.is_brilliant(board, move, True, 0.0, 20.0, 20.0, 10.0))  # still lost
        self.assertFalse(analysis.is_brilliant(board, move, True, 0.0, 99.9, 99.9, 0.5))  # already won
        self.assertTrue(analysis.is_brilliant(board, move, True, 0.0, 99.9, 99.9, 20.0))  # the only way to win

    def test_an_offer_is_praised_only_when_it_is_new(self):
        board, move = uci("4k3/8/4p3/3N4/8/8/8/2B1K3 w - - 0 1", "c1f4")
        attacked_already = chess.Board("4k3/8/4p3/3N4/8/8/8/2B1K3 b - - 0 1")
        attacked_just_now = chess.Board("4k3/4p3/8/3N4/8/8/8/2B1K3 b - - 0 1")
        facts = (board, move, True, 0.0, 70.0, 70.0, 5.0)
        self.assertFalse(analysis.is_brilliant(*facts, attacked_already))
        self.assertTrue(analysis.is_brilliant(*facts, attacked_just_now))

    def test_a_trapped_raider_grabbing_a_pawn_is_not_praised(self):
        # The knight that took on a8 has nowhere safe to go and sells itself on b6.
        board, move = uci("N1bk2nr/p2p2pp/1pn3p1/4p3/1bB1P3/8/PPPP1PPP/R1B1K1NR w KQ - 0 9", "a8b6")
        self.assertTrue(tactics.trapped_grab(board, move))
        self.assertFalse(analysis.is_brilliant(board, move, False, 0.1, 93.0, 93.0, 0.1))
        # A knight that could have stepped back is making a real offer.
        board, move = uci("r1bqkb1r/3pnppp/p3p3/1p6/4PB2/1PN2N2/1P3PPP/R2Q1RK1 w kq - 1 11", "c3b5")
        self.assertFalse(tactics.trapped_grab(board, move))
        self.assertTrue(analysis.is_brilliant(board, move, True, 0.0, 93.0, 93.0, 17.0))

    def test_giving_a_rook_to_reach_bare_kings_is_not_a_sacrifice(self):
        board, move = uci("8/1PK5/8/8/8/4k3/8/1r6 b - - 2 52", "b1b7")
        self.assertTrue(tactics.forces_dead_draw(board, move))
        self.assertFalse(analysis.is_brilliant(board, move, True, 0.0, 50.0, 50.0, 0.0))


class WorkerTests(unittest.TestCase):
    def test_half_the_cores_up_to_six_and_never_none(self):
        from coach.engine import default_workers
        for cores, expected in ((None, 2), (1, 1), (2, 1), (4, 2), (8, 4), (16, 6), (64, 6)):
            with unittest.mock.patch("os.cpu_count", return_value=cores):
                self.assertEqual(default_workers(), expected, cores)


class RegradeTests(TempDB):
    def test_stored_games_follow_the_new_rules_once(self):
        gid = self.add_game()
        self.db.update("games", "id", gid, {"summary": json.dumps(
            {"white": {"accuracy": 90, "acpl": 10, "counts": {"best": 1}},
             "black": {"accuracy": 80, "acpl": 20, "counts": {"brilliant": 1}}})})
        self.add_move(gid, 0, color="white", fen="r1bq1rk1/pppn1ppp/4p3/3pP3/3P4/3B1N2/PPP2PPP/R2QK2R w KQ - 0 1",
                      uci="d3h7", best_uci="d3h7", win_before=72, win_after=72, gap=9)
        self.add_move(gid, 1, color="black", fen=chess.STARTING_FEN.replace(" w ", " b "), uci="e7e5",
                      best_uci="e7e5", grade="brilliant")  # gives nothing up
        self.assertEqual(analysis.regrade(self.db), 2)
        grades = [m["grade"] for m in self.db.query("SELECT grade FROM moves ORDER BY ply")]
        self.assertEqual(grades, ["brilliant", "best"])
        summary = json.loads(self.db.one("SELECT summary FROM games")["summary"])
        self.assertEqual(summary["white"]["counts"], {"brilliant": 1})
        self.assertEqual(summary["black"], {"accuracy": 100.0, "acpl": 20, "counts": {"best": 1}})
        self.assertEqual(analysis.regrade(self.db), 0)

    def test_stored_inaccuracies_become_mistakes_or_misses_at_seven_points(self):
        gid = self.add_game()
        self.db.update("games", "id", gid, {"summary": json.dumps({"white": {}, "black": {}})})
        for ply, loss, grade in ((0, 8.0, "inaccuracy"), (1, 12.0, "mistake"), (2, 8.0, "inaccuracy"), (3, 6.0, "inaccuracy")):
            self.add_move(gid, ply, loss=loss, grade=grade, uci="e2e4", best_uci="d2d4")
        self.db.set("grading", 5)
        analysis.regrade(self.db)
        grades = [m["grade"] for m in self.db.query("SELECT grade FROM moves ORDER BY ply")]
        # ply 0 follows no error; ply 2 follows the opponent's 12-point one and lets it go
        self.assertEqual(grades, ["mistake", "mistake", "miss", "inaccuracy"])
        self.assertEqual(json.loads(self.db.one("SELECT summary FROM games")["summary"])["white"]["counts"],
                         {"mistake": 1, "miss": 1})

    def test_stored_accuracy_follows_the_current_curve(self):
        gid = self.add_game()  # the user plays black
        for ply in range(6):
            self.add_move(gid, ply, accuracy=10, loss=0.0 if ply != 3 else 10.0, grade="best" if ply != 3 else "mistake",
                          fen=chess.STARTING_FEN, uci="e2e4", best_uci="e2e4" if ply != 3 else "d2d4")
        self.db.update("games", "id", gid, {"summary": json.dumps({"white": {"accuracy": 1}, "black": {"accuracy": 1}})})
        self.db.set("grading", 3)
        version = self.db.version
        analysis.regrade(self.db)
        self.assertGreater(self.db.version, version)  # reports cached on the version must be rebuilt
        accs = [m["accuracy"] for m in self.db.query("SELECT accuracy FROM moves ORDER BY ply")]
        self.assertEqual(accs, [100.0, 100.0, 100.0, round(move_accuracy(10.0), 2), 100.0, 100.0])
        game = self.db.one("SELECT user_accuracy, opp_accuracy, summary FROM games")
        self.assertEqual(game["opp_accuracy"], 100.0)
        self.assertLess(game["user_accuracy"], 100.0)
        self.assertEqual(json.loads(game["summary"])["black"]["accuracy"], game["user_accuracy"])


class ImportTests(TempDB):
    def raw(self):
        return {"rules": "chess", "pgn": SCHOLAR, "url": "https://www.chess.com/game/live/1", "end_time": 1700000000,
                "time_class": "rapid", "time_control": "600", "rated": True,
                "white": {"username": "Alice", "result": "win", "rating": 900},
                "black": {"username": "Bob", "result": "checkmated", "rating": 880}}

    def test_chesscom_game(self):
        g = importers.chesscom_game(self.raw(), "bob")
        self.assertEqual((g["user_color"], g["result"], g["termination"]), ("black", "loss", "checkmate"))
        self.assertIsNone(importers.chesscom_game(dict(self.raw(), rules="chess960"), "bob"))

    def test_lichess_game(self):
        raw = {"id": "abc", "variant": "standard", "pgn": SCHOLAR, "speed": "blitz", "status": "mate", "winner": "white",
               "lastMoveAt": 1700000000000, "clock": {"initial": 180, "increment": 2},
               "players": {"white": {"user": {"id": "alice", "name": "Alice"}}, "black": {"user": {"id": "bob", "name": "Bob"}}}}
        g = importers.lichess_game(raw, "Alice")
        self.assertEqual((g["result"], g["time_control"], g["end_time"]), ("win", "180+2", 1700000000))

    def test_a_429_waits_a_full_minute_on_lichess_and_less_on_chesscom(self):
        class Session:
            def __init__(self):
                self.answers = [429, 200]

            def get(self, url, **_):
                return type("R", (), {"status_code": self.answers.pop(0)})()

        for url, wait in (("https://lichess.org/api/user/x", 60), ("https://api.chess.com/pub/player/x", 20)):
            with unittest.mock.patch("coach.importers.time.sleep") as sleep:
                importers._get(Session(), url)
            sleep.assert_called_once_with(wait)

    def test_store_never_duplicates(self):
        g = importers.chesscom_game(self.raw(), "bob")
        self.assertEqual(importers.store_games(self.db, [g]), 1)
        self.assertEqual(importers.store_games(self.db, [g]), 0)

    def test_games_are_kept_when_a_download_is_cut_off(self):
        first = self.raw()

        class Reply:
            status_code = 200

            def __init__(self, data):
                self.data = data

            def json(self):
                return self.data

        class Session:
            def get(self, url, **kwargs):
                if url.endswith("archives"):
                    base = "https://api.chess.com/pub/player/bob/games/"
                    return Reply({"archives": [base + "2023/10", base + "2023/11"]})
                if url.endswith("2023/11"):
                    return Reply({"games": [first]})
                raise importers.ImportError_("connection lost")

        self.db.insert("accounts", {"platform": "chesscom", "username": "bob", "linked_at": now()})
        account = self.db.one("SELECT * FROM accounts")
        woken = []
        with self.assertRaises(importers.ImportError_):
            importers.sync_account(self.db, account, session=Session(), on_new=lambda: woken.append(1))
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM games"), 1)
        self.assertEqual(self.db.scalar("SELECT backfilled FROM accounts"), 0)  # fetched again next time
        self.assertEqual(woken, [1])

    def test_pgn_paste(self):
        games = importers.parse_pgn_text(SCHOLAR, "auto", {"bob"})
        self.assertEqual((games[0]["user_color"], games[0]["result"]), ("black", "loss"))
        with self.assertRaises(importers.ImportError_):
            importers.parse_pgn_text(SCHOLAR, "auto", set())

    def test_username_is_validated(self):
        with self.assertRaises(importers.ImportError_):
            importers.verify_user("chesscom", "../../etc")

    def test_openings(self):
        self.assertEqual(openings.family("Caro Kann Defense Exchange Variation"), "Caro-Kann Defense")
        self.assertEqual(openings.clean_chesscom("https://www.chess.com/openings/Sicilian-Defense-Closed-2...Nc6-3.g3"), "Sicilian Defense Closed")
        self.assertEqual(openings.name_for([chess.Move.from_uci(u) for u in ("e2e4", "c7c5")]), "Sicilian Defense")


class CardTests(TempDB):
    def card(self):
        gid = self.add_game()
        self.add_move(gid, 1, grade="blunder", loss=40)
        cards.create_from_game(self.db, gid)
        return self.db.one("SELECT * FROM cards")

    def test_blunders_become_cards_once(self):
        c = self.card()
        cards.create_from_game(self.db, c["game_id"])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM cards"), 1)

    def test_retires_after_three_separate_days(self):
        c = self.card()
        day = today()
        for expected_gap in cards.INTERVALS:
            fields = cards.schedule(c, True, day)
            self.assertEqual(fields["due"], day_add(day, expected_gap))
            c.update(fields)
            day = fields["due"]
        self.assertTrue(c["retired_on"])

    def test_miss_returns_tomorrow(self):
        c = self.card()
        self.assertEqual(cards.schedule(c, False, "2026-01-01")["due"], "2026-01-02")

    def test_best_move_answers_without_an_engine(self):
        c = self.card()
        result = cards.answer(self.db, None, c["id"], c["best_uci"])
        self.assertTrue(result["correct"])
        again = cards.answer(self.db, None, c["id"], None)
        self.assertFalse(again["counted"])
        self.assertEqual(self.db.one("SELECT * FROM cards")["due"], day_add(today(), 3))


class PlanTests(TempDB):
    def populate(self, games=6):
        for n in range(games):
            gid = self.add_game(n, end=now() - n * 86400)
            for ply in range(40):
                bad = ply % 2 == 1 and ply % 8 == 1
                self.add_move(gid, ply, loss=30 if bad else 0, grade="blunder" if bad else "best",
                              mistake_type="tactical" if bad else None, motifs='["hung_piece"]' if bad else "[]",
                              details='{"lost_piece": "knight"}' if bad else "{}")
            cards.create_from_game(self.db, gid)
        self.db.bump()

    def test_every_budget_adds_up(self):
        for budget, minutes in plan.BUDGETS.items():
            self.assertEqual(sum(minutes), budget)

    def test_plan_targets_the_weakest_area(self):
        self.populate()
        p = plan.today_plan(self.db, online=False)
        self.assertEqual(p["focus"]["area"], "tactics")
        self.assertEqual(p["minutes"], 15)
        self.assertEqual(p["items"][0]["kind"], "cards")
        self.assertIn("knights", profile.compute(self.db)["fingerprint"][0]["title"])

    def test_unfinished_work_carries_over_only_once(self):
        self.populate()
        first, second, third = (plan.today_plan(self.db, day_add(today(), n), online=False) for n in range(3))
        self.assertFalse(first["items"][0].get("carried"))
        self.assertTrue(second["items"][0].get("carried"))
        self.assertFalse(third["items"][0].get("carried"))
        self.assertEqual(third["minutes"], 15)

    def test_method_changes_when_nothing_improves(self):
        self.populate()
        start = day_add(today(), -30)
        self.db.insert("focus_periods", {"area": "tactics", "strategy": "standard", "started": start, "baseline": 1.0})
        focus = plan.current_focus(self.db, profile.compute(self.db), today())
        self.assertEqual(focus["strategy"], "intensive")
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM notices"), 1)

    def test_empty_database(self):
        p = plan.today_plan(self.db, online=False)
        self.assertTrue(p["focus"]["provisional"])
        self.assertEqual(p["items"][-1]["kind"], "game")
        self.assertEqual(progress.weekly(self.db)["games"]["games"], 0)
        self.assertIn("any analysed games", chat.answer(self.db, "what should I work on?")["text"])


@unittest.skipUnless(STOCKFISH, "Stockfish not available")
class EngineTests(TempDB):
    @classmethod
    def setUpClass(cls):
        cls.engine = Engine(STOCKFISH, 16)

    @classmethod
    def tearDownClass(cls):
        cls.engine.close()

    def test_full_pipeline_on_a_known_blunder(self):
        importers.store_games(self.db, importers.parse_pgn_text(SCHOLAR, "black", set()))
        jobs = Jobs(self.db)
        jobs.process(0, self.db.one("SELECT * FROM games"), self.engine)
        game = self.db.one("SELECT * FROM games")
        self.assertEqual(game["status"], "done", game["error"])
        move = self.db.one("SELECT * FROM moves WHERE san='Nf6'")
        self.assertEqual(move["grade"], "blunder")
        self.assertIn("allowed_mate", move["motifs"])
        self.assertEqual(move["mistake_type"], "tactical")
        card = self.db.one("SELECT * FROM cards")
        wrong = cards.answer(self.db, self.engine, card["id"], card["played_uci"])
        self.assertFalse(wrong["correct"])
        self.assertTrue(wrong["best_line"])
        self.assertIn("forced mate", chat.answer(self.db, "explain move 3", {"game_id": game["id"]})["text"])

    def test_bot_plays_and_game_is_stored(self):
        manager = bots.BotManager(self.db, self.engine)
        for level in ("rookie", "boss"):
            game = manager.new(level, "white", 60, 1)
            for _ in range(5):
                if game["status"] != "playing":
                    break
                game = manager.move(game["id"], game["legal"][0])
            game = manager.resign(game["id"])
            self.assertEqual(game["status"], "finished")
            self.assertTrue(game["game_id"])
        self.assertEqual(self.db.scalar("SELECT weight FROM games LIMIT 1"), bots.SPARRING_WEIGHT)

    def test_bot_takes_a_free_mate_and_recaptures(self):
        board = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 30")
        self.assertEqual(human.choose_move(self.engine, board, 2800, rng=random.Random(1)).uci(), "d1d8")
        board = chess.Board("4k3/8/8/3q4/8/8/3Q4/4K3 b - - 0 30")
        board.push_uci("d5d2")
        for seed in range(5):
            self.assertEqual(human.choose_move(self.engine, board, 2800, rng=random.Random(seed)).uci(), "e1d2")

    def test_analysis_board_search(self):
        found = self.engine.search(chess.Board(), 3, 10, 10.0, lambda: False)
        self.assertEqual(len(found), 3)
        self.assertTrue(all(line["pv"] for line in found))
        self.assertIsNone(self.engine.search(chess.Board(), 1, 30, 10.0, lambda: True))

    def test_illegal_bot_move_is_rejected(self):
        manager = bots.BotManager(self.db, self.engine)
        game = manager.new("casual", "white", 0, 0)
        with self.assertRaises(ValueError):
            manager.move(game["id"], "e2e5")

    def test_puzzle_attempts(self):
        pid = self.db.insert("puzzles", {"source": "lichess", "fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
                                         "solution": '["d1d8"]', "theme": "mate", "themes": '["mate"]'})
        wrong = puzzles.attempt(self.db, self.engine, pid, ["g1f1"])
        self.assertEqual(wrong["status"], "wrong")
        right = puzzles.attempt(self.db, self.engine, pid, ["d1d8"])
        self.assertEqual(right["status"], "solved")
        self.assertFalse(right["counted"])  # the first try of the day is what counts


class ReportTests(TempDB):
    def play(self, count, result="win"):
        for n in range(count):
            gid = self.add_game(n, end=now() - (count - n) * 3600, result=result)
            self.db.execute("UPDATE games SET opp_rating=1000, user_rating=? WHERE id=?", (900 + n, gid))
            for ply in range(20):
                self.add_move(gid, ply)

    def test_empty_report(self):
        r = report.build(self.db)
        self.assertEqual((r["games"], r["pool"], r["rating"]), (0, "all", None))
        json.dumps(r)

    def test_numbers_add_up(self):
        self.play(10)
        r = report.build(self.db)
        self.assertEqual(r["pool"], "chesscom:rapid")
        self.assertEqual((r["record"]["win"], r["record"]["win_rate"], r["streak"]), (10, 100, 10))
        self.assertEqual((r["rating"]["now"], r["rating"]["delta"]), (909, 9))
        self.assertEqual(r["estimate"]["now"], 1400)  # won every game against 1000
        self.assertEqual([s["id"] for s in r["skills"]],
                         ["blunders", "tactics", "openings", "conversion", "defence", "endgames", "clock"])
        self.assertEqual(sum(d["games"] for d in r["activity"]["days"]), 10)
        json.dumps(r)

    def test_estimate_waits_for_enough_games(self):
        self.play(3, "loss")
        r = report.build(self.db)
        self.assertIsNone(r["estimate"]["now"])
        self.assertEqual(r["estimate"]["need"], report.MIN_FORM - 3)

    def test_week_and_streak(self):
        monday = "2026-11-30"
        for day in (monday, day_add(monday, 1)):
            noon = int(datetime.fromisoformat(day + "T12:00:00").timestamp())
            self.db.insert("bot_games", {"ts": noon, "status": "finished", "game_id": 1})
        week = plan.week(self.db, day_add(monday, 2))
        self.assertEqual(week["streak"], 2)  # today has not been trained yet, and does not break it
        self.assertEqual([d["trained"] for d in week["days"]], [True, True] + [False] * 5)
        self.assertEqual(plan.week(self.db, day_add(monday, 4))["streak"], 0)


class BotStrengthTests(unittest.TestCase):
    def test_stronger_bots_err_less(self):
        previous = 0
        for rating in (400, 900, 1300, 1700, 2300, 2800):
            shares = human.table_profile(rating)
            self.assertAlmostEqual(sum(shares), 100, delta=1)
            self.assertGreater(shares[0], previous)
            previous = shares[0]

    def test_openings_offer_known_moves(self):
        first = openings.continuations(chess.Board())
        self.assertGreater(first[chess.Move.from_uci("e2e4")], first[chess.Move.from_uci("g2g3")])
        self.assertNotIn(chess.Move.from_uci("h2h4"), first)
        self.assertEqual(openings.continuations(chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")), {})


class PhaseTests(unittest.TestCase):
    def test_phases(self):
        self.assertEqual(analysis.phase_of(chess.Board()), "opening")
        self.assertEqual(analysis.phase_of(chess.Board("4k3/8/8/8/8/8/4P3/4K2R w - - 0 40")), "endgame")


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.app = App(cls.dir)
        cls.router = Router(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.app.close()
        cls.app.db.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_every_page_gets_its_data(self):
        for path in ("/api/state", "/api/today", "/api/profile", "/api/progress", "/api/cards", "/api/puzzles",
                     "/api/bots", "/api/chat", "/api/games?result=win&q=sicilian", "/api/report", "/api/report?pool=all&days=30"):
            status, data = self.router.call("GET", path)
            self.assertEqual(status, 200, path)
            json.dumps(data)  # the window can only receive plain data

    def test_pasted_moves_are_read_for_the_analysis_board(self):
        status, data = self.router.call("POST", "/api/moves", {"pgn": "1. e4 e5 2. Nf3"})
        self.assertEqual((status, [s["san"] for s in data["steps"]]), (200, ["e4", "e5", "Nf3"]))
        self.assertEqual(self.router.call("POST", "/api/moves", {"pgn": "hello"})[0], 400)
        self.assertEqual(self.router.call("POST", "/api/settings", {"board": "pink"})[0], 400)
        self.assertEqual(self.router.call("POST", "/api/settings", {"board": "green", "depth": 18})[0], 200)

    def test_bad_input_gets_a_clear_error(self):
        status, data = self.router.call("POST", "/api/settings", {"budget": 99})
        self.assertEqual(status, 400)
        self.assertIn("budget", data["error"])
        self.assertEqual(self.router.call("GET", "/api/games/999")[0], 404)
        self.assertEqual(self.router.call("GET", "/api/nothing")[0], 404)
        self.assertEqual(self.router.call("POST", "/api/settings", "text")[0], 400)

    def test_the_page_loads_from_disk_alone(self):
        page = window.PAGE.read_text(encoding="utf-8")
        for name in re.findall(r'(?:src|href)="([^"#]+)"', page):
            self.assertTrue((window.PAGE.parent / name).is_file(), name)
        for source in window.PAGE.parent.rglob("*.js"):
            text = source.read_text(encoding="utf-8")
            self.assertNotIn("fetch(", text, source.name)
            self.assertNotRegex(text, r'["`]/piece', source.name)
        for colour in "wb":
            for piece in "PNBRQK":
                self.assertTrue((window.PAGE.parent / "pieces" / f"{colour}{piece}.svg").is_file())

    def test_only_the_call_method_is_exposed_to_the_page(self):
        bridge = window.Bridge(self.router)
        self.assertEqual([n for n in dir(bridge) if not n.startswith("_")], ["call"])
        self.assertEqual(bridge.call("GET", "/api/state")["status"], 200)

if __name__ == "__main__":
    unittest.main()
