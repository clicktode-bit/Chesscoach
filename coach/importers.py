"""Getting games from Chess.com, Lichess and pasted PGN."""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote

import chess
import chess.pgn
import requests

from . import openings
from .db import DB, now

USER_AGENT = "ChessCoach-local/1.0"
TIMEOUT = 30
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{2,30}$")
PLATFORMS = {"chesscom": "Chess.com", "lichess": "Lichess"}
DRAWS = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}


class ImportError_(RuntimeError):
    pass


def _get(session, url, accept="application/json", params=None, stream=False):
    label = "Chess.com" if "chess.com" in url else "Lichess"
    for attempt in range(3):
        try:
            r = session.get(url, headers={"User-Agent": USER_AGENT, "Accept": accept},
                            params=params, timeout=TIMEOUT, stream=stream)
        except requests.RequestException as exc:
            if attempt == 2:
                raise ImportError_(f"Could not reach {label}. Check your internet connection.") from exc
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code == 429:
            time.sleep(60 if label == "Lichess" else 20 * (attempt + 1))  # Lichess asks for a full minute after a 429
            continue
        if r.status_code == 404:
            raise ImportError_(f"That username was not found on {label}.")
        if r.status_code != 200:
            if attempt == 2:
                raise ImportError_(f"{label} answered with error {r.status_code}. Try again later.")
            time.sleep(3)
            continue
        return r
    raise ImportError_(f"{label} is rate limiting requests. Try again in a few minutes.")


def verify_user(platform: str, username: str, session=None) -> str:
    """Return the account's canonical spelling, or raise if it does not exist."""
    username = username.strip()
    if not NAME_RE.match(username):
        raise ImportError_("A username has 2-30 letters, numbers, underscores or hyphens.")
    s = session or requests.Session()
    if platform == "chesscom":
        data = _get(s, f"https://api.chess.com/pub/player/{quote(username.lower())}").json()
        url = data.get("url", "")
        tail = url.rstrip("/").split("/")[-1]
        return tail if tail.lower() == username.lower() else data.get("username", username)
    if platform == "lichess":
        data = _get(s, f"https://lichess.org/api/user/{quote(username)}").json()
        if data.get("disabled"):
            raise ImportError_("That Lichess account is closed.")
        return data.get("username", username)
    raise ImportError_("Unknown platform.")


# ---------------------------------------------------------------- Chess.com

def chesscom_game(raw: dict, username: str):
    if raw.get("rules") != "chess" or not raw.get("pgn"):
        return None
    me = username.lower()
    white, black = raw.get("white") or {}, raw.get("black") or {}
    if str(white.get("username", "")).lower() == me:
        color, mine, other = "white", white, black
    elif str(black.get("username", "")).lower() == me:
        color, mine, other = "black", black, white
    else:
        return None
    res, opp = mine.get("result"), other.get("result")
    if not res or not opp:
        return None
    result = "win" if res == "win" else "draw" if res in DRAWS else "loss"
    ending = opp if result == "win" else res
    termination = {"resigned": "resignation", "checkmated": "checkmate", "timeout": "time",
                   "abandoned": "abandonment"}.get(ending, "draw" if result == "draw" else "other")
    game = chess.pgn.read_game(io.StringIO(raw["pgn"]))
    if game is None:
        return None
    moves = list(game.mainline_moves())
    if len(moves) < 4:
        return None
    name = openings.clean_chesscom(game.headers.get("ECOUrl", "")) or openings.name_for(moves) or "Unknown"
    url = raw.get("url", "")
    return {
        "platform": "chesscom", "platform_id": url.rstrip("/").split("/")[-1] or raw.get("uuid"),
        "pgn": raw["pgn"], "user_color": color, "result": result, "termination": termination,
        "time_class": raw.get("time_class", ""), "time_control": str(raw.get("time_control", "")),
        "end_time": int(raw.get("end_time", 0)), "url": url, "opening": name,
        "eco": game.headers.get("ECO", ""), "user_name": mine.get("username"),
        "user_rating": mine.get("rating"), "opp_name": other.get("username"),
        "opp_rating": other.get("rating"), "rated": int(bool(raw.get("rated"))), "ply_count": len(moves),
    }


