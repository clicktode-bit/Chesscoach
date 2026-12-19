"""Tests for the offline puzzles, the drills, opening names and the human-like engine. No network."""

import random
import re
from pathlib import Path
import unittest

import chess

from coach import adapt, bots, cards, drills, human, maia, openings, pack, puzzles
from coach.api import App, Router
from coach.db import now, today
from tests.test_coach import TempDB

MIDGAME = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 {}"
CASTLE = "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"


class PackTests(unittest.TestCase):
    def test_pack_is_there_and_solvable(self):
        self.assertGreater(pack.size(), 30000)
        found = pack.sample(60, 1300, rng=random.Random(1))
        self.assertEqual(len(found), 60)
        for item in found:
            p = item["puzzle"]
            self.assertLess(abs(p["rating"] - 1300), 80)
            board = chess.Board(p["fen"])
            for move in p["solution"]:
                board.push_uci(move)  # raises if a stored solution is not legal

    def test_used_puzzles_are_not_offered_again(self):
        first = pack.sample(20, 900, rng=random.Random(2))
        used = {i["puzzle"]["id"] for i in first}
        again = pack.sample(20, 900, exclude=used, rng=random.Random(2))
        self.assertFalse(used & {i["puzzle"]["id"] for i in again})


class PackPuzzleTests(TempDB):
    def test_a_puzzle_set_works_offline(self):
        ids = puzzles.pick(self.db, "mix", 5, online=False)
        self.assertEqual(len(ids), 5)
        self.assertGreater(puzzles.stats(self.db, today())["pack"], 30000)


class DrillTests(TempDB):
    def test_rush_gets_harder_and_carries_the_legal_moves(self):
        run = drills.rush(self.db, "streak", rng=random.Random(3))
        self.assertEqual(run["strikes"], 1)
        ratings = [p["rating"] for p in run["puzzles"]]
        self.assertGreater(len(ratings), 40)
        self.assertGreater(ratings[-1], ratings[0] + 800)
        self.assertEqual(len({p["id"] for p in run["puzzles"]}), len(ratings))
        for p in run["puzzles"]:
            for step in p["steps"]:
                self.assertIn(step["move"], step["legal"])
        with self.assertRaises(ValueError):
            drills.rush(self.db, "nonsense")

    def test_results_are_kept(self):
        self.assertEqual(drills.finish(self.db, "streak", 4, 5), {"best": 4, "record": False})
        self.assertEqual(drills.finish(self.db, "streak", 9, 10), {"best": 9, "record": True})
        self.assertEqual(drills.finish(self.db, "streak", 50, 3)["best"], 9)  # a score cannot beat its total
        with self.assertRaises(ValueError):
            drills.finish(self.db, "other", 1, 1)

    def test_safe_or_blunder_mixes_both_kinds(self):
        self.assertEqual(drills.check(self.db)["questions"], [])
        for n in range(8):
            gid = self.add_game(n)
            for k, (loss, grade) in enumerate(((30, "blunder"), (0, "best"), (0.4, "excellent"))):
                self.add_move(gid, 20 + 2 * k, move_number=11 + k, fen=chess.STARTING_FEN.replace("0 1", f"0 {n * 3 + k + 6}"),
                              loss=loss, grade=grade, refutation='["e7e5"]',
                              motifs='["hung_piece"]' if loss > 20 else "[]",
                              details='{"lost_piece": "knight"}' if loss > 20 else "{}")
        questions = drills.check(self.db, rng=random.Random(4))["questions"]
        self.assertGreaterEqual(len(questions), 6)
        self.assertEqual({q["answer"] for q in questions}, {"safe", "blunder"})

    def test_a_thrown_win_can_be_played_again(self):
        gid = self.add_game(result="loss")
        fen = MIDGAME.format(15)
        self.add_move(gid, 29, move_number=15, fen=fen, win_before=92, eval_before=-600)
        found = drills.scenarios(self.db)
        self.assertEqual([s["fen"] for s in found["convert"]], [fen])
        self.assertFalse(found["convert"][0]["solved"])
        self.db.insert("bot_games", {"ts": 1, "level": "rival", "elo": 900, "user_color": "black", "start_fen": fen,
                                     "status": "finished", "result": "win"})
        self.assertTrue(drills.scenarios(self.db)["convert"][0]["solved"])

    def test_repeated_opening_mistakes_come_first(self):
        for n in range(3):
            gid = self.add_game(n)
            self.add_move(gid, 5, move_number=3, fen=MIDGAME.format(3), loss=12, grade="mistake", san="f6")
        gid = self.add_game(9)
        self.add_move(gid, 7, move_number=4, fen=MIDGAME.format(4).replace("2n5", "5n2"), loss=15, grade="mistake")
        spots = drills.opening_spots(self.db)
        self.assertEqual((spots[0]["times"], spots[0]["played"], spots[0]["card"]), (3, "f6", False))


