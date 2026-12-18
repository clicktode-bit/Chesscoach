"""Chess DNA: where you lose points, compared with the opponents you actually face.

Your opponents are matched to your rating, so their error rates in the same games are the
benchmark. Every claim carries the moves that produced it.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime

from . import openings, tactics
from .db import DB

AREAS = ("opening", "tactics", "strategy", "endgame", "time")
AREA_LABELS = {"opening": "Opening", "tactics": "Middlegame tactics", "strategy": "Middlegame strategy",
               "endgame": "Endgames", "time": "Time management"}
AREA_UNIT = {a: "win-chance points per 100 moves" for a in AREAS}
AREA_UNIT["time"] = "win-chance points to the clock per game"
MIN_MOVES = {"opening": 60, "tactics": 60, "strategy": 60, "endgame": 40, "time": 8}
SMOOTH = {"opening": 20.0, "tactics": 20.0, "strategy": 20.0, "endgame": 20.0, "time": 2.0}
TIME_LOSS_PENALTY = 30.0
TREND_WINDOW = 30
COUNTED_LOSS = 5.0


def area_of(m: dict) -> list[str]:
    """Areas whose move count this move belongs to."""
    if m["phase"] == "middlegame":
        return ["tactics", "strategy"]
    return [m["phase"]]


def blames(m: dict, area: str) -> bool:
    if m["loss"] < COUNTED_LOSS:
        return False
    if area == "tactics":
        return m["phase"] == "middlegame" and m["mistake_type"] == "tactical"
    if area == "strategy":
        return m["phase"] == "middlegame" and m["mistake_type"] != "tactical"
    if area == "time":
        return bool(m["time_pressure"])
    return m["phase"] == area


def game_stats(game: dict, moves: list[dict]) -> dict:
    """Per side ('user'/'opp') and per area: loss, move count, and whether it is measurable."""
    out = {side: {a: {"loss": 0.0, "n": 0} for a in AREAS} for side in ("user", "opp")}
    has_clock = any(m["clock"] is not None for m in moves)
    for m in moves:
        side = "user" if m["is_user"] else "opp"
        for a in area_of(m):
            out[side][a]["n"] += 1
            if blames(m, a):
                out[side][a]["loss"] += m["loss"]
        if has_clock and blames(m, "time"):
            out[side]["time"]["loss"] += m["loss"]
    if has_clock:
        out["user"]["time"]["n"] = out["opp"]["time"]["n"] = 1
        if game["termination"] == "time":
            loser = "user" if game["result"] == "loss" else "opp" if game["result"] == "win" else None
            if loser:
                out[loser]["time"]["loss"] += TIME_LOSS_PENALTY
    return out


def rate(entries: list, side: str, area: str):
    """Weighted loss rate over [(game, stats)]; returns (rate or None, raw move count)."""
    loss = n = raw = 0.0
    for game, st in entries:
        w = game["weight"] or 1.0
        loss += w * st[side][area]["loss"]
        n += w * st[side][area]["n"]
        raw += st[side][area]["n"]
    if not n:
        return None, 0
    return (loss / n) * (1 if area == "time" else 100), int(raw)


def score_of(area: str, user: float, opp: float) -> int:
    k = SMOOTH[area]
    return round(100 * (opp + k) / (user + opp + 2 * k))


def trend_of(entries: list, area: str) -> dict:
    recent = entries[-TREND_WINDOW:]
    spark = []
    for i in range(0, len(recent), 5):
        chunk = recent[i:i + 5]
        r, _ = rate(chunk, "user", area)
        if r is not None and len(chunk) >= 3:
            spark.append(round(r, 1))
    if len(recent) < 10:
        return {"label": "unknown", "text": "Needs at least 10 games", "spark": spark}
    half = len(recent) // 2
    old, _ = rate(recent[:half], "user", area)
    new, _ = rate(recent[half:], "user", area)
    if old is None or new is None:
        return {"label": "unknown", "text": "Not enough data", "spark": spark}
    change = (new - old) / max(old, SMOOTH[area] / 2)
    label = "improving" if change <= -0.15 else "declining" if change >= 0.15 else "flat"
    return {"label": label, "text": f"{old:.0f} → {new:.0f} over the last {len(recent)} games",
            "spark": spark, "old": round(old, 1), "new": round(new, 1)}


def game_label(g: dict) -> str:
    when = datetime.fromtimestamp(g["end_time"]).strftime("%d %b") if g["end_time"] else ""
    res = {"win": "won", "loss": "lost", "draw": "drew"}.get(g["result"], "played")
    return f"{res} vs {g['opp_name'] or '?'}{', ' + when if when else ''}"


def example(g: dict, m: dict) -> dict:
    return {"game_id": g["id"], "ply": m["ply"], "san": m["san"], "move_number": m["move_number"],
            "color": m["color"], "loss": round(m["loss"]), "grade": m["grade"], "game": game_label(g)}


MOTIFS = {
    "hung_piece": ("You leave {pieces} undefended", "hanging", "lost_piece"),
    "allowed_fork": ("You walk into {piece} forks", "fork", "enemy_fork_piece"),
    "missed_fork": ("You miss {piece} forks", "fork", "fork_piece"),
    "missed_capture": ("You miss free material", "hanging", None),
    "allowed_mate": ("You allow forced mates", "mate", None),
    "missed_mate": ("You miss forced mates", "mate", None),
    "bad_exchange": ("You start exchanges that lose material", "material", None),
    "missed_material": ("You miss combinations that win material", "material", None),
    "loses_material": ("Your moves allow combinations against you", "material", None),
    "allowed_pin": ("You walk into pins and skewers", "pin", None),
    "missed_pin": ("You miss pins and skewers", "pin", None),
    "allowed_discovered": ("You overlook discovered attacks", "discovered", None),
    "missed_discovered": ("You miss your own discovered attacks", "discovered", None),
}


def _article_piece(counter: Counter, total: int):
    if counter:
        piece, n = counter.most_common(1)[0]
        if n >= max(2, 0.4 * total):
            return piece
    return None


def fingerprint(user_moves: list[tuple[dict, dict]], limit: int = 5) -> list[dict]:
    """Recurring mistake patterns, strongest first."""
    mistakes = [(g, m) for g, m in user_moves if m["loss"] >= 10]
    groups = defaultdict(list)
    for g, m in mistakes:
        tags = json.loads(m["motifs"] or "[]")
        for t in tags:
            if t in MOTIFS:
                groups[t].append((g, m))
        if m["mistake_type"] == "positional":
            groups["positional"].append((g, m))
    out = []
    for tag, items in groups.items():
        if len(items) < 3:
            continue
        details = [json.loads(m["details"] or "{}") for _, m in items]
        if tag == "positional":
            title, theme, piece = "Your quiet moves lose ground", "positional", None
        else:
            template, theme, key = MOTIFS[tag]
            piece = _article_piece(Counter(d[key] for d in details if key in d), len(items)) if key else None
            title = template.format(pieces=f"{piece}s" if piece else "pieces", piece=piece or "").replace("  ", " ")
        phases = Counter(m["phase"] for _, m in items)
        phase, n = phases.most_common(1)[0]
        if n / len(items) >= 0.6:
            title += f" in the {phase}"
        ahead = sum(1 for _, m in items if m["win_before"] >= 65) / len(items)
        behind = sum(1 for _, m in items if m["win_before"] <= 35) / len(items)
        if ahead >= 0.55:
            title += " when you are ahead"
        elif behind >= 0.55:
            title += " when you are under pressure"
        total = sum(m["loss"] for _, m in items)
        worst = sorted(items, key=lambda gm: (-gm[1]["loss"], -(gm[0]["end_time"] or 0)))[:5]
        games = len({g["id"] for g, _ in items})
        out.append({
            "tag": tag, "title": title, "theme": theme, "phase": phase, "count": len(items), "games": games,
            "share": round(100 * len(items) / max(1, len(mistakes))), "total_loss": round(total),
            "examples": [example(g, m) for g, m in worst],
        })
    # "Loses material" and "positional" are catch-alls: specific patterns come first.
    out.sort(key=lambda f: (f["tag"] in ("positional", "loses_material", "missed_material"), -f["total_loss"]))
    return out[:limit]


def habits(entries, user_moves, opp_moves) -> list[dict]:
    out = []
    blunders = [(g, m) for g, m in user_moves if m["grade"] in ("blunder", "miss")]
    timed = [(g, m) for g, m in blunders if m["time_spent"] is not None and g["time_class"] != "bullet"]
    if len(timed) >= 5:
        fast = [(g, m) for g, m in timed if m["time_spent"] <= 5 and (m["clock"] or 0) > 60]
        share = round(100 * len(fast) / len(timed))
        if share >= 15:
            out.append({"title": f"{share}% of your blunders are played in 5 seconds or less",
                        "text": "You had time on the clock. Before moving, check every capture and check your opponent has.",
                        "examples": [example(g, m) for g, m in sorted(fast, key=lambda x: -x[1]["loss"])[:5]]})

    won, total, failed = conversion(entries, user_moves)
    owon, ototal, _ = conversion(entries, opp_moves)
    if total >= 5:
        pct = round(100 * won / total)
        text = f"You won {won} of the {total} games where you were clearly winning."
        if ototal >= 5:
            text += f" Your opponents converted {round(100 * owon / ototal)}% of theirs."
        out.append({"title": f"Winning positions converted: {pct}%", "text": text, "converted": pct,
                    "examples": [example(g, m) for g, m in sorted(failed, key=lambda x: -(x[0]['end_time'] or 0))[:5]]})
    lost_time = [g for g, _ in entries if g["termination"] == "time" and g["result"] == "loss"]
    if len(lost_time) >= 3:
        share = round(100 * len(lost_time) / len(entries))
        out.append({"title": f"{len(lost_time)} games lost on time ({share}%)",
                    "text": "Decide quickly in the opening and keep a reserve for the critical moments.",
                    "examples": [], "games": [{"game_id": g["id"], "game": game_label(g)} for g in lost_time[-5:]]})
    return out


def opening_table(entries) -> list[dict]:
    groups = defaultdict(list)
    for g, st in entries:
        if g["platform"] != "sparring":
            groups[(g["user_color"], openings.family(g["opening"]))].append((g, st))
    out = []
    for (color, name), items in groups.items():
        res = Counter(g["result"] for g, _ in items)
        r, _ = rate(items, "user", "opening")
        opp, _ = rate(items, "opp", "opening")
        out.append({
            "color": color, "name": name, "games": len(items), "wins": res["win"], "draws": res["draw"],
            "losses": res["loss"], "score": round(100 * (res["win"] + 0.5 * res["draw"]) / len(items)),
            "loss_rate": round(r or 0, 1), "opp_loss_rate": round(opp or 0, 1),
            "game_ids": [g["id"] for g, _ in items][-10:],
        })
    return sorted(out, key=lambda o: -o["games"])


def area_infos(entries, user_moves) -> tuple[list[dict], list[str]]:
    """Every area compared with the opponents, and the areas worth working on, weakest first."""
    total_weight = sum(g["weight"] or 1 for g, _ in entries) or 1
    areas = []
    for a in AREAS:
        user, n = rate(entries, "user", a)
        opp, _ = rate(entries, "opp", a)
        enough = user is not None and n >= MIN_MOVES[a]
        info = {"id": a, "label": AREA_LABELS[a], "unit": AREA_UNIT[a], "enough": enough, "samples": n}
        if user is not None and opp is not None:
            per_game = sum((g["weight"] or 1) * st["user"][a]["loss"] for g, st in entries) / total_weight
            if a == "time":
                gap = user - opp
            else:
                moves_per_game = sum(st["user"][a]["n"] for _, st in entries) / max(1, len(entries))
                gap = (user - opp) * moves_per_game / 100
            diff = user - opp
            near = abs(diff) <= max(SMOOTH[a] / 4, 0.1 * opp)
            verdict = "about the same as" if near else "better than" if diff < 0 else "worse than"
            ev = sorted(((g, m) for g, m in user_moves if blames(m, a) and m["loss"] >= 10),
                        key=lambda gm: (-gm[1]["loss"], -(gm[0]["end_time"] or 0)))[:8]
            info.update({
                "rate": round(user, 1), "benchmark": round(opp, 1), "score": score_of(a, user, opp),
                "verdict": verdict, "per_game": round(per_game, 1),
                "priority": round(per_game + 1.5 * max(0.0, gap), 2),
                "trend": trend_of(entries, a), "examples": [example(g, m) for g, m in ev],
            })
        areas.append(info)
    ranked = sorted((a for a in areas if a["enough"] and a["priority"] > 0), key=lambda a: -a["priority"])
    return areas, [a["id"] for a in ranked]


def conversion(entries, moves) -> tuple[int, int, list]:
    """(games won, games clearly winning, [(game, move that let it slip)]) for one side's moves."""
    by_game = defaultdict(list)
    for g, m in moves:
        by_game[g["id"]].append(m)
    won = total = 0
    failed = []
    for g, _ in entries:
        ms = by_game.get(g["id"], [])
        peak = next((m for m in ms if m["win_before"] >= 85 and m["move_number"] >= 8), None)
        if not peak:
            continue
        total += 1
        mine = ms[0]["is_user"]
        success = g["result"] == ("win" if mine else "loss")
        won += success
        if not success:
            failed.append((g, max((m for m in ms if m["ply"] >= peak["ply"]), key=lambda m: m["loss"])))
    return won, total, failed