def fetch_chesscom(username: str, since: int, limit: int, time_classes, session=None, progress=None, batch=None):
    """Newest games first, stopping at `since` (unix time) or after `limit` games.

    `batch` receives each month's games as soon as they arrive.
    """
    s = session or requests.Session()
    user = quote(username.lower())
    archives = _get(s, f"https://api.chess.com/pub/player/{user}/games/archives").json().get("archives", [])
    since_month = datetime.fromtimestamp(since, timezone.utc).strftime("%Y/%m") if since else ""
    out = []
    for url in reversed(archives):
        month = "/".join(url.rstrip("/").split("/")[-2:])
        if since_month and month < since_month:
            break
        if not url.startswith("https://api.chess.com/"):
            continue
        games = _get(s, url).json().get("games", [])
        first = len(out)
        for raw in sorted(games, key=lambda g: g.get("end_time", 0), reverse=True):
            if raw.get("time_class") not in time_classes or raw.get("end_time", 0) <= since:
                continue
            g = chesscom_game(raw, username)
            if g:
                out.append(g)
                if len(out) >= limit:
                    break
        if batch and len(out) > first:
            batch(out[first:])
        if len(out) >= limit:
            return out
        if progress:
            progress(len(out))
        time.sleep(0.2)
    return out


# ---------------------------------------------------------------- Lichess

