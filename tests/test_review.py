"""Game review: what each move does, the overview of a game and the coach card on Home."""

import json
import unittest

import chess

from coach import analysis, explain, narrate, story
from coach.engine import move_accuracy
from coach.api import App, Router
from coach.db import now

from .test_coach import STOCKFISH, TempDB

HUNG = {"loss": 30, "grade": "blunder", "mistake_type": "tactical", "motifs": '["hung_piece"]',
        "details": '{"lost_piece": "knight", "lost_square": "d5"}', "win_before": 75, "win_after": 25}


def said(fen, uci, **options):
    return narrate.sentence(narrate.describe(chess.Board(fen), chess.Move.from_uci(uci), **options)[0])


def after(*moves):
    board = chess.Board()
    for move in moves:
        board.push_san(move)
    return board.fen()


class NarrationTests(unittest.TestCase):
    def test_opening_moves(self):
        self.assertIn("pawn in the centre", said(chess.STARTING_FEN, "e2e4", phase="opening"))
        self.assertIn("Develops the knight", said(chess.STARTING_FEN, "g1f3", phase="opening"))
        self.assertIn("Castles kingside", said(after("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5"), "e1g1", phase="opening"))

    def test_captures(self):
        loose = "4k3/8/8/3n4/8/8/8/3RK3 w - - 0 20"
        self.assertIn("Takes the undefended knight on d5", said(loose, "d1d5"))
        traded = after("e4", "d5", "exd5")
        self.assertIn("Takes back on d5", said(traded, "d8d5", phase="opening", recapture_on=chess.D5))

    def test_threats_come_with_arrows(self):
        does, threats = narrate.describe(chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 20"), chess.Move.from_uci("b5c7"))
        self.assertIn("forks", does[-1] + does[0])
        self.assertIn("c7a8", threats)

    def test_mate(self):
        fen = after("e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6")
        self.assertEqual(said(fen, "h5f7"), "Delivers checkmate.")

    def test_only_an_edge_pawn_gives_the_king_air(self):
        fen = "r5k1/5ppp/8/8/8/8/5PPP/R5K1 b - - 0 20"
        self.assertIn("escape square", said(fen, "h7h6"))
        self.assertNotIn("escape square", said(fen, "f7f5"))

    def test_getting_out_of_check_does_not_invent_a_threat(self):
        # The queen on e6 was already looking at a2; taking the checking queen changes nothing there.
        fen = "1Q2kb1r/p2n1ppp/4q3/4p1B1/4P3/8/PPP2PPP/2KR4 b k - 1 16"
        self.assertNotIn("a2", said(fen, "d7b8", phase="middlegame"))

    def test_every_legal_move_can_be_described(self):
        for fen in (chess.STARTING_FEN, after("e4", "d5", "exd5", "Qxd5", "Nc3", "Qe5"),
                    "8/P6k/8/8/8/8/6Kp/8 w - - 0 50", "r3k2r/pppq1ppp/2n5/3pp3/1b1PP3/2N2N2/PPPQ1PPP/R3K2R w KQkq - 0 9"):
            board = chess.Board(fen)
            for move in board.legal_moves:
                with self.subTest(fen=fen, move=move.uci()):
                    does, threats = narrate.describe(board, move)
                    self.assertTrue(does)
                    for threat in threats:
                        chess.Move.from_uci(threat)


class ExplainTests(unittest.TestCase):
    row = {"fen": chess.STARTING_FEN, "uci": "e2e4", "san": "e4", "best_uci": "e2e4", "best_san": "e4", "color": "white",
           "move_number": 1, "grade": "best", "loss": 0, "eval_before": 20, "eval_after": 25, "win_before": 52,
           "win_after": 52, "phase": "opening", "motifs": "[]", "details": "{}", "pv": "[]",
           "refutation": json.dumps(["e7e5"]), "time_spent": None, "clock": None, "time_pressure": 0, "gap": 0}

    def test_every_move_says_what_it_does_and_expects(self):
        told = explain.explain(self.row, "white")
        self.assertIn("pawn in the centre", told["does"])
        self.assertIn("e5", told["reply"])

    def test_an_unremarkable_best_move_is_not_dressed_up(self):
        told = explain.explain({**self.row, "uci": "f2f3", "san": "f3", "best_uci": "a2a3", "best_san": "a3",
                                "grade": "inaccuracy", "loss": 6, "win_after": 46}, "white")
        self.assertEqual(told["better"].split(" Main line")[0], "a3 is stronger.")


class OpeningRecordTests(TempDB):
    def test_how_often_you_played_the_opening_and_how_it_went(self):
        game = lambda gid: self.db.one("SELECT * FROM games WHERE id=?", (gid,))
        first = self.add_game(1, result="win")
        self.assertEqual(story.opening_record(self.db, game(first)), "")  # only this game: nothing to compare
        self.add_game(2, result="loss")
        self.add_game(3, result="loss")
        self.add_game(4, result="draw")
        self.assertEqual(story.opening_record(self.db, game(first)),
                         "You have played the King's Pawn Game as Black 4 times: 1 won, 1 drawn, 2 lost.")
        self.add_game(5, result="win", platform="sparring")  # a bot game says nothing about how you play people
        self.assertTrue(story.opening_record(self.db, game(first)).endswith("4 times: 1 won, 1 drawn, 2 lost."))
        self.db.execute("UPDATE games SET user_color='white' WHERE id=?", (first,))  # another colour is counted apart
        self.assertEqual(story.opening_record(self.db, game(first)), "")
        self.db.execute("UPDATE games SET opening=NULL WHERE id=?", (first,))
        self.assertEqual(story.opening_record(self.db, game(first)), "")


class TrickyTests(unittest.TestCase):
    move = {**ExplainTests.row, "grade": "good", "loss": 3}
    reply = {"uci": "e7e5", "best_uci": "e7e5", "best_san": "e5", "gap": 20}

    def test_a_sound_move_with_one_good_answer_is_tricky(self):
        self.assertEqual(explain.tricky(self.move, self.reply), "Your opponent has one good reply, e5, and found it.")
        self.assertIn("missed it", explain.tricky(self.move, {**self.reply, "uci": "a7a6"}))

    def test_when_it_is_not_tricky(self):
        self.assertEqual(explain.tricky(self.move, {**self.reply, "gap": 14.9}), "")       # the reply has choices
        self.assertEqual(explain.tricky(self.move, {**self.reply, "gap": 15}) != "", True)  # the edge
        self.assertNotEqual(explain.tricky({**self.move, "grade": "inaccuracy", "loss": 7}, self.reply), "")  # Chess.com: Good or Inaccuracy
        for grade in ("best", "excellent", "great", "mistake", "blunder", "miss", "brilliant"):
            self.assertEqual(explain.tricky({**self.move, "grade": grade}, self.reply), "", grade)
        self.assertEqual(explain.tricky({**self.move, "grade": "book"}, self.reply), "")
        self.assertEqual(explain.tricky(self.move, None), "")  # the last move of the game
        self.assertEqual(explain.explain(self.move, "white", None, self.reply)["tricky"], explain.tricky(self.move, self.reply))


class BookMoveTests(unittest.TestCase):
    def test_a_book_move_is_not_criticised_even_when_the_engine_prefers_another(self):
        row = {**ExplainTests.row, "uci": "f2f3", "san": "f3", "best_uci": "e2e4", "best_san": "e4", "grade": "book", "loss": 6, "win_after": 46}
        said_ = explain.explain(row, "white")
        self.assertEqual((said_["why"], said_["better"], said_["swing"]), ("A well-known opening move.", "", ""))
        self.assertTrue(explain.explain({**row, "grade": "inaccuracy"}, "white")["better"])  # not book: still explained


def told(fen, uci, best, line, pv, you=True, **extra):
    """The explanation of a costly quiet move, from its expected line and the engine's own."""
    board = chess.Board(fen)
    row = {"fen": fen, "uci": uci, "san": board.san(chess.Move.from_uci(uci)), "best_uci": best,
           "best_san": board.san(chess.Move.from_uci(best)), "loss": 12, "phase": "middlegame", "motifs": "[]",
           "details": "{}", "refutation": json.dumps(line.split()), "pv": json.dumps(pv.split()), **extra}
    return explain.why_bad(row, board, you)


class ReasonTests(unittest.TestCase):
    pawn = "4k3/8/8/3p4/8/8/4P3/4K3 w - - 0 40"
    knight = "4k3/8/8/3n4/8/8/8/3RK3 w - - 0 20"
    bishops = "r1b1k3/pppp1ppp/2n5/8/2B5/7P/PPPP1PP1/2B1K3 w - - 0 15"

    def test_material_that_goes_later_is_quoted_only_as_far_as_needed(self):
        why = told(self.pawn, "e2e4", "e2e3", "d5e4 e1d2 e8e7", "e2e3 e8e7 e1d2")
        self.assertIn("you come out a pawn down: 40... dxe4.", why)

    def test_a_line_too_short_to_win_the_pawn_back_proves_nothing(self):
        self.assertNotIn("pawn down", told(self.pawn, "e2e4", "e2e3", "d5e4", "e2e3 e8e7 e1d2"))

    def test_a_chance_that_was_missed(self):
        why = told(self.knight, "e1e2", "d1d5", "e8e7 e2e3 e7e6", "d1d5 e8e7 d5d1")
        self.assertIn("after Rxd5 you would have come out a knight ahead", why)

    def test_the_pair_of_bishops_goes_for_a_knight(self):
        why = told(self.bishops, "h3h4", "c4b3", "c6a5 d2d3 a5c4 d3c4 e8e7", "c4b3 a7a6 d2d3 e8e7 e1e2")
        self.assertIn("It gives up your pair of bishops.", why)
        self.assertIn("doubled", why)

    def test_trading_bishop_for_bishop_is_not_losing_the_pair(self):
        why = told("r1b1k3/pppp1ppp/8/8/2B5/7P/PPPP1PP1/2B1K3 w - - 0 15", "h3h4", "c4b3",
                   "d7d6 e1e2 c8e6 c4e6 f7e6", "c4b3 a7a6 d2d3 e8e7 e1e2")
        self.assertNotIn("pair of bishops", why)

    def test_the_opponent_is_not_addressed_as_you(self):
        why = told(self.bishops, "h3h4", "c4b3", "c6a5 d2d3 a5c4 d3c4 e8e7", "c4b3 a7a6 d2d3 e8e7 e1e2", you=False)
        self.assertNotRegex(why, r"\b[Yy]ou")
        self.assertIn("their pair", why)

    def test_nothing_concrete_is_said_plainly(self):
        why = told("4k3/pppppppp/8/8/8/8/PPPPPPPP/4K3 w - - 0 20", "e1d1", "e1f1", "e8d8 d1c1 d8c8", "e1f1 e8f8 f1g1")
        self.assertTrue(why.startswith("No single threat explains it"), why)

    def test_a_bare_check_is_not_a_reason(self):
        # A queen check from a8-h1 diagonal: the check itself explains nothing, so no reason is given for it.
        why = told("4k2q/8/8/8/8/8/6PP/6K1 w - - 0 30", "h2h3", "g2g3", "h8a1 g1h2", "g2g3 e8e7 g1g2")
        self.assertTrue(why.startswith("No single threat explains it"), why)
        self.assertNotIn("It lets Black answer", why)

    def test_a_recapture_is_not_a_reason(self):
        why = told("4k3/8/4p3/3p4/4P3/8/8/4K3 w - - 0 30", "e4d5", "e1e2", "e6d5 e1e2 e8e7", "e1e2 e8e7 e2e3")
        self.assertNotIn("It lets Black answer", why)

    def test_reasons_never_break_on_any_move(self):
        for fen in (self.bishops, "r3k2r/pppq1ppp/2n5/3pp3/1b1PP3/2N2N2/PPPQ1PPP/R3K2R w KQkq - 0 9",
                    "8/P6k/8/8/8/8/6Kp/8 w - - 0 50"):
            board = chess.Board(fen)
            moves = list(board.legal_moves)
            for move in moves:
                after_it = board.copy()
                after_it.push(move)
                line = []
                for _ in range(6):
                    reply = max(after_it.legal_moves, key=after_it.is_capture, default=None)
                    if reply is None:
                        break
                    line.append(reply.uci())
                    after_it.push(reply)
                other = next(m for m in moves if m != move)
                for phase in ("opening", "middlegame", "endgame"):
                    with self.subTest(fen=fen, move=move.uci(), phase=phase):
                        self.assertTrue(told(fen, move.uci(), other.uci(), " ".join(line), other.uci(), phase=phase))


class StoryTests(TempDB):
    def make(self, result="loss", blunders=(9, 21)):
        gid = self.add_game(1, result=result)
        for ply in range(30):
            self.add_move(gid, ply, **(HUNG if ply in blunders else {}))
        return (self.db.one("SELECT * FROM games WHERE id=?", (gid,)),
                self.db.query("SELECT * FROM moves WHERE game_id=? ORDER BY ply", (gid,)))

    def test_the_overview_of_a_game(self):
        game, rows = self.make()
        told = story.build(game, rows)
        self.assertEqual(told["headline"], "You lost by checkmate as Black in 15 moves")
        self.assertEqual(told["mistakes"], [9, 21])
        self.assertEqual([m["ply"] for m in told["moments"]], [9, 21])
        self.assertIn("you went from better to worse", told["moments"][0]["text"])
        self.assertIn(told["lesson"]["ply"], (9, 21))
        self.assertTrue(told["lesson"]["links"])

    def test_a_clean_game(self):
        game, rows = self.make("win", blunders=())
        told = story.build(game, rows)
        self.assertEqual((told["moments"], told["mistakes"], told["lesson"]), ([], [], None))
        self.assertTrue(any("no serious mistake" in line for line in told["story"]))

    def test_no_moves(self):
        game, _ = self.make()
        self.assertIsNone(story.build(game, []))


class ReviewRouteTests(TempDB):
    def setUp(self):
        super().setUp()
        self.app = App(self.dir)
        self.router = Router(self.app)
        self.db.close()
        self.db = self.app.db

    def tearDown(self):
        self.app.close()
        super().tearDown()

    def test_home_without_analysed_games(self):
        status, data = self.router.call("GET", "/api/coach")
        self.assertEqual(status, 200, data)
        self.assertIsNone(data["text"])
        self.assertIsNone(data["latest"])

    def test_home_and_review(self):
        gid = self.add_game(1, end=now())
        for ply in range(30):
            self.add_move(gid, ply, **(HUNG if ply == 9 else {}))
        self.db.bump()
        status, data = self.router.call("GET", "/api/coach")
        self.assertEqual(status, 200, data)
        self.assertNotIn("Where you stand", data["text"])
        self.assertEqual((data["latest"]["id"], data["latest"]["moment"]["ply"], data["latest"]["mistakes"]), (gid, 9, 1))
        status, data = self.router.call("GET", f"/api/games/{gid}")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["overview"]["mistakes"], [9])
        self.assertTrue(all(m["explain"]["does"] for m in data["moves"]))

    def test_accuracy_if_you_had_found_the_move(self):
        gid = self.add_game(1, end=now())
        for ply in range(30):
            self.add_move(gid, ply, **(dict(HUNG, accuracy=20, cp_loss=300, eval_before=200) if ply == 9 else {}))
        self.db.bump()
        post = lambda body, g=gid: self.router.call("POST", f"/api/games/{g}/accuracy_if", body)
        status, data = post({"plies": [9]})
        self.assertEqual(status, 200, data)
        self.assertEqual(data["now"], 60.0)
        self.assertGreater(data["if_found"], 95)
        self.assertEqual(post({"plies": [8]})[1]["if_found"], post({"plies": []})[1]["if_found"])  # white's ply is not the user's
        for bad in ({}, {"plies": "9"}, {"plies": ["9"]}, {"plies": [True]}):
            self.assertNotEqual(post(bad)[0], 200, bad)
        self.assertNotEqual(post({"plies": [9]}, 999)[0], 200)

    def test_marking_a_game_as_reviewed(self):
        lost = self.add_game(1, end=now() - 100)
        won = self.add_game(2, end=now() - 50, result="win")
        clean = self.add_game(3, end=now(), result="win")
        for gid in (lost, won, clean):
            for ply in range(30):
                self.add_move(gid, ply, **(HUNG if ply == 9 and gid != clean else {}))
        self.db.bump()
        listed = lambda q="": [g["id"] for g in self.router.call("GET", "/api/games" + q)[1]["games"]]
        queue = self.router.call("GET", "/api/coach")[1]["queue"]
        # The clean game needs no review, and the lost one comes before the newer win.
        self.assertEqual((queue["left"], queue["of"], queue["next"]["id"]), (2, 2, lost))
        self.assertEqual(listed("?review=todo"), [won, lost])
        status, data = self.router.call("POST", f"/api/games/{lost}/reviewed", {"found": 1, "total": 2})
        self.assertEqual(status, 200, data)
        # Looking through it again later keeps the score from the replay.
        data = self.router.call("POST", f"/api/games/{lost}/reviewed", {})[1]
        self.assertEqual((data["review"]["found"], data["review"]["total"]), (1, 2))
        self.assertEqual(self.router.call("GET", f"/api/games/{lost}")[1]["review"]["found"], 1)
        self.assertEqual(listed("?review=todo"), [won])
        self.assertEqual(listed("?review=done"), [lost])
        row = next(g for g in self.router.call("GET", "/api/games")[1]["games"] if g["id"] == lost)
        self.assertEqual((row["reviewed"], row["found"], row["has_mistakes"]), (1, 1, 1))
        queue = self.router.call("GET", "/api/coach")[1]["queue"]
        self.assertEqual((queue["left"], queue["next"]["id"]), (1, won))
        for bad in ({"found": 3, "total": 2}, {"found": "1", "total": 2}, {"total": 2}):
            self.assertNotEqual(self.router.call("POST", f"/api/games/{won}/reviewed", bad)[0], 200, bad)
        self.assertNotEqual(self.router.call("POST", "/api/games/999/reviewed", {})[0], 200)
        self.router.call("POST", f"/api/games/{lost}/delete", {})
        self.assertEqual(self.db.scalar("SELECT COUNT(*) FROM reviews"), 0)

    @unittest.skipUnless(STOCKFISH, "Stockfish not available")
    def test_judging_a_move_says_what_it_does(self):
        board = chess.Board()
        board.push_san("e4")
        previous = {"fen": chess.STARTING_FEN, "uci": "e2e4"}
        status, data = self.router.call("POST", "/api/judge", {"fen": board.fen(), "uci": "e7e5", "previous": previous})
        self.assertEqual(status, 200, data)
        self.assertIn("pawn in the centre", data["does"])
        self.assertIn("threats", data)
        bad = {"fen": chess.STARTING_FEN, "uci": "e2e5"}
        self.assertNotEqual(self.router.call("POST", "/api/judge", {"fen": board.fen(), "uci": "e7e5", "previous": bad})[0], 200)

