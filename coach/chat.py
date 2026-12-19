"""Ask the coach: questions answered from your own analysed games.

This is a local question router over your data, not a language model. Every answer is built
from stored engine results and links to the positions behind it. It forgives typos, remembers
what it was just talking about, and says how to work on what it finds.
"""

from __future__ import annotations

import difflib
import json
import re

import chess

from . import cards, explain, openings, peers, plan, profile, progress, report, tactics
from .db import DB, day_add, now, today
from .profile import AREA_LABELS, example, game_label

SUGGESTIONS = (
    "What should I work on?",
    "Why do I keep losing?",
    "How do I stop blundering?",
    "Review my last game",
    "What am I good at?",
    "How are my openings?",
    "Do I have time trouble?",
    "Why do I lose won games?",
    "Do I tilt after a loss?",
    "What separates me from stronger players?",
)

SHOWN = 5      # positions listed under one answer; "show more" pages through the rest
POOL = 20
PHASES = ("opening", "middlegame", "endgame")
FIX = "How do I fix that?"
MORE = "Show more examples"

# theme -> (name, what to do, where to practise)
ADVICE = {
    "hanging": ("hanging pieces", (
        "Before you let go of a piece, ask who attacks the square it is going to and who defends it.",
        "After every move of your opponent, look at what that move now attacks.",
        "Also check the piece you are leaving behind: what did your moved piece stop defending?"),
        (("Pick the safe move", "#/drills/pair"), ("Hanging piece puzzles", "#/puzzles/hanging"))),
    "fork": ("forks", (
        "Look for two of your pieces, or a piece and the king, that one enemy knight or queen move could hit together.",
        "Before your move, check every enemy knight move that gives check.",
        "For your own chances, try every checking move first and see what else it touches."),
        (("Fork puzzles", "#/puzzles/fork"), ("Board vision", "#/drills/vision"))),
    "pin": ("pins and skewers", (
        "Be wary when two of your pieces stand on one line with an enemy bishop, rook or queen.",
        "Step your king or queen off that line before it matters.",
        "A pinned piece defends nothing: count it out when you count defenders."),
        (("Pin puzzles", "#/puzzles/pin"),)),
    "discovered": ("discovered attacks", (
        "Notice enemy bishops, rooks and queens that point at you through one of their own pieces.",
        "Ask what happens when the piece in front moves away with a threat of its own."),
        (("Discovered attack puzzles", "#/puzzles/discovered"),)),
    "mate": ("checkmates", (
        "Look at every check, yours and theirs, before anything else.",
        "While queens or rooks are on the board, give your king an escape square before you need it.",
        "Learn the shapes: back rank, smothered, Arabian. Seen once, they stand out."),
        (("Mate patterns", "#/drills/mates"), ("Mate puzzles", "#/puzzles/mate"))),
    "material": ("winning and losing material", (
        "Before an exchange, count attackers and defenders, cheapest first, to the very end.",
        "Look one move past the last recapture: is anything else left loose?",
        "Check forcing replies (checks, captures, threats) after your intended move."),
        (("Material puzzles", "#/puzzles/material"), ("Pick the safe move", "#/drills/pair"))),
    "defence": ("meeting threats", (
        "Start each turn with their idea: if you could pass, what would they play?",
        "When under attack, look first for captures of the attacker, then blocks, then king moves.",
        "A defence that also attacks something is usually the one to choose."),
        (("Stop the threat", "#/drills/threat"),)),
    "endgame": ("endgames", (
        "Bring the king forward as soon as the queens are gone.",
        "Make a passed pawn, and put rooks behind passed pawns, yours or theirs.",
        "Do not hurry: improve the worst piece before you push."),
        (("Endgame essentials", "#/drills/endgames"), ("Endgame puzzles", "#/puzzles/endgame"))),
    "opening": ("the opening", (
        "Take a share of the centre, develop knights and bishops, castle, then connect the rooks.",
        "Do not move one piece twice or bring the queen out early without a reason.",
        "After each game, find the first move you were unsure of and learn the better one."),
        (("Opening fixer", "#/drills/openings"), ("Opening table", "#/home/openings"))),
    "positional": ("quiet moves", (
        "When nothing is forced, find your worst placed piece and improve it.",
        "Before a pawn move, name the squares it leaves behind for good.",
        "Ask which single exchange would help you and which would help them."),
        (("Best move, no hints", "#/drills/find"),)),
    "tactics": ("tactics", (
        "Go through checks, captures and threats for both sides, in that order.",
        "Work out forcing lines to a quiet position before judging them.",
        "Ten puzzles solved carefully teach more than fifty guessed."),
        (("Puzzles for your weak spots", "#/puzzles/tactics"), ("Best move, no hints", "#/drills/find"))),
    "won": ("converting won games", (
        "When you are winning, stop and ask what your opponent's one chance is. Prevent it first.",
        "Trade pieces rather than pawns, and keep your king covered.",
        "Take the simple win over the pretty one."),
        (("Win the won game", "#/drills/play"), ("Endgame essentials", "#/drills/endgames"))),
    "time": ("the clock", (
        "Play the opening quickly and save time for the middlegame.",
        "Spend it where there are checks, captures or a real choice; move briskly elsewhere.",
        "Keep a reserve: under a tenth of your clock, play safe moves."),
        (("Clock sense", "#/drills/clock"),)),
    "blunders": ("blunders", (
        "What does their last move attack or allow?",
        "Is the square you are going to safe, and what did your piece stop defending?",
        "Which checks and captures will they have once you have moved?"),
        (("Pick the safe move", "#/drills/pair"), ("Blunder cards", "#/cards"))),
    "tilt": ("tilt", (
        "After two losses in a row, stop for at least fifteen minutes.",
        "Before the next game, look at the one move that decided the last one.",
        "Decide how many games you will play before you start."),
        (("Look at my cards instead", "#/cards"),)),
}

GLOSSARY = {
    "discovered attack": ("A piece moves out of the way and uncovers an attack by the piece behind it. The moving piece is free to make a second threat.", "discovered"),
    "back rank": ("A king stuck behind its own pawns on the first rank can be mated by a rook or queen arriving there.", "mate"),
    "passed pawn": ("A pawn with no enemy pawn in front of it or on the files beside it. In endgames it often decides.", "endgame"),
    "hanging piece": ("A piece that can be taken for nothing, or for less than it is worth.", "hanging"),
    "zwischenzug": ("An in-between move: instead of the expected recapture, a stronger threat or check comes first.", "tactics"),
    "zugzwang": ("Having to move when every move makes your position worse. It mostly happens in endgames.", "endgame"),
    "opposition": ("Two kings facing each other with one square between them. The side that does not have to move holds the opposition.", "endgame"),
    "development": ("Getting knights and bishops off their starting squares to useful ones, and the king to safety.", "opening"),
    "skewer": ("An attack on a valuable piece that has to move, leaving the piece behind it to be taken.", "pin"),
    "fork": ("One piece attacking two or more things at once. Knights do it best, but any piece can.", "fork"),
    "pin": ("A piece that cannot, or should not, move because something more valuable stands behind it.", "pin"),
    "tempo": ("One turn. Gaining a tempo means making a useful move that forces your opponent to spend theirs answering.", "opening"),
}

