"""Level up: comparing with players of other levels, and the positions that follow from it."""

import random
import unittest

import chess

from coach import chat, maia, peers, plan
from coach.api import App, Router
from coach.db import day_add, today
from tests.test_coach import TempDB

# White to move; d2d4 stands for the best move, a2a3 for the slip. The scores are invented.
OPENING = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"


class Net:
    """Players who find d2d4 as often as told, and otherwise mostly push a pawn at the edge."""

    def __init__(self, find=0.2, up=0.45, works=True):
        self.find, self.up, self.works, self.asked = find, up, works, 0

    def available(self):
        return self.works

    def policy(self, board, rating):
        if not self.works:
            return None
        self.asked += 1
        found = self.up if rating > 1300 else self.find  # the tests' player is network 1200, a step up 1500
        legal = list(board.legal_moves)
        rest = (1 - found - 0.4) / (len(legal) - 2)
        out = {m: rest for m in legal}
        out[chess.Move.from_uci("d2d4")] = found
        out[chess.Move.from_uci("a2a3")] = 0.4
        return out

    def close(self):
        pass


class Engine:
    """Every move other than d2d4 loses a lot."""

    def analyse(self, board, nodes, multipv=1, game=None):
        best = chess.Move.from_uci("d2d4")
        if board.turn == chess.WHITE and best in board.legal_moves:
            return [{"cp": 100, "mate": None, "pv": ["d2d4"], "depth": 12}, {"cp": -100, "mate": None, "pv": ["a2a3"], "depth": 12}]
        return [{"cp": -150, "mate": None, "pv": [next(iter(board.legal_moves)).uci()], "depth": 12}]