def load(db: DB):
    games = db.query("SELECT * FROM games WHERE status='done' ORDER BY end_time, id")
    rows = db.query(
        "SELECT m.game_id, m.ply, m.color, m.is_user, m.move_number, m.phase, m.loss, m.accuracy, m.grade, "
        "m.mistake_type, m.motifs, m.details, m.time_pressure, m.time_spent, m.clock, m.win_before, m.win_after, "
        "m.san, m.piece, m.fen FROM moves m JOIN games g ON g.id=m.game_id WHERE g.status='done' ORDER BY m.game_id, m.ply")
    by_game = defaultdict(list)
    for r in rows:
        by_game[r["game_id"]].append(r)
    return games, by_game


def compute(db: DB) -> dict:
    cached = getattr(db, "_profile", None)
    version = db.version
    if cached and cached[0] == version:
        return cached[1]
    games, by_game = load(db)
    entries = [(g, game_stats(g, by_game[g["id"]])) for g in games]
    user_moves = [(g, m) for g in games for m in by_game[g["id"]] if m["is_user"]]
    opp_moves = [(g, m) for g in games for m in by_game[g["id"]] if not m["is_user"]]
    areas, order = area_infos(entries, user_moves)

    ratings = defaultdict(list)
    for g in games:
        if g["platform"] in ("chesscom", "lichess") and g["user_rating"]:
            ratings[f"{g['platform']} {g['time_class']}"].append([g["end_time"], g["user_rating"]])
    accs = [(g["user_accuracy"], g["weight"] or 1) for g in games if g["user_accuracy"] is not None]
    real = [g for g in games if g["platform"] != "sparring"]
    blunders = sum(1 for _, m in user_moves if m["grade"] == "blunder")
    by_phase = {}
    for phase in ("opening", "middlegame", "endgame"):
        mine = [m for _, m in user_moves if m["phase"] == phase]
        theirs = [m for _, m in opp_moves if m["phase"] == phase]
        by_phase[phase] = {
            "moves": len(mine),
            "blunder_rate": round(100 * sum(m["grade"] == "blunder" for m in mine) / len(mine), 1) if mine else None,
            "opp_blunder_rate": round(100 * sum(m["grade"] == "blunder" for m in theirs) / len(theirs), 1) if theirs else None,
        }
    result = {
        "games": len(games),
        "overview": {
            "accuracy": round(sum(a * w for a, w in accs) / sum(w for _, w in accs), 1) if accs else None,
            "blunders_per_game": round(blunders / len(games), 2) if games else None,
            "win_rate": round(100 * sum({"win": 1, "draw": 0.5}.get(g["result"], 0) for g in real) / len(real)) if real else None,
        },
        "areas": areas,
        "order": order,
        "by_phase": by_phase,
        "fingerprint": fingerprint(user_moves),
        "habits": habits(entries, user_moves, opp_moves),
        "openings": opening_table(entries),
        "ratings": dict(ratings),
    }
    for f in result["fingerprint"]:
        f["theme_label"] = tactics.THEME_LABELS.get(f["theme"], f["theme"])
    db._profile = (version, result)
    return result


def area_rate_since(db: DB, area: str, start_ts: int):
    """(rate, number of games) for games finished after a moment in time."""
    games = db.query("SELECT * FROM games WHERE status='done' AND end_time>=?", (start_ts,))
    entries = []
    for g in games:
        moves = db.query("SELECT * FROM moves WHERE game_id=?", (g["id"],))
        entries.append((g, game_stats(g, moves)))
    r, _ = rate(entries, "user", area)
    return r, len(games)
