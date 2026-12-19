"""The exercises: what each one offers, how answers count, and how they join the plan and the report."""

import random
import unittest

import chess

from coach import drills, pack, plan, report, room
from coach.api import App, Router
from coach.bots import BotManager
from coach.db import day_add, today
from coach.engine import Engine, find_stockfish
from tests.test_coach import STOCKFISH, TempDB

# White to move. d2d4 stands for the good move and a2a3 for the blunder; the scores are invented.
SPOTS = [
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 9",
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/2N5/PPPP1PPP/R1BQKBNR w KQkq - 0 10",
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 11",
    "rnbqkbnr/pppp1ppp/8/4p3/2B1P3/8/PPPP1PPP/RNBQK1NR w KQkq - 0 12",
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/1P6/P1PP1PPP/RNBQKBNR w KQkq - 0 13",
    "rnbqkbnr/pppp1ppp/8/4p3/4P3/6P1/PPPP1P1P/RNBQKBNR w KQkq - 0 14",
]


class FakeEngine:
    """d2d4 is best, h2h3 is nearly as good, everything else loses a lot."""

    def analyse(self, board, nodes, multipv=1, game=None):
        if board.turn == chess.WHITE:
            return [{"cp": 100, "mate": None, "pv": ["d2d4"], "depth": 12}, {"cp": 95, "mate": None, "pv": ["h2h3"], "depth": 12}]
        fine = board.peek().uci() in ("h2h3",) if board.move_stack else False
        return [{"cp": 95 if fine else -150, "mate": None, "pv": [next(iter(board.legal_moves)).uci()], "depth": 12}]