class LevelTests(TempDB):
    def slip(self, n=1, **over):
        gid = self.add_game(n, result="loss")
        self.db.update("games", "id", gid, {"user_color": "white"})
        row = {"color": "white", "is_user": 1, "fen": OPENING, "uci": "a2a3", "san": "a3", "best_uci": "d2d4",
               "best_san": "d4", "loss": 25, "gap": 20, "grade": "blunder", "win_before": 60, "win_after": 35}
        row.update(over)
        self.add_move(gid, 0, **row)
        return gid

    def test_levels_come_from_the_rating(self):
        lv = peers.levels(self.db)  # no games: 1000 on Chess.com
        self.assertEqual((lv["you"], lv["up"], lv["site"]), (1300, 1600, "Chess.com"))
        self.assertEqual((lv["you_rating"], lv["up_rating"], lv["reach"]), (975, 1275, None))

    def test_a_strong_player_is_told_the_networks_stop(self):
        gid = self.slip()
        self.db.update("games", "id", gid, {"user_rating": 2100})
        lv = peers.levels(self.db)
        self.assertEqual((lv["you"], lv["up"], lv["reach"]), (1700, 1900, "above"))

    def test_a_few_rating_points_do_not_change_the_level(self):
        gid = self.slip()  # rating 900: network 1200
        self.assertEqual(peers.levels(self.db)["you"], 1200)
        self.db.update("games", "id", gid, {"user_rating": 940})  # nearer 1300 now, but only just
        self.assertEqual(peers.levels(self.db)["you"], 1200)
        self.db.update("games", "id", gid, {"user_rating": 1080})
        self.assertEqual(peers.levels(self.db)["you"], 1400)

    def test_groups(self):
        self.assertEqual(peers.classify(0.7, 0.8, 0.1), "blind")
        self.assertEqual(peers.classify(0.2, 0.45, 0.4), "next")
        self.assertEqual(peers.classify(0.2, 0.21, 0.4), "trap")
        self.assertEqual(peers.classify(0.05, 0.1, 0.1), "tough")
        self.assertEqual(peers.crowd(0.31), "About 3 in 10 players")
        self.assertEqual(peers.crowd(0.01), "Almost no players")

    def test_slips_are_asked_about_once(self):
        self.slip()
        net = Net()
        self.assertEqual(peers.pending(self.db), 1)
        self.assertEqual(peers.work(self.db, net), 1)
        self.assertEqual((peers.pending(self.db), peers.work(self.db, net), net.asked), (0, 0, 2))

    def test_without_the_networks_nothing_is_kept(self):
        self.slip()
        self.assertEqual(peers.work(self.db, Net(works=False)), 0)
        data = peers.overview(self.db, Net(works=False))
        self.assertEqual((data["available"], data["pending"], data["mistakes"]), (False, 1, 0))

    def test_good_moves_and_book_moves_are_left_alone(self):
        self.slip(1, loss=2, grade="good")
        self.slip(2, grade="book")
        self.assertEqual(peers.pending(self.db), 0)

    def test_the_summary(self):
        self.slip()
        data = peers.overview(self.db, Net())
        groups = {g["id"]: g for g in data["groups"]}
        self.assertEqual((data["mistakes"], groups["next"]["count"], groups["blind"]["count"]), (1, 1, 0))
        self.assertEqual(groups["next"]["examples"][0]["best"], "d4")
        self.assertEqual(data["ready"], {"new": 1, "due": 0})
        self.assertIn("pull ahead", data["coaching"][0])
        self.assertIsNone(data["score"])

    def test_positions_hide_the_answer(self):
        self.slip()
        found = peers.positions(self.db, Net())["positions"]
        self.assertEqual(len(found), 1)
        front = found[0]
        self.assertNotIn("best_uci", front)
        self.assertEqual((front["hint"], front["find"], front["find_up"], front["category"]), ("d2", 20, 45, "next"))
        self.assertIn("about 2 in 10", front["odds"].lower())

    def test_a_position_without_one_clear_answer_is_not_asked(self):
        self.slip(gap=2)
        self.assertEqual(peers.positions(self.db, Net())["positions"], [])

    def test_a_miss_comes_back_and_a_solve_is_checked_once_more(self):
        self.slip()
        net, engine = Net(), Engine()
        key = peers.positions(self.db, net)["positions"][0]["id"]
        day = today()
        out = peers.answer(self.db, engine, net, key, "a2a3", day=day)
        self.assertFalse(out["correct"])
        self.assertTrue(out["your"]["in_game"])
        self.assertEqual(out["best_san"], "d4")
        self.assertEqual(peers.choose(self.db, 5, day=day), [])  # not again today
        tomorrow = day_add(day, 1)
        self.assertEqual(len(peers.choose(self.db, 5, day=tomorrow)), 1)
        self.assertTrue(peers.answer(self.db, engine, net, key, "d2d4", day=tomorrow)["correct"])
        self.assertEqual(peers.choose(self.db, 5, day=day_add(tomorrow, 1)), [])
        later = day_add(tomorrow, peers.RETRY_DAYS)
        self.assertEqual(len(peers.choose(self.db, 5, day=later)), 1)
        peers.answer(self.db, engine, net, key, "d2d4", day=later)
        self.assertEqual(peers.choose(self.db, 5, day=day_add(later, 40)), [])

    def test_only_the_first_unaided_try_scores(self):
        self.slip()
        net, engine = Net(), Engine()
        key = peers.positions(self.db, net)["positions"][0]["id"]
        self.assertTrue(peers.answer(self.db, engine, net, key, "d2d4", hinted=True)["hinted"])
        self.assertFalse(peers.answer(self.db, engine, net, key, "d2d4")["counted"])
        score = peers.scoreboard(self.db)
        self.assertEqual((score["tries"], score["solved"]), (1, 0))

    def test_giving_up_and_bad_input(self):
        self.slip()
        net = Net()
        key = peers.positions(self.db, net)["positions"][0]["id"]
        out = peers.answer(self.db, Engine(), net, key, None)
        self.assertEqual((out["correct"], out["your"]), (False, None))
        with self.assertRaises(ValueError):
            peers.answer(self.db, Engine(), net, key, "e2e5")
        with self.assertRaises(ValueError):
            peers.answer(self.db, Engine(), net, "nonsense", "d2d4")
        with self.assertRaises(KeyError):
            peers.answer(self.db, Engine(), net, "999:0", "d2d4")

    def test_the_daily_plan_gets_a_level_item(self):
        for n in range(1, 5):
            fen = OPENING.replace(" 0 2", f" 0 {n + 1}")
            gid = self.slip(n, fen=fen.replace("RNBQKBNR", ["RNBQKBNR", "RNBQKB1R", "RNBQK1NR", "RN1QKBNR"][n - 1]))
            self.assertTrue(gid)
        self.db.execute("INSERT INTO peer_notes(game_id,ply,level,up,find,find_up,trap,popular,popular_p) "
                        "SELECT game_id, ply, ?, ?, 0.2, 0.45, 0.4, 'a2a3', 0.4 FROM moves", (1200, 1500))
        day = today() if not plan.exercise_day(today()) else day_add(today(), 1)
        data = plan.today_plan(self.db, day, online=False)
        item = next(i for i in data["items"] if i["kind"] == "level")
        self.assertEqual((item["target"] >= 3, item["progress"], item["done"]), (True, 0, False))
        self.assertEqual(data["minutes"], 15)
        first = item["remaining"][0]
        gid, ply = first.split(":")
        self.db.insert("peer_reviews", {"game_id": int(gid), "ply": int(ply), "day": data["day"], "correct": 1,
                                        "hinted": 0, "first": 1, "find": 0.2, "find_up": 0.45})
        again = next(i for i in plan.today_plan(self.db, day, online=False)["items"] if i["kind"] == "level")
        self.assertEqual((again["progress"], first in again["remaining"]), (1, False))
        self.assertIn(data["day"], plan.trained_days(self.db))

    def test_ask_coach(self):
        self.slip()
        for n in range(2, 8):
            self.add_move(self.add_game(n), 1)
        self.assertIn("still comparing", chat.answer(self.db, "What separates me from stronger players?")["text"])
        peers.work(self.db, Net())
        reply = chat.answer(self.db, "What separates me from stronger players?")
        self.assertIn("pull ahead", reply["text"])
        self.assertEqual(reply["actions"][0]["href"], "#/level")