# Words the questions are recognised by. A near miss of one of these is read as that word.
VOCAB = (
    "against", "ahead", "attack", "better", "biggest", "black", "blunder", "blunders", "blundering", "brilliant",
    "calculation", "checkmate", "clock", "convert", "conversion", "daily", "defence", "defend", "defense",
    "discovered", "endgame", "endgames", "ending", "examples", "explain", "flagging", "focus", "forks",
    "forking", "frustrated", "games", "getting", "hanging", "higher", "improve", "improved", "improving",
    "latest", "losing", "lower", "material", "middlegame", "mistake", "mistakes", "opening", "openings",
    "opponents", "players", "positional", "practice", "practise", "progress", "rating", "recent", "repertoire",
    "review", "should", "skewer", "strategy", "strength", "strengths", "stronger", "strongest", "study",
    "tactic", "tactics", "threat", "threats", "tilting", "today", "train", "training", "trouble", "weaker",
    "weakness", "white", "winning", "worst",
)
# Everyday words that sit one letter away from one of the above.
KEEP = frozenset((
    "about", "after", "again", "being", "board", "bread", "check", "chess", "clear", "close", "coach", "could",
    "doing", "dropped", "drops", "every", "first", "going", "great", "haven", "later", "latter", "learn", "least",
    "leave", "level", "light", "lines", "loose", "might", "never", "night", "often", "other", "piece", "pinned",
    "place", "plays", "player", "quite", "right", "start", "still", "their", "there", "these", "thing", "think",
    "those", "tired", "trade", "trained", "under", "where", "which", "while", "worse", "would", "write",
    "power", "tower", "blank", "slack", "block", "blocks", "blocked", "click", "treat", "brain", "depend", "depends", "exchange",
    "exchanged", "exchanges", "exchanging", "trading", "traded", "trades", "gaming", "taking", "making", "giving", "betting", "letting", "setting",
    "sitting", "hitting", "heading", "ranging", "banging", "changing", "charging", "wining", "mating", "dating",
))


def _read(text: str, extra=()) -> str:
    """The question in plain lower case, with misspelt chess words put right."""
    q = text.strip().lower().replace("’", "'")
    q = re.sub(r"\b(what|how|why|where|that|it)'?s\b", r"\1 is", q)
    q = re.sub(r"[?!.,;:]+(\s|$)", r"\1", q).strip()
    vocab = set(VOCAB) | set(extra)

    def fix(match):
        word = match.group(0)
        if len(word) < 5 or word in vocab or word in KEEP:
            return word
        near = difflib.get_close_matches(word, vocab, 1, 0.8)
        return near[0] if near else word

    return re.sub(r"[a-z]+", fix, q)


def _links(examples, limit=POOL):
    out = []
    for e in examples[:limit]:
        dots = "." if e["color"] == "white" else "..."
        out.append({"label": f"{e['move_number']}{dots} {e['san']} · {e['game']}", "game_id": e["game_id"], "ply": e["ply"],
                    "board": True})
    return out


def _game_link(label, game_id):
    return {"label": label, "game_id": game_id, "ply": 0, "board": False}


def _reply(text, links=None, actions=None, follow=None, theme=None):
    return {"text": text, "links": links or [], "actions": actions or [], "follow": list(follow or []), "theme": theme}


def _no_data():
    return _reply("I do not have any analysed games yet. Link your Chess.com or Lichess account, "
                  "or import a PGN, and I will answer from your own games.",
                  actions=[{"label": "Add games", "href": "#/settings"}])


def _drill(theme):
    return {"label": f"Drill {tactics.THEME_LABELS.get(theme, theme).lower()}", "href": f"#/puzzles/{theme}"}


def _tip(theme):
    return f"**Try this:** {ADVICE[theme][1][0]}" if theme in ADVICE else ""


def _plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _losses(n):
    return f"{n} loss" if n == 1 else f"{n} losses"


def _score(games):
    return round(100 * sum({"win": 1, "draw": 0.5}.get(g["result"], 0) for g in games) / len(games))


def _record(games):
    w = sum(g["result"] == "win" for g in games)
    d = sum(g["result"] == "draw" for g in games)
    return f"{w} won, {d} drawn, {len(games) - w - d} lost"


def _accuracy(games):
    values = [g["user_accuracy"] for g in games if g["user_accuracy"] is not None]
    return round(sum(values) / len(values), 1) if values else None


def _real(games):
    """Games against people; practice games only when there is nothing else."""
    return [g for g in games if g["platform"] != "sparring"] or games


def _recent_first(pairs):
    return sorted(pairs, key=lambda gm: (-(gm[0]["end_time"] or 0), -gm[1]["loss"]))


def _theme(m):
    return tactics.theme_of(json.loads(m["motifs"] or "[]"), m["phase"])


def _most(items):
    counts: dict = {}
    for item in items:
        counts[item] = counts.get(item, 0) + 1
    if not counts:
        return None, 0
    top = max(counts, key=counts.get)
    return top, counts[top]


def briefing(db, prof=None):
    """Where you stand right now: the opening message, and the answer to "how am I doing?"."""
    prof = prof or profile.compute(db)
    if not prof["games"]:
        return _no_data()
    games, _ = profile.load(db)
    games = _real(games)
    recent, before = games[-10:], games[-20:-10]
    line = f"Your last {_plural(len(recent), 'game')}: {_record(recent)}"
    acc = _accuracy(recent)
    if acc is not None:
        line += f", accuracy {acc}%"
        old = _accuracy(before) if len(before) >= 5 else None
        if old is not None:
            line += f" (the {len(before)} before: {old}%)"
    lines = ["**Where you stand**", line + "."]
    if prof["order"]:
        lines.append(f"Biggest leak: **{AREA_LABELS[prof['order'][0]].lower()}**.")
    if prof["fingerprint"]:
        f = prof["fingerprint"][0]
        lines.append(f"What repeats most: **{f['title']}** ({f['count']} times).")
    due = cards.stats(db, today())["due"]
    if due:
        lines.append(f"{_plural(due, 'blunder card')} waiting today.")
    lines.append("Ask me anything about your games, or pick a question below.")
    return _reply("\n".join(lines), actions=[{"label": "Open today's plan", "href": "#/today"}],
                  follow=["Why do I keep losing?", "How do I stop blundering?", "What am I good at?", "Review my last game"])


def accuracy_report(db):
    """Average accuracy lately, against the games before."""
    games, _ = profile.load(db)
    games = [g for g in _real(games) if g["user_accuracy"] is not None]
    if not games:
        return _no_data()
    recent, before = games[-10:], games[-20:-10]
    line = f"Your accuracy over your last {_plural(len(recent), 'game')} is **{_accuracy(recent)}%**"
    if len(before) >= 5:
        line += f", against {_accuracy(before)}% in the {len(before)} before"
    line += f". Over all {len(games)} analysed games it is {_accuracy(games)}%."
    return _reply(line + "\nAccuracy says how close your moves were to the engine's choices, from 0 to 100. "
                  "Chess.com's own number can differ by a few points.",
                  follow=["How am I improving?", "Where do I blunder?", "Review my last game"])