class RoomTests(TempDB):
    def spots(self, count=6, **over):
        for n in range(count):
            gid = self.add_game(n + 1, result="loss")
            self.db.update("games", "id", gid, {"user_color": "white"})
            row = {"color": "white", "is_user": 1, "fen": SPOTS[n], "uci": "a2a3", "san": "a3", "best_uci": "d2d4",
                   "best_san": "d4", "loss": 30, "gap": 25, "grade": "blunder", "win_before": 55, "win_after": 25,
                   "motifs": '["hung_piece"]', "details": '{"lost_piece": "pawn", "lost_square": "a3"}',
                   "refutation": '["g8f6"]', "pv": '["d2d4"]', "move_number": 9 + n, "phase": "middlegame"}
            row.update(over)
            self.add_move(gid, 20, **row)

    def stretch(self, slips=(4,), n=1):
        """One game of ten quiet moves, some of them marked as blunders."""
        gid = self.add_game(100 + n)
        board = chess.Board()
        line = "e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3 d7d6 b1d2 a7a6 c4b3 c5a7 h2h3 h7h6".split()
        for i, uci in enumerate(line):
            move = chess.Move.from_uci(uci)
            ply = 6 + i
            bad = i in slips
            self.add_move(gid, ply, color="white" if board.turn else "black", is_user=int(board.turn), fen=board.fen(),
                          uci=uci, san=board.san(move), best_uci=uci, best_san=board.san(move), loss=30 if bad else 0,
                          grade="blunder" if bad else "best", motifs='["hung_piece"]' if bad else "[]",
                          details='{"lost_piece": "pawn", "lost_square": "a3"}', refutation='["a7a6"]' if board.turn else '["a2a3"]',
                          pv=f'["{uci}"]', move_number=board.fullmove_number + 3, win_before=55, win_after=30 if bad else 55)
            board.push(move)
        return gid

    def test_every_exercise_starts_on_an_empty_database(self):
        for name in room.EXERCISES:
            data = room.start(self.db, name, rng=random.Random(1))
            if room.EXERCISES[name]["own"]:
                self.assertEqual(data["items"], [], name)
            elif pack.size():
                self.assertTrue(data["items"], name)
        with self.assertRaises(ValueError):
            room.start(self.db, "nonsense")

    def test_pick_the_safe_move(self):
        self.spots()
        items = room.start(self.db, "pair", rng=random.Random(2))["items"]
        self.assertEqual(len(items), 6)
        item = items[0]
        self.assertEqual({o["uci"] for o in item["options"]}, {"a2a3", "d2d4"})
        self.assertEqual((item["safe"], item["bad"]), ("d2d4", "a2a3"))
        self.assertTrue(item["why"])

    def test_spot_the_slip_accepts_either_of_two(self):
        self.stretch(slips=(4, 6))
        items = room.start(self.db, "slip", rng=random.Random(3))["items"]
        self.assertEqual(len(items), 1)  # one stretch from a game
        item = items[0]
        self.assertGreaterEqual(len(item["moves"]), 6)
        self.assertTrue(1 <= len(item["answers"]) <= 2)
        for index in item["answers"]:
            self.assertIn(item["moves"][int(index)]["uci"], ("f1c4", "c2c3"))

    def test_a_half_mistake_spoils_a_stretch(self):
        moves = [{"ply": 6 + i, "loss": 0, "win_before": 50, "motifs": "[]", "refutation": "[]"} for i in range(10)]
        moves[5] = dict(moves[5], loss=30, motifs='["hung_piece"]', refutation='["a2a3"]')
        self.assertEqual(room._window(moves, 5, 3, 1), (1, 6, [5]) if moves[1]["ply"] >= 6 else None)
        moves[4] = dict(moves[4], loss=12)
        self.assertIsNone(room._window(moves, 5, 3, 1))

    def test_threats_and_kinds(self):
        hanging = chess.Board("4k3/8/8/3r4/8/8/3Q4/4K3 w - - 0 1")  # the queen can be taken
        self.assertEqual(room.threat(hanging)["uci"], "d5d2")
        self.assertEqual(room.kind_of(hanging, "d2c1"), "defence")
        self.assertEqual(room.kind_of(hanging, "d2d5"), "attack")  # winning the rook beats worrying about it
        calm = chess.Board()
        self.assertIsNone(room.threat(calm))
        self.assertEqual(room.kind_of(calm, "e2e4"), "quiet")
        back = chess.Board("3r2k1/5ppp/8/8/8/8/5PPP/6K1 w - - 0 1")  # ...Rd1 would be mate
        self.assertTrue(room.threat(back)["mate"])

    def test_best_move_hides_the_answer_and_is_judged(self):
        self.spots(win_before=60)
        items = room.start(self.db, "find", rng=random.Random(4))["items"]
        self.assertTrue(items)
        self.assertNotIn("best_uci", items[0])
        ref = items[0]["ref"]
        good = room.judge(self.db, FakeEngine(), "find", ref, "d2d4")
        self.assertTrue(good["correct"])
        self.assertIn(good["kind"], ("attack", "defence", "quiet"))
        other = items[1]["ref"]
        close = room.judge(self.db, FakeEngine(), "find", other, "h2h3")
        self.assertEqual((close["correct"], close["also_good"]), (True, True))
        bad = room.judge(self.db, FakeEngine(), "find", items[2]["ref"], "a2a3")
        self.assertFalse(bad["correct"])
        self.assertTrue(bad["your"]["in_game"])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM exercise_answers"), 3)
        for broken in ("nonsense", "1:2:3"):
            with self.assertRaises(ValueError):
                room.judge(self.db, FakeEngine(), "find", broken, "d2d4")
        with self.assertRaises(KeyError):
            room.judge(self.db, FakeEngine(), "find", "999:0", "d2d4")
        with self.assertRaises(ValueError):
            room.judge(self.db, FakeEngine(), "find", ref, "e2e5")
        with self.assertRaises(ValueError):
            room.judge(self.db, FakeEngine(), "pair", ref, "d2d4")

    def test_a_hinted_solve_does_not_count(self):
        self.spots()
        out = room.judge(self.db, FakeEngine(), "find", room.start(self.db, "find")["items"][0]["ref"], "d2d4", hinted=True)
        self.assertTrue(out["hinted"])
        self.assertEqual(self.db.scalar("SELECT correct FROM exercise_answers"), 0)

    def test_clock_sense_needs_both_sorts(self):
        self.spots(gap=25)
        self.assertEqual(room.start(self.db, "clock")["items"], [])
        for n in range(6):
            gid = self.add_game(20 + n)
            self.add_move(gid, 30, fen="r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - %d 15" % n,
                          uci="d2d3", best_uci="d2d3", loss=0, gap=0.5, grade="best", move_number=15, win_before=50)
        data = room.start(self.db, "clock", rng=random.Random(5))
        self.assertGreaterEqual(len(data["items"]), 2)
        self.assertEqual(data["seconds"], room.CLOCK_SECONDS * len(data["items"]))
        self.assertNotIn("hint", data["items"][0])

    def test_misses_come_back_on_another_day(self):
        self.spots()
        day = today()
        first = room.start(self.db, "pair", 6, day=day, rng=random.Random(6))["items"]
        for item in first[:3]:
            room.record(self.db, "pair", item["ref"], True, day=day)
        for item in first[3:4]:
            room.record(self.db, "pair", item["ref"], False, day=day)
        today_set = [i["ref"] for i in room.start(self.db, "pair", 2, day=day, rng=random.Random(6))["items"]]
        self.assertEqual(set(today_set), {i["ref"] for i in first[4:]})  # the unseen ones
        tomorrow = [i["ref"] for i in room.start(self.db, "pair", 3, day=day_add(day, 1), rng=random.Random(6))["items"]]
        self.assertEqual(tomorrow[0], first[3]["ref"])

    @unittest.skipUnless(pack.size(), "the puzzle pack is missing")
    def test_rated_exercises_keep_a_level(self):
        start = room.level(self.db, "mates")
        item = room.start(self.db, "mates", pattern="backrank", rng=random.Random(7))["items"][0]
        room.record(self.db, "mates", item["ref"], True, rating=start + 200)
        higher = room.level(self.db, "mates")
        self.assertGreater(higher, start)
        room.record(self.db, "mates", item["ref"], False, rating=start)  # a second go the same day does not count
        self.assertEqual(room.level(self.db, "mates"), higher)

    @unittest.skipUnless(pack.size(), "the puzzle pack is missing")
    def test_every_listed_pattern_has_playable_mates(self):
        for entry in room.overview(self.db)["patterns"]:
            items = room.start(self.db, "mates", 3, pattern=entry["id"], rng=random.Random(8))["items"]
            self.assertTrue(items, entry["id"])
            for item in items:
                board = chess.Board(item["steps"][-1]["fen"])
                board.push_uci(item["steps"][-1]["move"])
                self.assertTrue(board.is_checkmate(), (entry["id"], item["ref"]))
        with self.assertRaises(ValueError):
            room.start(self.db, "mates", pattern="nonsense")

    @unittest.skipUnless(pack.size(), "the puzzle pack is missing")
    def test_vision_answers_are_right(self):
        for seed in range(12):
            for item in room.start(self.db, "vision", rng=random.Random(seed))["items"]:
                board = chess.Board(item["fen"])
                if item["kind"] == "checks":
                    checking = {(m.from_square, m.to_square) for m in board.legal_moves if board.gives_check(m)}
                    self.assertEqual(item["answer"], len(checking))
                    self.assertTrue(1 <= item["answer"] <= 5)
                    continue
                if item["kind"] == "after":
                    for step in item["moves"]:
                        board.push_uci(step["uci"])
                    self.assertEqual(board.fen(), item["final"])
                self.assertTrue(item["answer"])
                for name in item["answer"]:
                    square = chess.parse_square(name)
                    self.assertIsNotNone(board.piece_at(square))
                    if item["kind"] == "loose":
                        self.assertFalse(board.attackers(board.color_at(square), square))

    @unittest.skipUnless(pack.size(), "the puzzle pack is missing")
    def test_blindfold_positions_are_small_mates(self):
        for item in room.start(self.db, "blind", rng=random.Random(9))["items"]:
            board = chess.Board(item["steps"][0]["fen"])
            self.assertLessEqual(len(board.piece_map()), 12)
            self.assertEqual(len(item["steps"]), 1)
            self.assertTrue(item["steps"][0]["mates"])

    def test_finishing_a_set(self):
        out = room.finish(self.db, "pair", 7, 10)
        self.assertEqual(out["best"], 7)
        first = room.finish(self.db, "mates", 10, 10, seconds=80, pattern="backrank")
        self.assertEqual((first["time_best"], first["record"]), (80.0, False))
        self.assertEqual(room.finish(self.db, "mates", 9, 10, seconds=20, pattern="backrank")["time_best"], 80.0)  # not clean
        self.assertTrue(room.finish(self.db, "mates", 10, 10, seconds=61.26, pattern="backrank")["record"])
        self.assertEqual(room.overview(self.db)["patterns"][3]["best"] if pack.size() else 61.3, 61.3)
        with self.assertRaises(ValueError):
            room.finish(self.db, "mates", 1, 1, pattern="nonsense")
        self.assertIn("pair", drills.KINDS)

    def test_the_plan_has_an_exercise(self):
        self.spots()
        for n in range(6):
            self.stretch(n=n)
        self.db.bump()
        odd = today() if plan.exercise_day(today()) else day_add(today(), 1)
        data = plan.today_plan(self.db, odd, online=False)
        item = next(i for i in data["items"] if i["kind"] == "workout")
        self.assertEqual((data["minutes"], item["progress"], item["done"]), (15, 0, False))
        self.assertFalse([i for i in data["items"] if i["kind"] == "level"])
        name = item["params"]["exercise"]
        for n in range(item["target"]):
            room.record(self.db, name, f"x:{n}", True, day=odd)
        again = next(i for i in plan.today_plan(self.db, odd, online=False)["items"] if i["kind"] == "workout")
        self.assertTrue(again["done"])
        self.assertIn(odd, plan.trained_days(self.db))
        week = {g["id"]: g for g in plan.goals(self.db, odd, 15)["items"]}
        self.assertEqual((week["exercises"]["done"], week["days"]["done"], week["days"]["target"]), (item["target"], 1, 5))
        self.db.set("budget", 30)
        long = plan.today_plan(self.db, odd, online=False)
        self.assertEqual(long["minutes"], 30)
        self.assertTrue([i for i in long["items"] if i["kind"] == "workout"])
        self.db.set("budget", 10)
        short = plan.today_plan(self.db, odd, online=False)
        self.assertEqual((short["minutes"], [i for i in short["items"] if i["kind"] == "workout"]), (10, []))

    def test_the_report_measures_defence_and_endgames(self):
        for n in range(1, 13):
            gid = self.add_game(n, result="draw" if n % 2 else "loss")
            self.add_move(gid, 20, move_number=11, win_before=8, is_user=1)
            self.add_move(gid, 21, move_number=11, win_before=10, is_user=0, color="black")
        skills = {s["id"]: s for s in report.build(self.db, days="all")["skills"]}
        self.assertEqual(skills["defence"]["you"], 50.0)
        self.assertIn("endgames", skills)

    def test_an_endgame_is_played_against_the_engine_and_not_filed_as_a_game(self):
        bots = BotManager(self.db, FakeEndgameEngine())
        target = room.ENDGAMES[0]
        with self.assertRaises(ValueError):
            bots.new("engine", "white", 0, 0, chess.STARTING_FEN)
        game = bots.new("engine", target["side"], 0, 0, target["fen"], label=target["label"])
        self.assertEqual(game["bot_name"], "Stockfish")
        game = bots.move(game["id"], "d1d4")
        self.assertEqual(len(game["moves"]), 2)
        bots.resign(game["id"])
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM games"), 0)
        self.assertIn("The goal was", bots.review(game["id"])["text"])
        listed = next(e for e in room.endgames(self.db) if e["id"] == target["id"])
        self.assertEqual((listed["tries"], listed["solved"]), (1, False))

    def test_goals(self):
        self.assertTrue(room.achieved("win", "win"))
        self.assertTrue(room.achieved("draw", "draw"))
        self.assertTrue(room.achieved("draw", "win"))
        self.assertFalse(room.achieved("win", "draw"))
        self.assertFalse(room.achieved("draw", "loss"))


