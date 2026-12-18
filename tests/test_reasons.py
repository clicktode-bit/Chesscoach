"""reasons.py decides why a costly move is costly. These pin down its helpers and its main cases."""

import unittest

import chess

from coach import reasons


def row(board, uci, best_uci, phase="middlegame"):
    return {"uci": uci, "best_uci": best_uci, "best_san": board.san(chess.Move.from_uci(best_uci)), "phase": phase}


class HelperTest(unittest.TestCase):
    def test_traded_counts_material_for_one_side(self):
        start = chess.Board("4k3/8/8/3p4/8/8/8/3QK3 w - - 0 1")
        end = start.copy()
        end.push_san("Qxd5+")
        net, gave, got = reasons._traded(start, end, chess.WHITE)
        self.assertEqual((net, gave, got), (1, {}, {chess.PAWN: 1}))
        net, gave, got = reasons._traded(start, end, chess.BLACK)
        self.assertEqual((net, gave, got), (-1, {chess.PAWN: 1}, {}))

    def test_traded_sees_a_piece_lost_for_nothing(self):
        start = chess.Board("1b2k3/8/8/8/8/8/8/R3K3 w - - 0 1")
        end = chess.Board("4k3/b7/8/8/8/8/8/4K3 w - - 0 1")  # the rook is gone and the bishop stands on a7
        net, gave, got = reasons._traded(start, end, chess.WHITE)
        self.assertLess(net, 0)
        self.assertEqual(gave, {chess.ROOK: 1})

    def test_words(self):
        self.assertEqual(reasons._words({chess.ROOK: 1}), "a rook")
        self.assertEqual(reasons._words({chess.KNIGHT: 2}), "two knights")

    def test_pawn_structure(self):
        board = chess.Board("4k3/8/8/8/3P4/P7/P7/4K3 w - - 0 1")
        self.assertEqual(reasons._doubled(board, chess.WHITE), {0})
        self.assertEqual(set(reasons._isolated(board, chess.WHITE)), {0, 3})  # a-pawns and the d-pawn have no neighbours
        self.assertEqual(reasons._doubled(board, chess.BLACK), set())

    def test_passed_pawns(self):
        board = chess.Board("4k3/8/8/4P3/8/8/8/4K3 w - - 0 1")
        self.assertIn(4, reasons._passers(board, chess.WHITE))
        blocked = chess.Board("4k3/4p3/8/4P3/8/8/8/4K3 w - - 0 1")
        self.assertNotIn(4, reasons._passers(blocked, chess.WHITE))

    def test_open_file_next_to_a_cornered_king(self):
        board = chess.Board("4k3/8/8/8/8/8/5P1P/6K1 w - - 0 1")  # no g-pawn
        self.assertEqual(reasons._open_by_king(board, chess.WHITE), {6})
        self.assertEqual(reasons._open_by_king(chess.Board("4k3/8/8/8/8/8/PPPPPPPP/4K3 w - - 0 1"), chess.WHITE), set())

    def test_rooks_on_the_second_rank(self):
        board = chess.Board("4k3/8/8/8/8/8/r6r/4K3 w - - 0 1")
        self.assertEqual(reasons._second_rank_rooks(board, chess.WHITE), 2)
        self.assertEqual(reasons._second_rank_rooks(board, chess.BLACK), 0)

    def test_settled_stops_at_a_quiet_position(self):
        board = chess.Board()
        end, moves = reasons.settled(board, ["e2e4", "e7e5", "g1f3"])
        self.assertEqual(len(moves), 3)
        self.assertEqual(end.piece_at(chess.F3).piece_type, chess.KNIGHT)

    def test_settled_ignores_illegal_moves_and_empty_lines(self):
        self.assertIsNone(reasons.settled(chess.Board(), []))
        end, moves = reasons.settled(chess.Board(), ["e2e4", "e2e4"])  # the second is illegal
        self.assertEqual(len(moves), 1)


class FindTest(unittest.TestCase):
    def test_a_piece_given_away_is_named(self):
        board = chess.Board("1b2k3/8/8/8/8/8/8/R3K3 w - - 0 1")
        said, lesser = reasons.find(row(board, "a1a7", "e1d2", "endgame"), board, ["b8a7"], ["Bxa7"],
                                    lambda n: "Ra7 Bxa7", ["e1d2"], [], True)
        self.assertTrue(said and said[0].startswith("In the expected line you come out a rook down"), said)
        said, _ = reasons.find(row(board, "a1a7", "e1d2", "endgame"), board, ["b8a7"], ["Bxa7"],
                               lambda n: "Ra7 Bxa7", ["e1d2"], [], False)
        self.assertTrue(said[0].startswith("In the expected line they come out"), said)

    def test_a_chance_that_went_begging(self):
        board = chess.Board("4k3/8/8/3p4/8/8/8/3QK3 w - - 0 1")  # Qxd5+ wins a pawn; Kf1 does not
        said, _ = reasons.find(row(board, "e1f1", "d1d5", "endgame"), board, ["e8e7"], ["Ke7"],
                               lambda n: "Kf1 Ke7", ["d1d5", "e8e7"], [], True)
        self.assertTrue(any("lets a chance go" in s for s in said), said)

    def test_king_left_in_the_middle(self):
        board = chess.Board()
        for san in "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d3 d6".split():
            board.push_san(san)
        said, _ = reasons.find(row(board, "h2h3", "e1g1"), board, ["a7a6"], ["a6"], lambda n: "h3 a6", ["e1g1", "a7a6"], [], True)
        self.assertTrue(any("king in the middle" in s for s in said), said)

    def test_a_quiet_equal_move_gets_no_invented_reason(self):
        board = chess.Board()
        said, lesser = reasons.find(row(board, "e2e4", "d2d4", "opening"), board, ["e7e5"], ["e5"], lambda n: "e4 e5",
                                    ["d2d4", "d7d5"], [], True)
        self.assertEqual((said, lesser), ([], []))

    def test_at_most_two_reasons(self):
        board = chess.Board("1b2k3/8/8/8/8/8/8/R3K3 w - - 0 1")
        said, lesser = reasons.find(row(board, "a1a7", "e1d2", "endgame"), board, ["b8a7"], ["Bxa7"],
                                    lambda n: "Ra7 Bxa7", ["e1d2"], [], True)
        self.assertLessEqual(len(said), reasons.MOST)
        self.assertLessEqual(len(lesser), reasons.MOST)


if __name__ == "__main__":
    unittest.main()