class AdaptTests(TempDB):
    def solve(self, theme, correct, difficulty, n):
        pid = self.db.insert("puzzles", {"source": "lichess", "fen": f"6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 {n}",
                                         "solution": '["d1d8"]', "theme": theme, "themes": f'["{theme}"]', "difficulty": difficulty})
        self.db.insert("puzzle_attempts", {"puzzle_id": pid, "ts": n, "day": "2026-01-01", "correct": correct, "theme": theme})

    def test_rating_starts_from_performance_and_follows_results(self):
        for n in range(10):
            self.add_game(n, result="win")  # beating 900s... every time
        self.db.execute("UPDATE games SET opp_rating=900")
        current, played, _ = adapt.performance(self.db)
        self.assertEqual((current, played), (900, 1300))
        start = adapt.rating(self.db)
        self.assertEqual(start, 900 + 250 + 300)  # performance counts, but only so far from the rating
        for n in range(1, 9):
            self.solve("fork", 1, start + 100, n)
        higher = adapt.rating(self.db)
        self.assertGreater(higher, start + 60)
        for n in range(9, 30):
            self.solve("pin", 0, higher - 100, n)
        self.assertLess(adapt.rating(self.db), start)

    def test_puzzles_from_your_games_move_the_rating_evenly(self):
        start = adapt.rating(self.db)
        for n, correct in enumerate((1, 0, 1, 1), 1):
            pid = self.db.insert("puzzles", {"source": "own", "fen": f"6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 {n}",
                                             "solution": '["d1d8"]', "theme": "mate", "themes": '["mate"]', "difficulty": 900})
            self.db.insert("puzzle_attempts", {"puzzle_id": pid, "ts": n, "day": "2026-01-01", "correct": correct, "theme": "mate"})
        self.assertEqual(adapt.rating(self.db), start + 40)  # three solved, one missed, 20 points each way

    def test_a_tactics_set_mixes_your_weak_patterns(self):
        gid = self.add_game()
        for ply in range(1, 31, 2):
            motif = "hung_piece" if ply % 4 == 1 else "allowed_fork"
            self.add_move(gid, ply, loss=30, grade="blunder", motifs=f'["{motif}"]')
        ids = puzzles.pick(self.db, "tactics", 6, online=False)
        marks = ",".join("?" * len(ids))
        themes = [r["theme"] for r in self.db.query(f"SELECT theme FROM puzzles WHERE id IN ({marks})", ids)]
        self.assertEqual(len(themes), 6)
        self.assertTrue(set(themes) <= set(adapt.TACTICAL), themes)
        self.assertGreaterEqual(min(themes.count("hanging"), themes.count("fork")), 1, themes)
        self.assertLessEqual(max(themes.count(t) for t in themes), 3, themes)

    def test_a_card_solved_with_a_hint_comes_back_and_keeps_its_progress(self):
        gid = self.add_game()
        cid = self.db.insert("cards", {"game_id": gid, "ply": 1, "fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
                                       "played_uci": "g1f1", "best_uci": "d1d8", "theme": "mate", "phase": "endgame",
                                       "loss": 40.0, "created_at": 1, "due": "2026-01-01", "stage": 1,
                                       "success_days": '["2025-12-30"]'})
        out = cards.answer(self.db, None, cid, "d1d8", day="2026-01-01", hinted=True)
        self.assertEqual((out["correct"], out["hinted"], out["success_days"], out["due"]), (True, True, 1, "2026-01-02"))
        out = cards.answer(self.db, None, cid, "d1d8", day="2026-01-02")
        self.assertEqual((out["hinted"], out["success_days"]), (False, 2))

    def test_a_hinted_solve_does_not_raise_the_rating(self):
        pid = self.db.insert("puzzles", {"source": "lichess", "fen": "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1",
                                         "solution": '["d1d8"]', "theme": "mate", "themes": '["mate"]', "difficulty": 1200})
        start = adapt.rating(self.db)
        done = puzzles.attempt(self.db, None, pid, ["d1d8"], hinted=True)
        self.assertEqual(done["status"], "solved")
        self.assertLess(adapt.rating(self.db), start)

    def test_one_game_in_another_time_control_does_not_move_your_level(self):
        for n in range(12):
            self.add_game(n, result="draw")
        last = self.add_game(99, result="win")
        self.db.execute("UPDATE games SET opp_rating=900, user_rating=900, platform='chesscom', time_class='blitz'")
        self.db.execute("UPDATE games SET time_class='rapid', user_rating=1900, opp_rating=1900, end_time="
                        "(SELECT MAX(end_time) FROM games) + 1 WHERE id=?", (last,))
        self.assertEqual(adapt.performance(self.db)[:2], (900, 900))

    def test_weak_themes_get_more_and_easier_puzzles(self):
        gid = self.add_game()
        for ply in range(1, 31, 2):
            self.add_move(gid, ply, loss=30, grade="blunder", motifs='["allowed_fork"]')
        ranked = adapt.needs(self.db)
        self.assertEqual(ranked[0]["theme"], "fork")
        self.assertIn("15 costly mistakes", ranked[0]["why"])
        self.assertLess(adapt.theme_rating(self.db, "fork"), adapt.rating(self.db))
        quotas = dict(adapt.quotas(self.db, 10, rng=random.Random(7)))
        self.assertEqual(sum(quotas.values()), 10)
        self.assertEqual(quotas["fork"], 5)  # the most, but never the whole set

    def test_a_mixed_set_is_aimed_at_you(self):
        gid = self.add_game()
        for ply in range(1, 31, 2):
            self.add_move(gid, ply, loss=30, grade="blunder", motifs='["hung_piece"]')
        ids = puzzles.pick(self.db, "mix", 10, online=False)
        self.assertEqual(len(set(ids)), 10)
        marks = ",".join("?" * len(ids))
        rows = self.db.query(f"SELECT theme, themes, difficulty FROM puzzles WHERE id IN ({marks})", ids)
        self.assertGreaterEqual(sum("hanging" in r["themes"] for r in rows), 5)
        target = adapt.rating(self.db)
        self.assertTrue(all(abs(r["difficulty"] - target) <= 400 for r in rows), [r["difficulty"] for r in rows])