class ClockCommentTests(unittest.TestCase):
    def test_clock_times_are_read_whatever_the_chess_library_calls_the_comment(self):
        import io
        import chess.pgn
        game = chess.pgn.read_game(io.StringIO("1. e4 { [%clk 0:09:58] } e5 { [%clk 0:09:57.5] } 2. Nf3 *"))
        found = [analysis.parse_clock(analysis.node_comment(n)) for n in game.mainline()]
        self.assertEqual(found, [598.0, 597.5, None])


class GradeBandTests(unittest.TestCase):
    """The loss bands, in win-chance points. Chess.com's help article is reported to give 0.02, 0.05, 0.10 and 0.20
    expected points (unconfirmed first-hand); Mistake starts at 7 here because on the labels in
    data/chesscom_reviews.json that catches more of their errors with our engine's numbers."""

    def test_the_bands_and_their_edges(self):
        # Source: the search tool's summary of support.chess.com article 8572705 (the page itself is behind a bot check).
        grade = analysis.grade_for_loss
        expected = [(0, "excellent"), (1.99, "excellent"), (2, "good"), (4.99, "good"), (5, "inaccuracy"),
                    (6.99, "inaccuracy"), (7, "mistake"), (19.99, "mistake"), (20, "blunder"), (100, "blunder")]
        for loss, name in expected:
            self.assertEqual(grade(loss), name, loss)

    def test_accuracy_falls_as_the_loss_grows(self):
        values = [move_accuracy(x) for x in (0, 2, 5, 10, 20, 50, 100)]
        self.assertEqual(values[0], 100.0)
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertGreaterEqual(values[-1], 0.0)

    def test_the_engines_choice_is_great_only_when_it_is_the_only_good_move(self):
        board, move = chess.Board(), chess.Move.from_uci("e2e4")
        top = lambda **o: analysis.top_grade(board, move, **{"is_best": True, "win_after": 50, "gap": 0.0, "recapture": False, **o})
        self.assertEqual(top(), "best")
        self.assertEqual(top(is_best=False), "excellent")
        self.assertEqual(top(gap=15), "great")
        self.assertEqual(top(gap=14.9), "best")
        self.assertEqual(top(gap=40, recapture=True), "best")  # taking back is not praised
        self.assertEqual(top(gap=40, win_after=29), "best")    # an only move in a lost game is not "great"


if __name__ == "__main__":
    unittest.main()