def work_on(db, prof):
    if not prof["order"]:
        return _reply("I need a few more analysed games before I can rank your weaknesses.",
                      follow=["Review my last game"])
    areas = {a["id"]: a for a in prof["areas"]}
    top = areas[prof["order"][0]]
    lines = [f"Start with **{top['label'].lower()}**. You lose {top['rate']} {top['unit']}; your opponents lose {top['benchmark']}."]
    if top["verdict"] != "worse than":
        lines.append(f"You are {top['verdict']} them here, but it is where most of your points go, so there is the most to win.")
    if len(prof["order"]) > 1:
        second = areas[prof["order"][1]]
        lines.append(f"Next in line: {second['label'].lower()} ({second['rate']} vs {second['benchmark']}).")
    if prof["fingerprint"]:
        f = prof["fingerprint"][0]
        lines.append(f"The clearest pattern: **{f['title']}** ({f['count']} times in {f['games']} games).")
    theme = _area_theme(top["id"])
    lines += [_tip(theme), "The moments that cost the most:"]
    puzzle = plan.puzzle_theme(top["id"], "standard", prof)
    return _reply("\n".join(lines), _links(top["examples"]),
                  [{"label": "Open today's plan", "href": "#/today"}, _drill(puzzle)], [FIX], theme)


def _area_theme(area):
    return {"opening": "opening", "tactics": "tactics", "strategy": "positional", "endgame": "endgame", "time": "time"}[area]


def won_games(db, prof, phase=None):
    games, by_game = profile.load(db)
    cases = []
    for g in games:
        if g["result"] == "win":
            continue
        mine = [m for m in by_game[g["id"]] if m["is_user"]]
        peak = next((m for m in mine if m["win_before"] >= 80 and m["move_number"] >= 8 and (phase is None or m["phase"] == phase)), None)
        if not peak:
            continue
        later = [m for m in mine if m["ply"] >= peak["ply"]]
        slip = max(later, key=lambda m: m["loss"])
        cases.append((g, slip))
    kind = phase or "game"
    if not cases:
        return _reply(f"I cannot find any winning {kind}s that you failed to win in your analysed games. That is a strength.",
                      follow=["Why do I keep losing?", "What should I work on?"])
    where = f" {kind}{'s' if len(cases) != 1 else ''}"
    cases.sort(key=lambda c: -(c[0]["end_time"] or 0))
    on_time = sum(1 for g, _ in cases if g["termination"] == "time")
    pressured = sum(1 for _, m in cases if m["time_pressure"])
    top, count = _most(tactics.theme_of(json.loads(m["motifs"] or "[]"), m["phase"]) for _, m in cases)
    lines = [f"I found **{len(cases)}** winning{where} that you did not win.",
             f"The most common cause of the decisive slip: **{tactics.THEME_LABELS.get(top, top).lower()}** ({count} of {len(cases)})."]
    if pressured:
        lines.append(f"{pressured} of those slips happened in time trouble.")
    if on_time:
        lines.append(f"{on_time} of the games ended on the clock.")
    lines += [_tip("won"), "The most recent cases:"]
    return _reply("\n".join(lines), _links([example(g, m) for g, m in cases]),
                  [{"label": "Win the won game", "href": "#/drills/play"}, _drill(top if top != "positional" else "defence")],
                  [FIX], "won")


def area_report(db, prof, area):
    a = next(x for x in prof["areas"] if x["id"] == area)
    theme = _area_theme(area)
    if "rate" not in a:
        return _reply(f"I have no data on your {a['label'].lower()} yet.", follow=[FIX], theme=theme)
    lines = [f"**{a['label']}**: score {a['score']}/100, where 50 means level with your opponents.",
             f"You lose {a['rate']} {a['unit']}; they lose {a['benchmark']}. You are {a['verdict']} them.",
             f"Trend: {a['trend']['label']} ({a['trend']['text']})."]
    if not a["enough"]:
        lines.append("The sample is still small, so treat this as a first impression.")
    lines.append(_tip(theme))
    if a["examples"]:
        lines.append("Your costliest moments here:")
    puzzle = plan.puzzle_theme(area, "standard", prof)
    return _reply("\n".join(lines), _links(a["examples"]), [_drill(puzzle), {"label": "Full report", "href": "#/home"}],
                  [FIX], theme)


def motif_report(db, prof, tags, theme, word):
    games, by_game = profile.load(db)
    hits = []
    for g in games:
        for m in by_game[g["id"]]:
            if m["is_user"] and m["loss"] >= 10 and set(json.loads(m["motifs"] or "[]")) & set(tags):
                hits.append((g, m))
    if not hits:
        return _reply(f"No clear mistakes involving {word} in your analysed games.", actions=[_drill(theme)],
                      follow=["What should I work on?"], theme=theme)
    allowed = sum(1 for _, m in hits if any(not t.startswith("missed") for t in json.loads(m["motifs"]) if t in tags))
    n_games = len({g["id"] for g, _ in hits})
    hits = _recent_first(hits)
    lines = [f"{word.capitalize()} cost you **{len(hits)}** serious mistakes across {n_games} of your {len(games)} analysed games.",
             f"Times you allowed it: {allowed}. Chances of your own you missed: {len(hits) - allowed}."]
    if theme == "hanging":
        piece, n = _most(d["lost_piece"] for d in (json.loads(m["details"] or "{}") for _, m in hits) if "lost_piece" in d)
        if n >= 2:
            lines.append(f"The piece you lose this way most often: your **{piece}** ({n} times).")
    lines += [_tip(theme), "Most recent:"]
    return _reply("\n".join(lines), _links([example(g, m) for g, m in hits]),
                  [_drill(theme), {"label": "Review blunder cards", "href": "#/cards"}], [FIX], theme)


def threats_report(db, prof):
    games, by_game = profile.load(db)
    hits = _recent_first([(g, m) for g in games for m in by_game[g["id"]]
                          if m["is_user"] and m["loss"] >= 10 and "allowed_threat" in json.loads(m["motifs"] or "[]")])
    lines = [f"**{_plural(len(hits), 'serious mistake')}** let a threat through in your analysed games."
             if hits else "I find no clear case of a threat getting through.", _tip("defence")]
    if hits:
        lines.append("Most recent:")
    return _reply("\n".join(lines), _links([example(g, m) for g, m in hits]),
                  [{"label": "Stop the threat", "href": "#/drills/threat"}], [FIX], "defence")