@unittest.skipUnless(maia.files(1500), "lc0 or the Maia networks are missing")
class LevelRouteTests(TempDB):
    def setUp(self):
        super().setUp()
        self.app = App(self.dir)
        self.router = Router(self.app)
        self.db.close()
        self.db = self.app.db

    def tearDown(self):
        self.app.close()
        super().tearDown()

    def test_the_real_networks_through_the_routes(self):
        gid = self.add_game(1)
        # 3.Qxf7?? throws the queen away; 3.Nf3 stands in for the better move.
        board = chess.Board()
        for ply, u in enumerate(("e2e4", "e7e5", "d1h5", "b8c6")):
            self.add_move(gid, ply, fen=board.fen(), uci=u, san=board.san(chess.Move.from_uci(u)), best_uci=u, loss=0,
                          grade="book")
            board.push_uci(u)
        self.add_move(gid, 4, fen=board.fen(), uci="h5f7", san="Qxf7+", best_uci="g1f3", best_san="Nf3", loss=40, gap=15,
                      grade="blunder", color="white", is_user=1, win_before=55, win_after=15)
        status, data = self.router.call("GET", "/api/level")
        self.assertEqual((status, data["mistakes"], data["pending"]), (200, 1, 0))
        note = self.db.one("SELECT * FROM peer_notes")
        self.assertTrue(0 < note["find"] < 1 and 0 < note["trap"] < 1)
        self.assertEqual(self.router.call("GET", "/api/level/brief")[0], 200)
        status, data = self.router.call("POST", "/api/level/positions", {})
        self.assertEqual(status, 200)
        self.assertEqual(self.router.call("POST", "/api/level/positions", {"group": "nonsense"})[0], 400)
        status, game = self.router.call("GET", f"/api/games/{gid}")
        self.assertIn("players", game["moves"][4]["peers"].lower())


if __name__ == "__main__":
    unittest.main()
