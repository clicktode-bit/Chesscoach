"""Cut a small, well-rated, evenly spread puzzle pack out of the Lichess puzzle database (CC0).

    python -I make_puzzles.py <lichess_db_puzzle.csv.zst> <output .tsv.gz>
"""
import csv
import gzip
import io
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

import chess
import zstandard

source, target = Path(sys.argv[1]), Path(sys.argv[2])
PER_CELL = 230
random.seed(20261203)


def theme_of(tags):
    if any(t.startswith("mate") or t.endswith("Mate") for t in tags):
        return "mate"
    for theme, wanted in (("fork", ("fork",)), ("pin", ("pin", "skewer")), ("discovered", ("discoveredAttack", "doubleCheck")),
                          ("hanging", ("hangingPiece",)), ("defence", ("defensiveMove",)), ("endgame", ("endgame",)),
                          ("material", ("crushing", "advantage", "trappedPiece", "material"))):
        if any(w in tags for w in wanted):
            return theme
    return "positional"


cells = defaultdict(list)
seen = defaultdict(int)
total = 0
with open(source, "rb") as raw:
    stream = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(raw), encoding="utf-8", newline="")
    reader = csv.reader(stream)
    header = next(reader)
    assert header[:8] == ["PuzzleId", "FEN", "Moves", "Rating", "RatingDeviation", "Popularity", "NbPlays", "Themes"], header
    for row in reader:
        total += 1
        rating, deviation, popularity, plays = int(row[3]), int(row[4]), int(row[5]), int(row[6])
        if not (400 <= rating < 2500) or deviation > 90 or popularity < 88 or plays < 400:
            continue
        tags = row[7].split()
        moves = row[2].split()
        if len(moves) < 2 or len(moves) > 10:
            continue
        key = (rating // 100, theme_of(tags))
        seen[key] += 1
        item = (row[0], row[1], moves, rating, tags)
        if len(cells[key]) < PER_CELL:
            cells[key].append(item)
        else:
            j = random.randrange(seen[key])
            if j < PER_CELL:
                cells[key][j] = item

out = []
for (_, theme), items in sorted(cells.items()):
    for ident, fen, moves, rating, tags in items:
        if not re.fullmatch(r"[A-Za-z0-9]{4,8}", ident) or not all(re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbn]?", m) for m in moves):
            continue
        board = chess.Board(fen)
        ok = True
        for i, u in enumerate(moves):
            m = chess.Move.from_uci(u)
            if not board.is_legal(m):
                ok = False
                break
            board.push(m)
            if i == 0:
                start = board.fen()
        if not ok:
            continue
        clean = " ".join(t for t in tags if re.fullmatch(r"[A-Za-z0-9]+", t))
        out.append("\t".join((ident, start, " ".join(moves[1:]), moves[0], str(rating), theme, clean)))
random.shuffle(out)
target.parent.mkdir(parents=True, exist_ok=True)
with open(target, "wb") as handle:
    with gzip.GzipFile(filename="", mode="wb", fileobj=handle, compresslevel=9, mtime=0) as packed:
        packed.write(("\n".join(out) + "\n").encode("utf-8"))
by_theme = defaultdict(int)
for line in out:
    by_theme[line.split("\t")[5]] += 1
print(f"read {total:,} puzzles, kept {len(out):,}, {target.stat().st_size / 1048576:.1f} MB")
print(dict(by_theme))