def blunder_report(db, prof):
    games, by_game = profile.load(db)
    mine = [(g, m) for g in games for m in by_game[g["id"]] if m["is_user"] and m["grade"] == "blunder"]
    theirs = sum(1 for g in games for m in by_game[g["id"]] if not m["is_user"] and m["grade"] == "blunder")
    if not mine:
        return _reply(f"I find no blunders of yours in {_plural(len(games), 'analysed game')}. Keep it up.",
                      follow=["What should I work on?"])
    n = len(games)
    lines = [f"You make **{len(mine) / n:.1f} blunders a game** over {_plural(n, 'analysed game')}; your opponents make {theirs / n:.1f}."]
    phases = [p for p in PHASES if prof["by_phase"][p]["moves"] >= 30 and prof["by_phase"][p]["blunder_rate"]]
    if phases:
        worst = max(phases, key=lambda p: prof["by_phase"][p]["blunder_rate"])
        info = prof["by_phase"][worst]
        lines.append(f"They come most often in the **{worst}**: {info['blunder_rate']}% of your moves there "
                     f"(opponents {info['opp_blunder_rate']}%).")
    timed = [m for g, m in mine if m["time_spent"] is not None and g["time_class"] != "bullet"]
    if len(timed) >= 5:
        fast = round(100 * sum(m["time_spent"] <= 5 and (m["clock"] or 0) > 60 for m in timed) / len(timed))
        if fast >= 15:
            lines.append(f"**{fast}%** were played in 5 seconds or less with time to spare.")
    repeats = [f for f in prof["fingerprint"] if f["tag"] != "positional"][:2]
    if repeats:
        lines.append("What repeats: " + "; ".join(f"{f['title']} ({f['count']})" for f in repeats) + ".")
    lines.append("**Before every move, ask:**")
    lines += [f"{i}. {tip}" for i, tip in enumerate(ADVICE["blunders"][1], 1)]
    lines.append("Recent ones:")
    return _reply("\n".join(lines), _links([example(g, m) for g, m in _recent_first(mine)]),
                  [{"label": "Pick the safe move", "href": "#/drills/pair"}, {"label": "Blunder cards", "href": "#/cards"}],
                  ["Do I hang pieces?", "Do I have time trouble?"], "blunders")


def loss_report(db, prof, color=None):
    games, by_game = profile.load(db)
    losses = [g for g in _real(games) if g["result"] == "loss" and (color is None or g["user_color"] == color)]
    side = f" as {color}" if color else ""
    if len(losses) < 3:
        return _reply(f"I only have {_losses(len(losses))} analysed{side}, too few to see a pattern. "
                      "Ask me to review your last game instead.", follow=["Review my last game"])
    total = len(losses)
    ways = {"time": "on time", "checkmate": "by checkmate", "resignation": "by resignation", "abandonment": "abandoned"}
    ended = [f"{n} {ways[t]}" for t, n in sorted(((t, sum(g["termination"] == t for g in losses)) for t in ways), key=lambda x: -x[1]) if n]
    ahead, decisive, slow = 0, [], 0
    for g in losses:
        mine = [m for m in by_game[g["id"]] if m["is_user"]]
        ahead += any(m["win_before"] >= 70 and m["move_number"] >= 8 for m in mine)
        worst = max(mine, key=lambda m: m["loss"], default=None)
        if worst and worst["loss"] >= 20:
            decisive.append((g, worst))
        else:
            slow += 1
    lines = [f"I looked at your **{total} losses**{side}."]
    if ended:
        lines.append("How they ended: " + ", ".join(ended) + ".")
    theme = None
    if ahead:
        lines.append(f"In **{ahead}** of them you were clearly better at some point.")
    if decisive:
        phase, n = _most(m["phase"] for _, m in decisive)
        theme, k = _most(_theme(m) for _, m in decisive)
        lines.append(f"{len(decisive)} had one big error. It usually came in the **{phase}** ({n} of {len(decisive)}), "
                     f"and the most common kind was **{tactics.THEME_LABELS.get(theme, theme).lower()}** ({k}).")
    if slow:
        lines.append(f"{_losses(slow)} had no single big error: pressure that built up, or the clock.")
    theme = theme if theme in ADVICE else "blunders"
    lines.append(_tip(theme))
    if decisive:
        lines.append("The moves that decided recent ones:")
    return _reply("\n".join(lines), _links([example(g, m) for g, m in _recent_first(decisive)]),
                  [{"label": "Blunder cards", "href": "#/cards"}], [FIX, "Why do I lose won games?"], theme)


def time_report(db, prof):
    reply = area_report(db, prof, "time")
    extra = [f"• **{h['title']}** — {h['text']}" for h in prof["habits"] if "second" in h["title"] or "time" in h["title"]]
    if extra:
        lines = reply["text"].split("\n")
        at = len(lines) - 1 if lines[-1].endswith("moments here:") else len(lines)
        reply["text"] = "\n".join(lines[:at] + extra + lines[at:])
    reply["actions"] = [{"label": "Clock sense", "href": "#/drills/clock"}, {"label": "Full report", "href": "#/home/clock"}]
    return reply


def openings_report(db, prof, query="", color=None):
    table = prof["openings"]
    if not table:
        return _reply("I have no opening data yet.", follow=["What should I work on?"], theme="opening")
    words = [w for w in re.findall(r"[a-z]+", query.lower()) if len(w) > 3]
    skip = {"opening", "openings", "defense", "defence", "game", "games", "gambit", "attack", "system", "what", "when", "with",
            "play", "about", "black", "white", "should", "best", "worst"}
    named = [o for o in table if any(w in o["name"].lower() for w in words if w not in skip)]
    if color:
        named = [o for o in named if o["color"] == color]
    if named:
        lines = [f"**{o['name']}** as {o['color']}: {o['games']} games, {o['wins']}W {o['draws']}D {o['losses']}L ({o['score']}%). "
                 f"Opening-phase loss {o['loss_rate']} vs opponents' {o['opp_loss_rate']}." for o in named[:4]]
        lines.append(_tip("opening"))
        links = []
        for g in db.query(f"SELECT * FROM games WHERE id IN ({','.join('?' * len(named[0]['game_ids']))}) ORDER BY end_time DESC",
                          named[0]["game_ids"])[:5]:
            links.append(_game_link(game_label(g), g["id"]))
        return _reply("\n".join(lines), links, [{"label": "Opening fixer", "href": "#/drills/openings"}], [FIX], "opening")
    if color:
        table = [o for o in table if o["color"] == color]
        if not table:
            return _reply(f"I have no opening data for you as {color} yet.", theme="opening")
    common = [o for o in table if o["games"] >= 3]
    small = not common
    if small:
        common = table[:5]
    best = [o for o in sorted(common, key=lambda o: -o["score"]) if o["score"] >= 50][:2]
    worst = [o for o in sorted(common, key=lambda o: o["score"]) if o["score"] < 50][:3]
    fmt = lambda o: f"• {o['name']} as {o['color']}: {o['score']}% in {o['games']} game{'s' if o['games'] != 1 else ''}"
    lines = ["No opening has three games yet, so treat this as a first look."] if small else []
    if best:
        lines += ["**Working well:**"] + [fmt(o) for o in best]
    if worst:
        lines += ["**Needs work:**"] + [fmt(o) for o in worst]
    info = next(a for a in prof["areas"] if a["id"] == "opening")
    examples = info.get("examples", [])
    if color:
        examples = [e for e in examples if e["color"] == color]
    lines.append(_tip("opening"))
    if examples:
        lines.append("Costliest opening moves:")
    return _reply("\n".join(lines), _links(examples),
                  [{"label": "Opening fixer", "href": "#/drills/openings"}, {"label": "Opening table", "href": "#/home/openings"}],
                  [FIX], "opening")