class ThinkingTests(unittest.TestCase):
    def test_nobody_moves_instantly_and_the_clock_is_respected(self):
        board = chess.Board()
        move = chess.Move.from_uci("e2e4")
        rng = random.Random(8)
        for base, inc in ((0, 0), (180, 2), (600, 0)):
            times = [human.think_seconds(board, move, base, inc, base * 1000, rng) for _ in range(200)]
            self.assertGreaterEqual(min(times), 0.9)
            self.assertLessEqual(max(times), 20)
        self.assertLessEqual(human.think_seconds(board, move, 300, 0, 6000, rng), 0.5)

    def test_middlegame_takes_longer_than_the_opening(self):
        middle = chess.Board("r2q1rk1/ppp2ppp/2np1n2/2b1p1B1/2B1P1b1/2NP1N2/PPP2PPP/R2Q1RK1 w - - 0 14")
        rng = random.Random(9)
        slow = sum(human.think_seconds(middle, chess.Move.from_uci("h2h3"), 300, 3, 200_000, rng) for _ in range(200))
        fast = sum(human.think_seconds(chess.Board(), chess.Move.from_uci("e2e4"), 300, 3, 300_000, rng) for _ in range(200))
        self.assertGreater(slow, fast * 1.8)


class BotPaceTests(TempDB):
    def test_your_clock_waits_while_the_bot_thinks(self):
        manager = bots.BotManager(self.db, None, net=FakeNet("e2e4"))
        game = manager.new("rival", "black", 180, 2)
        self.assertEqual(game["sans"], ["e4"])
        self.assertGreater(game["wait_ms"], 800)
        self.assertEqual(game["black_ms"], 180_000)  # not running yet
        self.assertLess(game["white_ms"], 182_000)   # the bot paid for its thinking
        self.assertEqual(manager.resign(game["id"])["wait_ms"], 0)