def lichess_game(raw: dict, username: str):
    if raw.get("variant") != "standard" or not raw.get("pgn"):
        return None
    me = username.lower()
    players = raw.get("players") or {}
    color = None
    for c in ("white", "black"):
        if str(((players.get(c) or {}).get("user") or {}).get("id", "")).lower() == me:
            color = c
    if color is None:
        return None
    status = raw.get("status", "")
    if status in ("created", "started", "aborted", "noStart", "unknownFinish"):
        return None
    mine, other = players[color], players["black" if color == "white" else "white"]
    winner = raw.get("winner")
    result = "draw" if not winner else "win" if winner == color else "loss"
    termination = {"mate": "checkmate", "resign": "resignation", "outoftime": "time",
                   "timeout": "abandonment"}.get(status, "draw" if result == "draw" else "other")
    game = chess.pgn.read_game(io.StringIO(raw["pgn"]))
    if game is None:
        return None
    moves = list(game.mainline_moves())
    if len(moves) < 4:
        return None
    clock = raw.get("clock") or {}
    tc = f"{clock['initial']}+{clock.get('increment', 0)}" if "initial" in clock else game.headers.get("TimeControl", "")
    opening = (raw.get("opening") or {})
    speed = raw.get("speed", "")
    opp_user = other.get("user") or {}
    return {
        "platform": "lichess", "platform_id": raw["id"], "pgn": raw["pgn"], "user_color": color,
        "result": result, "termination": termination,
        "time_class": {"classical": "rapid", "ultraBullet": "bullet", "correspondence": "daily"}.get(speed, speed),
        "time_control": tc, "end_time": int(raw.get("lastMoveAt", raw.get("createdAt", 0)) // 1000),
        "url": f"https://lichess.org/{raw['id']}",
        "opening": opening.get("name") or openings.name_for(moves) or "Unknown", "eco": opening.get("eco", ""),
        "user_name": (mine.get("user") or {}).get("name"), "user_rating": mine.get("rating"),
        "opp_name": opp_user.get("name") or (f"Stockfish level {other.get('aiLevel')}" if other.get("aiLevel") else "Anonymous"),
        "opp_rating": other.get("rating"), "rated": int(bool(raw.get("rated"))), "ply_count": len(moves),
    }


def fetch_lichess(username: str, since: int, limit: int, time_classes, session=None, progress=None, batch=None):
    s = session or requests.Session()
    perf = []
    for tc in time_classes:
        perf += {"rapid": ["rapid", "classical"], "blitz": ["blitz"], "bullet": ["bullet"], "daily": ["correspondence"]}.get(tc, [])
    params = {"max": limit, "pgnInJson": "true", "clocks": "true", "opening": "true", "perfType": ",".join(perf)}
    if since:
        params["since"] = since * 1000 + 1000
    r = _get(s, f"https://lichess.org/api/games/user/{quote(username)}",
             accept="application/x-ndjson", params=params, stream=True)
    out = []
    try:
        for line in r.iter_lines():
            if not line:
                continue
            g = lichess_game(json.loads(line), username)
            if g and g["end_time"] > since:
                out.append(g)
                if len(out) % 10 == 0:
                    if batch:
                        batch(out[-10:])
                    if progress:
                        progress(len(out))
    except (requests.RequestException, ValueError) as exc:
        raise ImportError_("The Lichess download was interrupted. It will be retried at the next sync.") from exc
    return out[:limit]


# ---------------------------------------------------------------- PGN

def parse_pgn_text(text: str, color: str, known_names: set[str]):
    """Split pasted PGN into game records. `color` is 'auto', 'white' or 'black'."""
    stream = io.StringIO(text)
    out = []
    while True:
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        moves = list(game.mainline_moves())
        if game.errors:
            raise ImportError_(f"Game {len(out) + 1} has an illegal or unreadable move: {game.errors[0]}")
        if len(moves) < 2:
            continue
        h = game.headers
        if h.get("Variant", "Standard").lower() not in ("standard", "from position"):
            continue
        white, black = h.get("White", "White"), h.get("Black", "Black")
        mine = color
        if color == "auto":
            if white.lower() in known_names:
                mine = "white"
            elif black.lower() in known_names:
                mine = "black"
            else:
                raise ImportError_(f"Which side did you play in {white} vs {black}? Choose White or Black.")
        res = h.get("Result", "*")
        if res == "1/2-1/2":
            result = "draw"
        elif res in ("1-0", "0-1"):
            result = "win" if (res == "1-0") == (mine == "white") else "loss"
        else:
            result = "unknown"
        end = 0
        d = h.get("UTCDate") or h.get("Date", "")
        try:
            end = int(datetime.strptime(d, "%Y.%m.%d").replace(hour=12, tzinfo=timezone.utc).timestamp())
        except ValueError:
            end = now()
        exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
        pgn = game.accept(exporter)
        key = "|".join([white, black, h.get("Date", ""), " ".join(m.uci() for m in moves)])

        def rating(tag):
            try:
                return int(h.get(tag, ""))
            except ValueError:
                return None

        out.append({
            "platform": "pgn", "platform_id": hashlib.sha1(key.encode()).hexdigest()[:20], "pgn": pgn,
            "user_color": mine, "result": result, "termination": h.get("Termination", ""),
            "time_class": "otb", "time_control": h.get("TimeControl", ""), "end_time": end,
            "url": "", "opening": h.get("Opening") or openings.name_for(moves) or "Unknown",
            "eco": h.get("ECO", ""), "user_name": white if mine == "white" else black,
            "user_rating": rating("WhiteElo" if mine == "white" else "BlackElo"),
            "opp_name": black if mine == "white" else white,
            "opp_rating": rating("BlackElo" if mine == "white" else "WhiteElo"),
            "rated": 0, "ply_count": len(moves),
        })
    if not out:
        raise ImportError_("No games were found in that text.")
    return out


# ---------------------------------------------------------------- storage and sync

def store_games(db: DB, games: list[dict], account_id=None) -> int:
    added = 0
    with db.tx():
        for g in games:
            row = dict(g, account_id=account_id, imported_at=now(), status="pending")
            if db.insert("games", row, ignore=True):
                added += 1
    if added:
        db.bump()
    return added


def sync_account(db: DB, account: dict, session=None, progress=None, on_new=None) -> int:
    fetch = fetch_chesscom if account["platform"] == "chesscom" else fetch_lichess
    backfilled = bool(account["backfilled"])
    since = account["last_end_time"] if backfilled else 0
    limit = 1000 if backfilled else int(db.get("backfill"))
    added = 0

    def linked():
        return db.one("SELECT id FROM accounts WHERE id=?", (account["id"],)) is not None

    def save(games):
        # Saved as they arrive, so analysis starts at once and closing the app loses nothing.
        nonlocal added
        if linked():  # the account may be removed while the download is running
            n = store_games(db, games, account["id"])
            added += n
            if n and on_new:
                on_new()

    try:
        games = fetch(account["username"], since or 0, limit, db.get("time_classes"), session=session,
                      progress=progress, batch=save)
    except ImportError_ as exc:
        db.update("accounts", "id", account["id"], {"last_error": str(exc), "last_sync": now()})
        raise
    if not linked():
        return 0
    save(games)  # whatever the last batch did not cover
    newest = max([g["end_time"] for g in games], default=account["last_end_time"] or 0)
    db.update("accounts", "id", account["id"], {
        "last_sync": now(), "last_error": None, "backfilled": 1,
        "last_end_time": max(newest, account["last_end_time"] or 0),
    })
    return added