def review_game(db, game):
    if not game:
        return _reply("That game no longer exists.")
    if game["status"] != "done":
        return _reply("That game is still waiting to be analysed. Ask me again shortly.", follow=["Review my last game"])
    moves = db.query("SELECT * FROM moves WHERE game_id=? AND is_user=1 ORDER BY ply", (game["id"],))
    bad = sorted((m for m in moves if m["loss"] >= 10), key=lambda m: -m["loss"])[:3]
    lines = [f"You {game_label(game)} ({game['opening']}). Accuracy **{game['user_accuracy']}%** vs {game['opp_accuracy']}%."]
    good = [m for m in moves if m["grade"] in ("brilliant", "great")]
    if good:
        lines.append("Well found: " + ", ".join(f"{m['move_number']}{'.' if m['color'] == 'white' else '...'} {m['san']} ({m['grade']})" for m in good[:3]) + ".")
    theme = None
    if not bad:
        lines.append("No serious mistakes. Well played.")
    for m in sorted(bad, key=lambda m: m["ply"]):
        e = explain.explain(m, game["user_color"])
        lines.append(f"• **{e['headline']}** {e['why']} {e['better']}")
    if bad:
        theme = _theme(bad[0])
        theme = theme if theme in ADVICE else "defence"
        lines.append(f"**The lesson:** {ADVICE[theme][1][0]}")
    links = _links([example(game, m) for m in sorted(bad, key=lambda m: m["ply"])])
    links.insert(0, _game_link("Open the whole game", game["id"]))
    reply = _reply("\n".join(lines), links, follow=[FIX] if theme else ["What should I work on?"], theme=theme)
    reply["game_id"] = game["id"]
    return reply


def explain_move(db, game_id, ply):
    game = db.one("SELECT * FROM games WHERE id=?", (game_id,))
    row = db.one("SELECT * FROM moves WHERE game_id=? AND ply=?", (game_id, ply))
    if not game or not row:
        return _reply("I cannot find that move. It may not be analysed yet.")
    e = explain.explain(row, game["user_color"])
    parts = [f"**{e['headline']}** ({game_label(game)})", e["why"]]
    if e["better"]:
        parts.append(e["better"])
    if e["swing"]:
        parts.append(e["swing"])
    parts.append(f"Evaluation: {e['eval_before']} → {e['eval_after']}.")
    if e["punish_line"] and row["loss"] >= 5:
        parts.append(f"How it gets punished: {explain.line_text(e['punish_line'], 6)}")
    theme = _theme(row)
    theme = theme if theme in ADVICE else "defence"
    costly = row["loss"] >= 10
    reply = _reply("\n".join(parts), [{"label": "Show on the board", "game_id": game_id, "ply": ply, "board": True}],
                   [_drill(theme)] if costly else [], ([FIX] if costly else []) + ["Review this game"], theme if costly else None)
    reply["game_id"], reply["ply"] = game_id, ply
    return reply


def improving(db, prof):
    w = progress.weekly(db)
    lines = list(w["summary"])
    trends = [a for a in prof["areas"] if a.get("trend", {}).get("label") in ("improving", "declining")]
    for a in trends:
        lines.append(f"• {a['label']}: {a['trend']['label']} ({a['trend']['text']})")
    if not trends:
        lines.append("Over your last 30 games no area has moved by more than the usual noise.")
    return _reply("\n".join(lines), actions=[{"label": "Progress charts", "href": "#/progress"}],
                  follow=["What should I work on?", "What am I good at?"])


def strengths_report(db, prof):
    games, by_game = profile.load(db)
    strong = sorted((a for a in prof["areas"] if a["enough"] and a.get("score", 0) >= 53), key=lambda a: -a["score"])
    lines = []
    if strong:
        lines.append("**Where you beat your opponents** (50 is level):")
        lines += [f"• {a['label']}: {a['score']}/100" for a in strong[:3]]
    else:
        scored = sorted((a for a in prof["areas"] if a["enough"] and "score" in a), key=lambda a: -a["score"])
        lines.append(f"No area is clearly ahead of your opponents yet. Your closest is **{scored[0]['label'].lower()}** ({scored[0]['score']}/100)."
                     if scored else "I need a few more analysed games to compare your areas with your opponents'.")
    good = [o for o in prof["openings"] if o["games"] >= 3 and o["score"] >= 60]
    if good:
        o = max(good, key=lambda o: (o["score"], o["games"]))
        lines.append(f"Your best regular opening: **{o['name']}** as {o['color']}, {o['score']}% in {o['games']} games.")
    habit = next((h for h in prof["habits"] if h.get("converted", 0) >= 70), None)
    if habit:
        lines.append(f"You finish what you start: {habit['converted']}% of winning positions converted.")
    shine = _recent_first([(g, m) for g in games for m in by_game[g["id"]] if m["is_user"] and m["grade"] in ("brilliant", "great")])
    if shine:
        lines.append(f"And {_plural(len(shine), 'brilliant or great move')} to be proud of:")
    return _reply("\n".join(lines), _links([example(g, m) for g, m in shine]), [{"label": "Full report", "href": "#/home"}],
                  ["What should I work on?", "Am I improving?"])


def highlights(db, prof):
    games, by_game = profile.load(db)
    mine = [(g, m) for g in games for m in by_game[g["id"]] if m["is_user"]]
    brilliant = _recent_first([gm for gm in mine if gm[1]["grade"] == "brilliant"])
    great = _recent_first([gm for gm in mine if gm[1]["grade"] == "great"])
    wins = sorted((g for g in _real(games) if g["result"] == "win" and g["user_accuracy"] is not None), key=lambda g: -g["user_accuracy"])
    lines = [f"**{_plural(len(brilliant), 'brilliant move')}** and {_plural(len(great), 'great move')} in {_plural(len(games), 'analysed game')}."]
    links = []
    if wins:
        lines.append(f"Your cleanest win: you {game_label(wins[0])} with **{wins[0]['user_accuracy']}%** accuracy.")
        links.append(_game_link("Open that win", wins[0]["id"]))
    shine = brilliant + great
    if shine:
        lines.append("Your best finds, brilliant ones first:")
    return _reply("\n".join(lines), links + _links([example(g, m) for g, m in shine]), follow=["What am I good at?"])


def worst_moves(db, prof):
    games, by_game = profile.load(db)
    recent = games[-30:]
    worst = sorted(((g, m) for g in recent for m in by_game[g["id"]] if m["is_user"] and m["loss"] >= 20),
                   key=lambda gm: (-gm[1]["loss"], -(gm[0]["end_time"] or 0)))
    if not worst:
        return _reply(f"No big mistakes in your last {_plural(len(recent), 'analysed game')}.", follow=["What should I work on?"])
    theme = _theme(worst[0][1])
    theme = theme if theme in ADVICE else "blunders"
    e = explain.explain(db.one("SELECT * FROM moves WHERE game_id=? AND ply=?", (worst[0][0]["id"], worst[0][1]["ply"])),
                        worst[0][0]["user_color"])
    lines = [f"The costliest move in your last {_plural(len(recent), 'game')}: **{e['headline']}** ({game_label(worst[0][0])}).",
             f"{e['why']} {e['better']}".strip(), _tip(theme), "The biggest ones:"]
    return _reply("\n".join(lines), _links([example(g, m) for g, m in worst]), [{"label": "Blunder cards", "href": "#/cards"}],
                  [FIX], theme)