class OpeningLibraryTests(unittest.TestCase):
    def moves(self, line):
        board, out = chess.Board(), []
        for san in line.split():
            out.append(board.push_san(san))
        return board, out

    def test_names_and_book_moves_come_from_the_large_collection(self):
        board, moves = self.moves("e4 c6 d4 d5 e5 Bf5 Nc3 e6 g4 Bg6 Nge2")
        self.assertIn("Caro-Kann Defense: Advance", openings.name_for(moves))
        self.assertTrue(openings.in_book(board))

    def test_bots_still_follow_only_common_lines(self):
        board, _ = self.moves("a3")
        self.assertEqual(openings.continuations(board), {})


class FakeNet:
    def __init__(self, move):
        self.move, self.asked = chess.Move.from_uci(move), []

    def policy(self, board, rating):
        self.asked.append(rating)
        return {self.move: 1.0}


class HumanTests(unittest.TestCase):
    def test_network_follows_the_rating(self):
        self.assertEqual(human.maia_settings(1200, "chesscom")[0], 1200 + human.MAIA_OFFSET)
        self.assertEqual(human.maia_settings(1500, "lichess")[0], 1500)
        self.assertIsNone(human.maia_settings(2100, "chesscom"))
        weak = human.maia_settings(500, "chesscom")
        self.assertEqual(weak[0], 1100)
        self.assertGreater(weak[1], human.MAIA_TEMP)

    def test_hopeless_moves_are_never_sampled(self):
        a, b, c = (chess.Move.from_uci(u) for u in ("e2e4", "d2d4", "a2a3"))
        rng = random.Random(5)
        seen = {human.sample_policy({a: 0.6, b: 0.35, c: 0.01}, 0.75, 0.02, 0.08, rng) for _ in range(300)}
        self.assertEqual(seen, {a, b})

    def test_bot_plays_what_the_network_says_but_sees_mate_in_one(self):
        net = FakeNet("a2a3")
        move = human.choose_move(None, chess.Board(), 900, net=net, rng=random.Random(6))
        self.assertEqual((move.uci(), net.asked), ("a2a3", [900 + human.MAIA_OFFSET]))
        mate = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4")

        class Always(random.Random):
            def random(self):
                return 0.0

        self.assertEqual(human.choose_move(None, mate, 900, net=FakeNet("a2a3"), rng=Always()).uci(), "h5f7")


@unittest.skipUnless(maia.files(1500), "lc0 or the Maia networks are missing")
class MaiaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.net = maia.Maia()

    @classmethod
    def tearDownClass(cls):
        cls.net.close()

    def test_policy_looks_like_people(self):
        policy = self.net.policy(chess.Board(), 1500)
        self.assertEqual(len(policy), 20)
        self.assertAlmostEqual(sum(policy.values()), 1.0, places=3)
        self.assertEqual(max(policy, key=policy.get).uci(), "e2e4")

    def test_castling_is_read_correctly(self):
        policy = self.net.policy(chess.Board(CASTLE), 1500)
        self.assertIn(chess.Move.from_uci("e1g1"), policy)
        self.assertTrue(all(chess.Board(CASTLE).is_legal(m) for m in policy))


