"""Grade the games in data/chesscom_reviews.json and compare move by move with Chess.com's labels.

    python tools/compare_reviews.py --rows rows.json     # analyse (standard quality), keep the engine's numbers
    python tools/compare_reviews.py --rows rows.json     # again: re-grade from the kept numbers, no engine needed
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import chess
import chess.pgn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from coach import analysis  # noqa: E402
from coach.engine import QUALITY_NODES, Engine, find_stockfish  # noqa: E402

LABELS = ["brilliant", "great", "book", "best", "excellent", "good", "inaccuracy", "mistake", "miss", "blunder"]


def pgn_of(game: dict) -> str:
    board, pgn = chess.Board(), chess.pgn.Game()
    node = pgn
    for move in game["moves"]:
        node = node.add_variation(board.push_san(move["san"]))
    return str(pgn)


def analyse(games: list[dict], stockfish: str) -> dict:
    engine = Engine(find_stockfish(stockfish))
    out = {}
    try:
        for game in games:
            row = {"id": game["id"], "pgn": pgn_of(game), "user_color": game["my_colour"],
                   "time_control": game["time_control"]}
            out[game["id"]] = analysis.analyse_game(row, engine, QUALITY_NODES["standard"])[0]
            print("analysed", game["id"], flush=True)
    finally:
        engine.close()
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True, type=Path)
    ap.add_argument("--stockfish", default="")
    args = ap.parse_args()
    games = json.loads((ROOT / "data" / "chesscom_reviews.json").read_text(encoding="utf-8"))["games"]
    if not args.rows.exists():
        args.rows.write_text(json.dumps(analyse(games, args.stockfish)), encoding="utf-8")
    rows = json.loads(args.rows.read_text(encoding="utf-8"))
    table, skipped = Counter(), 0
    for game in games:
        for ours, theirs in zip(rows[game["id"]], game["moves"]):
            label = theirs["label"].lower()
            if label in LABELS:
                table[(ours["grade"], label)] += 1
            else:
                skipped += 1
    print("rows: ours, columns: Chess.com")
    print(f"{'':11}" + "".join(f"{c[:6]:>7}" for c in LABELS) + "  total")
    for o in LABELS:
        line = [table[(o, t)] for t in LABELS]
        print(f"{o:11}" + "".join(f"{n or '.':>7}" for n in line) + f"  {sum(line)}")
    print(f"{'total':11}" + "".join(f"{sum(table[(o, t)] for o in LABELS):>7}" for t in LABELS))
    total = sum(table.values())
    same = sum(table[(x, x)] for x in LABELS)
    print(f"same label: {same}/{total}; not compared (e.g. Forced): {skipped}")


if __name__ == "__main__":
    main()