def rating_report(db):
    games = db.query("SELECT * FROM games WHERE platform IN ('chesscom','lichess') ORDER BY end_time, id")
    pools = [p for p in report.pools(games) if p["id"] != "all"][:3]
    lines, gap = [], None
    for p in pools:
        inside = [g for g in games if report.pool_of(g) == p["id"]]
        rated = [g for g in inside if g["user_rating"]]
        if not rated:
            continue
        month = report.rating_block(inside, now() - 30 * 86400)
        line = f"**{p['label']}**: {rated[-1]['user_rating']}"
        if month and len(month["history"]) > 1:
            line += f" ({month['delta']:+d} in 30 days)"
        form = report.performance(inside[-report.FORM_GAMES:])
        if form is not None:
            line += f". Your last {len(inside[-report.FORM_GAMES:])} results would explain about **{form}**"
            gap = form - rated[-1]["user_rating"] if gap is None else gap
        lines.append(line + ".")
    if not lines:
        return _reply("I have no rated online games from you yet.", actions=[{"label": "Add games", "href": "#/settings"}])
    if gap is not None:
        lines.append("You are playing above your rating: keep going and it should follow." if gap >= 50
                     else "Recent results are below your rating: worth slowing down and reviewing a few losses." if gap <= -50
                     else "Your recent results match your rating. To move it, work on your biggest leak.")
    return _reply("\n".join(lines), actions=[{"label": "Full report", "href": "#/home"}],
                  follow=["How do I do against higher rated players?", "What should I work on?"])


def opponents_report(db):
    games = db.query("SELECT * FROM games WHERE platform<>'sparring' AND user_rating IS NOT NULL AND opp_rating IS NOT NULL "
                     "AND result IN ('win','draw','loss')")
    if len(games) < 8:
        return _reply("I need at least 8 games with both ratings to compare.")
    groups = (("Higher rated (+50 or more)", [g for g in games if g["opp_rating"] - g["user_rating"] >= 50]),
              ("About your level", [g for g in games if abs(g["opp_rating"] - g["user_rating"]) < 50]),
              ("Lower rated (−50 or more)", [g for g in games if g["opp_rating"] - g["user_rating"] <= -50]))
    lines = [f"From {len(games)} games with both ratings:"]
    for label, group in groups:
        if group:
            acc = _accuracy(group)
            lines.append(f"• **{label}**: scored {_score(group)}% in {_plural(len(group), 'game')}"
                         + (f", accuracy {acc}%" if acc is not None else ""))
        else:
            lines.append(f"• **{label}**: no games")
    lower, higher = groups[2][1], groups[0][1]
    if len(lower) >= 8 and _score(lower) < 55:
        lines.append("You give points away to lower rated players. Play the position, not the rating: no need to force anything.")
    elif len(higher) >= 8 and _score(higher) >= 45:
        lines.append("You hold your own against higher rated players. That is a good sign for your rating.")
    elif len(higher) >= 8:
        lines.append("Against higher rated players, stay patient and make them find good moves: they blunder too.")
    return _reply("\n".join(lines), follow=["What is my rating?", "Why do I keep losing?"])


def tilt_report(db):
    games = db.query("SELECT g.id, g.platform, g.result, g.end_time, g.user_accuracy, g.status, "
                     "(SELECT COUNT(*) FROM moves m WHERE m.game_id=g.id AND m.is_user=1 AND m.grade='blunder') AS blunders "
                     "FROM games g WHERE g.platform IN ('chesscom','lichess') AND g.end_time>0 "
                     "AND g.result IN ('win','draw','loss') ORDER BY g.platform, g.end_time")
    after = {"loss": [], "win": []}
    for previous, game in zip(games, games[1:]):
        if previous["platform"] == game["platform"] and 0 < game["end_time"] - previous["end_time"] <= 3600 and previous["result"] in after:
            after[previous["result"]].append(game)
    lost, won = after["loss"], after["win"]
    if len(lost) < 8 or len(won) < 8:
        return _reply(f"I need more back to back games to tell: I have {len(lost)} played within an hour after a loss "
                      f"and {len(won)} after a win, and want 8 of each.", follow=[FIX], theme="tilt")
    blunders = lambda group: [g["blunders"] for g in group if g["status"] == "done"]
    lines = ["Games started within about an hour of the one before:"]
    figures = {}
    for key, label, group in (("loss", "After a loss", lost), ("win", "After a win", won)):
        done = blunders(group)
        figures[key] = (_score(group), sum(done) / len(done) if len(done) >= 5 else None)
        extra = f", {figures[key][1]:.1f} blunders a game" if figures[key][1] is not None else ""
        lines.append(f"• **{label}**: scored {_score(group)}% in {len(group)} games{extra}")
    (s_loss, b_loss), (s_win, b_win) = figures["loss"], figures["win"]
    worse = s_win - s_loss >= 8 or (b_loss is not None and b_win is not None and b_loss - b_win >= 0.4)
    if worse:
        lines += ["**Yes, there are signs of tilt.** You do noticeably worse straight after losing.", _tip("tilt")]
    else:
        lines.append("**No clear sign of tilt.** A loss does not seem to carry into your next game.")
    lines.append("Pairing and luck move these numbers too, so read small gaps as nothing.")
    return _reply("\n".join(lines), follow=[FIX] if worse else ["Why do I keep losing?"], theme="tilt" if worse else None)


def today_report(db, prof):
    row = db.one("SELECT * FROM plans WHERE day=?", (today(),))
    if not row:
        top = f" It will lean on {AREA_LABELS[prof['order'][0]].lower()}." if prof["order"] else ""
        return _reply("You have not opened today's plan yet." + top, actions=[{"label": "Open today's plan", "href": "#/today"}])
    items = plan.refresh(db, today(), json.loads(row["items"]))
    left = [i for i in items if not i["done"]]
    lines = [f"**Today's plan** ({_plural(len(items) - len(left), 'item')} of {len(items)} done):"]
    lines += [f"• {'✓ ' if i['done'] else ''}{i['title']} · {i['minutes']} min" for i in items]
    lines.append(f"About {sum(i['minutes'] for i in left)} minutes to go." if left else "All done. Play a game and I will look at it.")
    return _reply("\n".join(lines), actions=[{"label": "Open today's plan", "href": "#/today"}])


def colour_report(db, prof, color):
    rows = db.query("SELECT * FROM games WHERE status='done' AND platform<>'sparring'")
    mine = [g for g in rows if g["user_color"] == color]
    if not mine:
        return _reply(f"No analysed games as {color} yet.")
    other = "black" if color == "white" else "white"
    theirs = [g for g in rows if g["user_color"] == other]
    acc = _accuracy(mine)
    lines = [f"As **{color}**: {_plural(len(mine), 'game')}, {_record(mine)} (scored {_score(mine)}%)"
             + (f", average accuracy {acc}%." if acc is not None else ".")]
    if theirs:
        lines.append(f"As {other} you score {_score(theirs)}% in {_plural(len(theirs), 'game')}.")
    ops = [o for o in prof["openings"] if o["color"] == color][:4]
    lines += [f"• {o['name']}: {o['score']}% in {o['games']}" for o in ops]
    losses = loss_report(db, prof, color)
    if losses["links"]:
        lines.append(f"The moves that decided recent losses as {color}:")
    return _reply("\n".join(lines), losses["links"], [{"label": "Opening table", "href": "#/home/openings"}],
                  [f"How are my openings as {color}?", f"Why do I keep losing as {color}?"])


