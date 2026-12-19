"""The coach's overview of one game: how it went, where it turned and what to take from it."""

from __future__ import annotations

import json

from . import chat, explain, tactics

AHEAD, BEHIND = 65.0, 35.0   # your winning chances: clearly better / clearly worse
KEY_MOMENTS = 6
COSTLY = 10.0
PHASES = ("opening", "middlegame", "endgame")


def _mine(row: dict, win: float) -> float:
    """Your winning chances, given a figure stored from the mover's side."""
    return win if row["is_user"] else 100.0 - win


def _band(win: float) -> int:
    return 1 if win >= AHEAD else -1 if win <= BEHIND else 0


def _label(row: dict) -> str:
    return f"{row['move_number']}{'.' if row['color'] == 'white' else '...'} {row['san']}"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _share(some: list, costly: list) -> str:
    """"Your one costly move" or "3 of your 7 costly moves"."""
    return "your one costly move" if len(costly) == 1 else f"{len(some)} of your {len(costly)} costly moves"


def _headline(game: dict, rows: list[dict]) -> str:
    result = {"win": "You won", "loss": "You lost", "draw": "A draw"}.get(game["result"], "Your game")
    how = {"checkmate": " by checkmate", "resignation": " by resignation", "time": " on time",
           "abandonment": " by abandonment"}.get(game["termination"], "")
    if game["result"] == "draw":
        how = ""
    return f"{result}{how} as {game['user_color'].capitalize()} in {_plural(rows[-1]['move_number'], 'move')}"


def _moment(row: dict) -> dict:
    before, after = _mine(row, row["win_before"]), _mine(row, row["win_after"])
    a, b = explain.standing(before), explain.standing(after)
    grade = explain.GRADE_TEXT.get(row["grade"], row["grade"]).lower()
    who = "Your" if row["is_user"] else "Your opponent's"
    text = f"{who} {grade}: " + (f"you went from {a} to {b}." if a != b else f"you stayed {b}, but it cost {round(row['loss'])} winning chances.")
    return {"ply": row["ply"], "title": _label(row), "grade": row["grade"], "mine": bool(row["is_user"]), "text": text}


def _turning_points(rows: list[dict]) -> list[dict]:
    bad = [r for r in rows if r["loss"] >= COSTLY]
    turned = [r for r in bad if _band(_mine(r, r["win_before"])) != _band(_mine(r, r["win_after"]))]
    chosen = sorted(turned, key=lambda r: -r["loss"])[:KEY_MOMENTS]
    if len(chosen) < 3:
        rest = sorted((r for r in bad if r not in chosen), key=lambda r: -r["loss"])
        chosen += rest[:3 - len(chosen)]
    brilliant = [r for r in rows if r["is_user"] and r["grade"] == "brilliant"][:2]
    moments = [_moment(r) for r in chosen]
    moments += [{"ply": r["ply"], "title": _label(r), "grade": r["grade"], "mine": True,
                 "text": "Your brilliant move: a sacrifice that works."} for r in brilliant]
    return sorted(moments, key=lambda m: m["ply"])


def _accuracy(rows: list[dict]) -> float | None:
    values = [r["accuracy"] for r in rows if r["accuracy"] is not None]
    return round(sum(values) / len(values)) if len(values) >= 3 else None


def opening_record(db, game: dict) -> str:
    """How often you have played this opening with this colour, and how it went (Chess.com's review shows the same)."""
    if not game.get("opening"):
        return ""
    results = {r["result"]: r["n"] for r in db.query(
        "SELECT result, COUNT(*) AS n FROM games WHERE opening=? AND user_color=? AND platform<>'sparring' GROUP BY result", (game["opening"], game["user_color"]))}
    total = sum(results.values())
    if total < 2:
        return ""
    return (f"You have played the {game['opening']} as {game['user_color'].capitalize()} {total} times: "
            f"{results.get('win', 0)} won, {results.get('draw', 0)} drawn, {results.get('loss', 0)} lost.")