class FakeEndgameEngine:
    def analyse(self, board, nodes=None, multipv=1, game=None, **_):
        return [{"cp": 0, "mate": None, "pv": [next(iter(board.legal_moves)).uci()], "depth": 1}]


@unittest.skipUnless(STOCKFISH, "Stockfish not available")
class EndgameTruthTests(unittest.TestCase):
    """The endgame positions promise a result: Stockfish agrees."""

    def test_each_position_is_what_it_says(self):
        engine = Engine(find_stockfish(""), 32)
        try:
            for e in room.ENDGAMES:
                board = chess.Board(e["fen"])
                self.assertTrue(board.is_valid(), e["id"])
                self.assertEqual(board.turn == chess.WHITE, e["side"] == "white", e["id"])
                cp = engine.analyse(board, 1_500_000)[0]["cp"]
                if e["goal"] == "win":
                    self.assertGreater(cp if e["side"] == "white" else -cp, 300, e["id"])
                else:
                    self.assertLess(abs(cp), 80, e["id"])
        finally:
            engine.close()


class RoomRouteTests(TempDB):
    def setUp(self):
        super().setUp()
        self.app = App(self.dir)
        self.router = Router(self.app)
        self.db.close()
        self.db = self.app.db

    def tearDown(self):
        self.app.close()
        super().tearDown()

    def test_the_routes(self):
        status, data = self.router.call("GET", "/api/room")
        self.assertEqual((status, len(data["exercises"]), len(data["endgames"])), (200, len(room.EXERCISES), len(room.ENDGAMES)))
        status, data = self.router.call("POST", "/api/room/start", {"exercise": "vision"})
        self.assertEqual(status, 200)
        item = data["items"][0] if data["items"] else {"ref": "v:x:where"}
        self.assertEqual(self.router.call("POST", "/api/room/answer", {"exercise": "vision", "ref": item["ref"], "correct": True})[0], 200)
        self.assertEqual(self.router.call("POST", "/api/room/finish", {"exercise": "vision", "score": 1, "total": 1})[0], 200)
        self.assertEqual(self.router.call("POST", "/api/room/start", {"exercise": "no"})[0], 400)
        self.assertEqual(self.router.call("POST", "/api/room/answer", {"exercise": "vision", "ref": ""})[0], 400)
        if STOCKFISH:  # the route asks for the engine before it looks the position up
            self.assertEqual(self.router.call("POST", "/api/room/move", {"exercise": "find", "ref": "9:9"})[0], 404)


if __name__ == "__main__":
    unittest.main()