def level_report(db):
    lv = peers.levels(db)
    rows, games = peers._mine(db, lv)
    open_page = [{"label": "Open Level up", "href": "#/level"}]
    if not rows:
        return _reply("I am still comparing your moves with other players'. Open Level up and give it a moment.", actions=open_page)
    lines = peers.coaching(lv, rows, games) or [f"Compared with players around {lv['you_rating']}, nothing stands out yet."]
    wanted = [r for r in rows if r["category"] in ("blind", "next")]
    if wanted:
        lines.append("Recent examples:")
    return _reply("\n".join(lines), _links([dict(r, game=game_label(r)) for r in wanted]),
                  open_page + [{"label": "Practise them", "href": "#/level/train"}])


def advice(theme):
    name, tips, places = ADVICE[theme]
    lines = [f"**How to work on {name}**"]
    lines += [f"{i}. {tip}" for i, tip in enumerate(tips, 1)]
    lines.append("Pick one of these for your next three games, then ask me whether it moved.")
    return _reply("\n".join(lines), actions=[{"label": label, "href": href} for label, href in places],
                  follow=["Am I improving?", "What should I work on?"], theme=theme)


def define(word):
    text, theme = GLOSSARY[word]
    places = ADVICE[theme][2]
    return _reply(f"**{word.capitalize()}**: {text}\n{_tip(theme)}",
                  actions=[{"label": label, "href": href} for label, href in places], follow=[FIX], theme=theme)


def abilities(db):
    return _reply("Ask in your own words about:\n"
                  "• why you lose, blunders, hanging pieces, forks, pins, mates, threats\n"
                  "• winning games you let slip, endgames, openings, colours, the clock\n"
                  "• your rating, higher rated opponents, tilt, strengths and best moves\n"
                  "• your last game, one move (\"explain move 17\"), today's plan\n"
                  "• chess words (\"what is a skewer?\")\n"
                  "After an answer you can say \"show more\" or \"how do I fix that?\".",
                  follow=["What should I work on?", "Why do I keep losing?"])


MOTIF_WORDS = (
    (r"\bfork", ("missed_fork", "allowed_fork"), "fork", "forks"),
    (r"\bpin(s|ned|ning)?\b|skewer", ("missed_pin", "allowed_pin"), "pin", "pins and skewers"),
    (r"\bmate|checkmate|back.?rank", ("missed_mate", "allowed_mate"), "mate", "checkmates"),
    (r"\bhang|\bhung\b|free piece|undefended|en prise|drop.*piece|los\w* (a |my )?(piece|queen|knight|bishop|rook)",
     ("hung_piece", "missed_capture"), "hanging", "hanging pieces"),
    (r"discover", ("missed_discovered", "allowed_discovered"), "discovered", "discovered attacks"),
    (r"exchang|\btrad(e|es|ing)\b|material", ("bad_exchange", "loses_material", "missed_material"), "material", "material tactics"),
)

SMALL_TALK = r"^(hi+|hello|hey+|yo|hiya|sup|good (morning|evening|afternoon))( (coach|there|man|bro))?$"
THANKS = r"^(thanks|thank you|thx|ty|cheers|cool|nice|ok|okay|great|awesome)( (a lot|so much|coach|man|bro|then))?$"
FOLLOW_MORE = r"^(and )?((show|give|see)( me)? )?(some )?(more|another|other)( (examples?|ones?|positions?|of (them|those|these)))?( please)?$|^next( please)?$"
FOLLOW_FIX = (r"^(and |so |ok |okay |but )?(how (do|can|should|would) i (fix|stop|solve|avoid|work on|improve|get better at)( (it|that|this|them|those))?"
              r"|how( to| do i)? fix( (it|that|this))?|what (do|should|can) i do( about (it|that|this|them))"
              r"|(any |give me )?(tips|advice)( (for|on) (it|that|this))?|how)$")
FOLLOW_WHY = r"^(and )?(why|how so|why is that|what do you mean|show me|explain( (it|that))?)$"


def _topic(db):
    """What the last answer was about."""
    row = db.one("SELECT data FROM chat WHERE role='coach' ORDER BY id DESC LIMIT 1")
    try:
        return json.loads(row["data"]).get("topic") or {} if row else {}
    except (ValueError, AttributeError):
        return {}


def _colour(q):
    found = re.search(r"\b(white|black)\b", q)
    return found.group(1) if found else None