class NewRouteTests(TempDB):
    def setUp(self):
        super().setUp()
        self.app = App(self.dir)
        self.router = Router(self.app)

    def tearDown(self):
        self.app.close()
        super().tearDown()

    def test_linking_an_account_with_a_wrong_kind_of_platform_is_a_plain_error(self):
        for platform in ([], {}, 5, None, "myspace"):
            self.assertEqual(self.router.call("POST", "/api/accounts", {"platform": platform, "username": "x"})[0], 400, platform)

    def test_search_treats_percent_and_underscore_as_plain_text(self):
        self.app.db.insert("games", {"platform": "chesscom", "platform_id": "s-1", "pgn": "", "user_color": "white",
                                     "opp_name": "Alice", "opening": "Sicilian", "end_time": now(), "status": "done"})
        found = lambda q: self.router.call("GET", "/api/games?q=" + q)[1]["total"]
        self.assertEqual(found("Alic"), 1)
        self.assertEqual(found("%25"), 0)  # a lone % no longer matches everything
        self.assertEqual(found("A_ice"), 0)

    def test_the_think_first_setting_reaches_sparring(self):
        self.assertFalse(self.router.call("GET", "/api/bots")[1]["think_first"])
        self.assertEqual(self.router.call("POST", "/api/settings", {"think_first": True})[0], 200)
        self.assertTrue(self.router.call("GET", "/api/bots")[1]["think_first"])

    def test_drill_routes(self):
        status, data = self.router.call("GET", "/api/drills")
        self.assertEqual((status, [m["id"] for m in data["modes"]]), (200, list(drills.RUSH_MODES)))
        self.assertEqual(self.router.call("POST", "/api/drills/finish", {"kind": "rush3", "score": 3, "total": 6})[0], 200)
        self.assertEqual(self.router.call("POST", "/api/drills/rush", {"mode": "?"})[0], 400)

    def test_new_settings_are_checked(self):
        self.assertEqual(self.router.call("POST", "/api/settings", {"pieces": "merida", "sounds": False})[0], 200)
        self.assertEqual(self.router.call("POST", "/api/settings", {"pieces": "../x"})[0], 400)
        self.assertEqual(self.router.call("POST", "/api/settings", {"pieces": "chesscom"})[0], 200)
        self.assertEqual(self.router.call("POST", "/api/settings", {"coach_voice": "hikaru"})[0], 200)
        self.assertEqual(self.router.call("POST", "/api/settings", {"coach_voice": "someone"})[0], 400)

    def test_every_piece_set_is_inside_the_app(self):
        web = Path(__file__).resolve().parent.parent / "web"
        source = (web / "board.js").read_text(encoding="utf-8")
        sets = re.findall(r'\["(\w+)", "[^"]+"\]', source.split("PIECE_SETS =")[1].split("\n")[0])
        self.assertIn("chesscom", sets)
        for name in sets:
            if name == "chesscom" and not (web / "sets" / name).is_dir():
                continue  # chess.com's artwork is not in the repository
            for c in "wb":
                for p in "PNBRQK":
                    found = [web / "pieces" / f"{c}{p}.svg"] if name == "classic" else [web / "sets" / name / f"{c}{p}.{ext}" for ext in ("svg", "png")]
                    self.assertTrue(any(f.is_file() for f in found), f"{name} {c}{p}")
    def test_human_moves(self):
        self.assertEqual(self.router.call("POST", "/api/human", {"history": ["e2e5"]})[0], 400)
        status, data = self.router.call("POST", "/api/human", {"history": ["e2e4"]})
        self.assertEqual(status, 200)
        if maia.files(1300):
            self.assertTrue(data["moves"])
            self.assertTrue(all(m["san"] and m["share"] >= 2 for m in data["moves"]))


class NewReasons(unittest.TestCase):
    """Costly moves that used to get only the generic explanation."""

    def row(self, fen, uci, best_uci, best_san, motifs="[]"):
        return {"fen": fen, "uci": uci, "best_uci": best_uci, "best_san": best_san, "motifs": motifs, "details": "{}",
                "refutation": "[]", "pv": "[]", "loss": 20, "phase": "middlegame"}

    def test_not_taking_back(self):
        from coach import explain
        fen = "r4rk1/1p1n2pp/p3p3/2qpp3/5P2/2P5/PP4PP/R1BQR2K w - - 0 18"
        why = explain.why_bad(self.row(fen, "c1e3", "f4e5", "fxe5"), chess.Board(fen), True, chess.E5)
        self.assertEqual(why, "It does not take back the pawn on e5, which has just captured. fxe5 recaptures.")

    def test_a_missed_tactic_is_named(self):
        from coach import explain
        fen = "rn1qk2r/pp1b1pp1/2p1pn1p/8/4N3/2bBB2P/PPP2PP1/R2Q1RK1 w kq - 0 11"
        why = explain.why_bad(self.row(fen, "e4c3", "e4d6", "Nd6+", '["missed_fork"]'), chess.Board(fen), True)
        self.assertEqual(why, "The problem is what it misses: there was a fork here.")


if __name__ == "__main__":
    unittest.main()