def build(game: dict, rows: list[dict]) -> dict | None:
    """`rows` are the analysed moves of the game, in order."""
    if not rows:
        return None
    story: list[str] = []

    book = 0
    for r in rows:
        if r["grade"] != "book":
            break
        book += 1
    opening = [r for r in rows if r["phase"] == "opening"]
    if opening:
        end = opening[-1]
        stand = explain.standing(_mine(end, end["win_after"]))
        known = f" Known theory lasted to move {rows[book - 1]['move_number']}." if book >= 4 else ""
        if len(opening) < len(rows):
            story.append(f"**Opening:** {game['opening'] or 'unnamed'}.{known} When it ended you were **{stand}**.")
        else:
            story.append(f"**Opening:** {game['opening'] or 'unnamed'}.{known} The game never got past it: you finished **{stand}**.")

    was_winning = next((r for r in rows if r["move_number"] >= 8 and _mine(r, r["win_before"]) >= 85), None)
    was_lost = next((r for r in rows if r["move_number"] >= 8 and _mine(r, r["win_before"]) <= 15), None)
    changes, previous = 0, 0
    for r in rows:
        band = _band(_mine(r, r["win_after"]))
        if band and previous and band != previous:
            changes += 1
        previous = band or previous
    if changes >= 3:
        story.append(f"**A swinging game:** the advantage changed hands {changes} times.")
    if was_winning and game["result"] != "win":
        story.append(f"**The one that got away:** you were winning at move {was_winning['move_number']} and did not convert it.")
    elif was_lost and game["result"] != "loss":
        ending = "still won" if game["result"] == "win" else "held the draw"
        story.append(f"**Great fight:** your position was lost at move {was_lost['move_number']} and you {ending}.")
    elif was_winning and game["result"] == "win" and changes < 3:
        story.append(f"**Converted:** you were winning from around move {was_winning['move_number']} and brought it home.")

    gifts = punished = 0
    for gift, answer in zip(rows, rows[1:]):
        if not gift["is_user"] and gift["loss"] >= 20 and answer["is_user"]:
            gifts += 1
            punished += answer["loss"] < COSTLY
    if gifts:
        story.append(f"**Chances given to you:** your opponent made {_plural(gifts, 'serious mistake')}; "
                     f"you answered {punished} of them well.")

    mine = [r for r in rows if r["is_user"]]
    costly = [r for r in mine if r["loss"] >= COSTLY]
    fast = [r for r in costly if r["time_spent"] is not None and r["time_spent"] <= 5 and (r["clock"] or 0) > 60]
    pressed = [r for r in costly if r["time_pressure"]]
    if fast:
        story.append(f"**Speed:** {_share(fast, costly)} took 5 seconds or less with time to spare.")
    elif pressed:
        story.append(f"**Clock:** {_share(pressed, costly)} came in time trouble.")
    if not costly:
        story.append("**Clean:** you made no serious mistake in this game.")

    phases = []
    for phase in PHASES:
        you = _accuracy([r for r in mine if r["phase"] == phase])
        them = _accuracy([r for r in rows if not r["is_user"] and r["phase"] == phase])
        if you is not None:
            phases.append({"phase": phase, "you": you, "them": them})

    lesson = None
    if costly:
        worst = max(costly, key=lambda r: r["loss"])
        theme = tactics.theme_of(json.loads(worst["motifs"] or "[]"), worst["phase"])
        theme = theme if theme in chat.ADVICE else "defence"
        name, tips, places = chat.ADVICE[theme]
        lesson = {"title": f"Take from this game: {name}", "tip": tips[0], "ply": worst["ply"], "move": _label(worst),
                  "links": [{"label": label, "href": href} for label, href in places]}

    return {
        "headline": _headline(game, rows), "story": story, "moments": _turning_points(rows), "phases": phases, "lesson": lesson,
        "mistakes": [r["ply"] for r in costly if r["uci"] != r["best_uci"]],
    }