def _dispatch(db: DB, q: str, context: dict, last: dict) -> dict:
    move_ref = re.search(r"\bmove (\d+)", q)
    if move_ref or re.search(r"\b(this move|explain (this|it|that)|why was (this|that|it))\b", q):
        game_id = context.get("game_id") or last.get("game_id")
        if not game_id:
            game_id = db.scalar("SELECT id FROM games WHERE status='done' ORDER BY end_time DESC LIMIT 1")
        if not game_id:
            return _no_data()
        game = db.one("SELECT * FROM games WHERE id=?", (game_id,))
        if not game:
            return _reply("That game no longer exists.")
        if move_ref:
            number = int(move_ref.group(1))
            color = "black" if re.search(r"black'?s? move|opponent", q) and game["user_color"] == "white" else game["user_color"]
            if "white" in q:
                color = "white"
            row = db.one("SELECT ply FROM moves WHERE game_id=? AND move_number=? AND color=?", (game_id, number, color))
            if not row:
                return _reply(f"There is no move {number} for {color} in that game.")
            return explain_move(db, game_id, row["ply"])
        ply = context.get("ply") if context.get("ply") is not None else last.get("ply")
        if ply is not None:
            return explain_move(db, game_id, int(ply))
        return _reply("Tell me which move, for example \"explain move 17\", or open a game and press \"Ask coach\".")
    if re.search(SMALL_TALK, q):
        return briefing(db)
    if re.search(THANKS, q):
        return _reply("Any time. Ask me another, or go and put it into practice.",
                      actions=[{"label": "Open today's plan", "href": "#/today"}])
    if re.search(r"^help( me)?$|what can (you|i) (do|ask)|what do you know", q):
        return abilities(db)
    if re.search(r"\b(what is|what are|define|meaning of|what does)\b", q) and not re.search(r"\b(my|i)\b", q):
        for word in GLOSSARY:
            if re.search(rf"\b{word}(s|es|ed|ing)?\b", q):
                return define(word)
    prof = profile.compute(db)
    if not prof["games"]:
        return _no_data()
    color = _colour(q)
    if re.search(r"how am i doing|how is it going|where do i stand|overview|summary|sum.* up", q):
        return briefing(db, prof)
    if re.search(r"\btoday\b|(daily|my) plan", q):
        return today_report(db, prof)
    if re.search(r"(higher|lower)[ -]?rated|(stronger|weaker|higher|lower|better|worse) opponents|against (stronger|weaker|higher|lower|better)", q):
        return opponents_report(db)
    if re.search(r"stronger|next level|level up|separat|players (like me|around|of my)|at my level", q):
        return level_report(db)
    if re.search(r"tilt|after (a )?(loss|losing|i lose)|losing streak|in a row|frustrat|take a break|stop playing", q):
        return tilt_report(db)
    if re.search(r"(worst|biggest|dumbest|stupidest|costliest) (blunder|mistake|move)s?\b", q):
        return worst_moves(db, prof)
    if re.search(r"brilliant|best (game|move|win)s?\b|proud", q):
        return highlights(db, prof)
    if re.search(r"last game|latest game|recent game|review.*game|this game", q):
        gid = (context.get("game_id") or last.get("game_id")) if "this game" in q else None
        game = db.one("SELECT * FROM games WHERE id=?", (gid,)) if gid else db.one(
            "SELECT * FROM games ORDER BY end_time DESC, id DESC LIMIT 1")
        return review_game(db, game)
    if re.search(r"good at|doing (well|right)|\bstrengths?\b|best (area|at|part|skill)|strongest", q):
        return strengths_report(db, prof)
    if re.search(r"(get|become|play|make me) better|win more|climb|(gain|raise|increase) (my )?(rating|elo|points)|how (do|can|to)( i)? improve$", q):
        return work_on(db, prof)
    if re.search(r"\baccura", q):
        return accuracy_report(db)
    if re.search(r"\brating\b|\belo\b|how (good|strong) am i|what level am i", q):
        return rating_report(db)
    if re.search(r"\bwon\b|winning|convert|conversion|\bahead\b|throw|\bblow", q):
        phase = "endgame" if "endgame" in q else "middlegame" if "middlegame" in q else None
        return won_games(db, prof, phase)
    if re.search(r"\btime\b|\bclock|flag|too fast|too slow|hurry|\brush", q):
        return time_report(db, prof)
    for pattern, tags, theme, word in MOTIF_WORDS:
        if re.search(pattern, q):
            return motif_report(db, prof, tags, theme, word)
    if re.search(r"threat|defen[cds](?!.*opening)", q) and not re.search(r"sicilian|french|indian|slav|dutch|caro|scandinavian|pirc|alekhine|philidor|petrov", q):
        return threats_report(db, prof)
    if re.search(r"endgame|ending", q):
        return area_report(db, prof, "endgame")
    if re.search(r"tactic|calculat", q):
        return area_report(db, prof, "tactics")
    if re.search(r"strateg|positional|middlegame|middle game|plan(ning)?\b(?!.*today)", q):
        return area_report(db, prof, "strategy")
    if re.search(r"opening|repertoire", q) or any(re.search(rf"\b{re.escape(n)}\b", q) for n in _opening_words(prof)):
        return openings_report(db, prof, q, color)
    if re.search(r"\blos(e|es|ing|t|s|ses)\b|\bbeaten\b", q):
        return loss_report(db, prof, color)
    if color:
        return colour_report(db, prof, color)
    if re.search(r"blunder|mistake|careless|oversight", q):
        return blunder_report(db, prof)
    if re.search(r"improv|progress|better|getting|week", q):
        return improving(db, prof)
    if re.search(r"work on|weak|focus|practi|train|study|help|drill|should i|worst", q):
        return work_on(db, prof)
    due = cards.stats(db, today())["due"]
    return _reply(
        "I am not sure what you are asking. I answer from your own games: try asking why you lose, about blunders, "
        f"openings, endgames, the clock, your rating or your last game. You also have {_plural(due, 'blunder card')} due.",
        actions=[{"label": "What can I ask?", "ask": "What can you do?"}],
        follow=["What should I work on?", "Why do I keep losing?", "Review my last game"])


def _opening_words(prof):
    names = {w.strip(":,") for o in prof["openings"] for w in o["name"].lower().split() if len(w) > 4}
    return names - {"defense", "defence", "opening", "gambit", "attack", "system", "queen's", "king's", "game", "variation", "pawn"}


def _page(reply: dict, question: str, offset: int = 0) -> dict:
    """Trim the positions to one page and note what the answer was about, for follow-ups."""
    found = reply.pop("links")
    reply["links"] = found[offset:offset + SHOWN]
    if len(found) > offset + SHOWN:
        reply["follow"].insert(0, MORE)
    first = next((l for l in reply["links"] if l.get("board")), None)
    reply["topic"] = {"q": question, "offset": offset, "total": len(found), "theme": reply.pop("theme"),
                      "game_id": reply.pop("game_id", None), "ply": reply.pop("ply", None),
                      "first": [first["game_id"], first["ply"]] if first else None}
    return reply


def answer(db: DB, text: str, context: dict | None = None) -> dict:
    context = context or {}
    last = _topic(db)
    names = _opening_words(profile.compute(db))
    q = _read(text, [n for n in names if n.isalpha()])
    if last.get("q") and re.search(FOLLOW_MORE, q):
        offset = last.get("offset", 0) + SHOWN
        if offset >= last.get("total", 0):
            reply = _reply("That was all of them.", follow=[FIX] if last.get("theme") else [], theme=last.get("theme"))
            reply = _page(reply, last["q"])
            reply["topic"].update(offset=last.get("offset", 0), total=last.get("total", 0), first=last.get("first"))
            return reply
        again = _dispatch(db, last["q"], context, last)
        shown = again["links"][offset:offset + SHOWN]
        again["text"] = f"Examples {offset + 1} to {offset + len(shown)} of {len(again['links'])}:"
        again["actions"], again["follow"] = [], [FIX] if again["theme"] else []
        return _page(again, last["q"], offset)
    if last.get("theme") in ADVICE and re.search(FOLLOW_FIX, q):
        reply = _page(advice(last["theme"]), q)
        reply["topic"].update(game_id=last.get("game_id"), ply=last.get("ply"))
        return reply
    if last.get("first") and re.search(FOLLOW_WHY, q):
        return _page(explain_move(db, *last["first"]), "explain this move")
    return _page(_dispatch(db, q, context, last), q)


def moment(db: DB, game_id: int, ply: int) -> dict:
    """One position from an answer, to look at or to try again inside the chat."""
    row = db.one("SELECT m.*, g.user_color FROM moves m JOIN games g ON g.id=m.game_id WHERE m.game_id=? AND m.ply=?", (game_id, ply))
    if not row:
        raise KeyError("That move is not analysed any more.")
    game = db.one("SELECT * FROM games WHERE id=?", (game_id,))
    e = explain.explain(row, row["user_color"])
    previous = db.one("SELECT uci FROM moves WHERE game_id=? AND ply=?", (game_id, ply - 1))
    board = chess.Board(row["fen"])
    mine = row["color"] == row["user_color"]
    costly = row["uci"] != row["best_uci"] and row["loss"] >= 5
    return {
        "game_id": game_id, "ply": ply, "fen": row["fen"], "orientation": row["user_color"],
        "side": row["color"], "last": previous["uci"] if previous else None,
        "legal": [m.uci() for m in board.legal_moves], "game": game_label(game), "headline": e["headline"],
        "uci": row["uci"], "san": row["san"], "best_uci": row["best_uci"], "best_san": row["best_san"],
        "mine": mine, "practise": bool(mine and costly), "why": e["why"], "better": e["better"],
        "best_line": e["best_line"], "punish_line": e["punish_line"] if costly else [],
        "card": bool(db.one("SELECT id FROM cards WHERE game_id=? AND ply=?", (game_id, ply))),
    }
