"""Ask the coach: what it understands, what it remembers and the positions it opens."""

import json
import unittest

from coach import chat
from coach.api import App, Router
from coach.db import now

from .test_coach import TempDB

HUNG = {"loss": 30, "grade": "blunder", "mistake_type": "tactical", "motifs": '["hung_piece"]',
        "details": '{"lost_piece": "knight", "lost_square": "d5"}', "win_before": 85, "win_after": 20}


class Games(TempDB):
    def populate(self):
        for n in range(12):
            gid = self.add_game(n, end=now() - n * 1800, result="loss" if n % 3 else "win")
            for ply in range(40):
                self.add_move(gid, ply, **(HUNG if ply % 8 == 1 else {}))
        self.db.bump()


class AskTests(Games):
    def setUp(self):
        super().setUp()
        self.populate()

    def ask(self, text, context=None):
        """Ask as the app does, so that the answer is remembered."""
        reply = chat.answer(self.db, text, context)
        self.db.insert("chat", {"ts": now(), "role": "you", "text": text, "data": "{}"})
        self.db.insert("chat", {"ts": now(), "role": "coach", "text": reply["text"],
                                "data": json.dumps({k: reply[k] for k in ("links", "actions", "follow", "topic")})})
        return reply

    def test_it_answers_a_question_about_accuracy(self):
        reply = self.ask("what is my accuracy?")
        self.assertIn("**60.0%**", reply["text"])
        self.assertIn("last 10 games", reply["text"])
        self.assertIn("Over all 12 analysed games", reply["text"])
        self.assertNotIn("in the 2 before", reply["text"])  # too few earlier games to compare

    def test_every_suggestion_is_understood(self):
        for question in chat.SUGGESTIONS:
            with self.subTest(question):
                self.assertNotIn("not sure what you are asking", self.ask(question)["text"])

    def test_questions_reach_the_right_answer(self):
        for question, expected in (
                ("hey coach", "Where you stand"), ("How am I doing?", "Where you stand"),
                ("why do i keep losing", "losses**"), ("Why do I lose won games?", "did not win"),
                ("how do i stop blundering", "blunders a game"), ("Do I hang pieces?", "Hanging pieces cost you"),
                ("what am i good at", "your opponents"), ("do i tilt?", "back to back"), ("what's a skewer?", "**Skewer**"),
                ("what is my rating", "900"), ("what can you do", "Ask in your own words"),
                ("how do i do against higher rated players", "both ratings"), ("am i getting better", "last"),
                ("my biggest blunders", "costliest move"), ("how do i play as black", "As **black**"),
                ("asdf qwerty", "not sure what you are asking")):
            with self.subTest(question):
                self.assertIn(expected.lower(), self.ask(question)["text"].lower())

    def test_typos_are_forgiven(self):
        self.assertEqual(chat._read("How do I stop blundring in the endgmae?"), "how do i stop blundering in the endgame")
        self.assertEqual(chat._read("what should i do about exchanging while changing"),
                         "what should i do about exchanging while changing")
        self.assertIn("blunders a game", self.ask("my blundres")["text"])

    def test_more_examples_and_how_to_fix(self):
        first = self.ask("Do I hang pieces?")
        self.assertEqual(len(first["links"]), chat.SHOWN)
        self.assertEqual(first["follow"][:2], [chat.MORE, chat.FIX])
        second = self.ask("show me more")
        self.assertIn("Examples 6 to 10", second["text"])
        self.assertFalse({(l["game_id"], l["ply"]) for l in first["links"]} & {(l["game_id"], l["ply"]) for l in second["links"]})
        fix = self.ask(chat.FIX)
        self.assertIn("How to work on hanging pieces", fix["text"])
        self.assertIn("#/drills/pair", [a["href"] for a in fix["actions"]])

    def test_the_end_of_the_examples(self):
        self.ask("Do I hang pieces?")
        seen = 1
        while chat.MORE in self.ask("more")["follow"]:
            seen += 1
            self.assertLess(seen, 10)
        self.assertEqual(self.ask("more")["text"], "That was all of them.")

    def test_why_and_this_game_follow_the_last_answer(self):
        first = self.ask("Why do I keep losing?")
        why = self.ask("why?")
        self.assertEqual((why["links"][0]["game_id"], why["links"][0]["ply"]),
                         (first["links"][0]["game_id"], first["links"][0]["ply"]))
        self.assertIn("Evaluation", why["text"])
        review = self.ask("Review this game")
        self.assertEqual(review["links"][0]["game_id"], first["links"][0]["game_id"])


class AskRouteTests(Games):
    def setUp(self):
        super().setUp()
        self.app = App(self.dir)
        self.router = Router(self.app)
        self.db.close()
        self.db = self.app.db
        self.populate()

    def tearDown(self):
        self.app.close()
        super().tearDown()

    def test_opening_a_position(self):
        gid = self.db.scalar("SELECT id FROM games LIMIT 1")
        # The shared fixture puts every move on the starting position; give this one a legal turn.
        self.db.execute("UPDATE moves SET color='white' WHERE game_id=? AND ply=1", (gid,))
        self.db.execute("UPDATE games SET user_color='white' WHERE id=?", (gid,))
        status, data = self.router.call("GET", f"/api/chat/moment/{gid}/1")
        self.assertEqual(status, 200, data)
        self.assertTrue(data["practise"])
        self.assertIn("d2d4", data["legal"])
        self.assertEqual(self.router.call("GET", f"/api/chat/moment/{gid}/999")[0], 404)

    def test_an_empty_chat_opens_with_where_you_stand(self):
        _, data = self.router.call("GET", "/api/chat")
        self.assertIn("Where you stand", data["briefing"]["text"])
        _, data = self.router.call("POST", "/api/chat", {"text": "do i hang pieces"})
        self.assertIsNone(data["briefing"])
        self.assertEqual(data["messages"][-1]["data"]["topic"]["theme"], "hanging")
        _, data = self.router.call("POST", "/api/chat/clear", {})
        self.assertTrue(data["briefing"])

class AskWithNothingTests(TempDB):
    def test_no_games(self):
        for question in ("hello", "why do i keep losing", "show me more"):
            self.assertIn("any analysed games", chat.answer(self.db, question)["text"])
        self.assertIn("**Fork**", chat.answer(self.db, "what is a fork")["text"])


if __name__ == "__main__":
    unittest.main()
