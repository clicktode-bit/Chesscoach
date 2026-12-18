"""Turn the lichess-org/chess-openings tables (CC0) into a module of position -> opening name.

    python -I make_openings.py <folder with a.tsv..e.tsv> <output .py>
"""
import csv
import re
import sys
from pathlib import Path

import chess

source, target = Path(sys.argv[1]), Path(sys.argv[2])
ends, passing = {}, set()
count = 0
for letter in "abcde":
    with open(source / f"{letter}.tsv", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            name = row["name"].strip()
            if not re.fullmatch(r"[\w .,:'()\-&/!?+#]+", name):
                raise SystemExit(f"unexpected name: {name!r}")
            board = chess.Board()
            for token in row["pgn"].split():
                if token.endswith("."):
                    continue
                board.push_san(token)
                passing.add(board.epd())
            ends.setdefault(board.epd(), name)
            count += 1
lines = [f"{epd}|{name}" for epd, name in sorted(ends.items())]
lines += sorted(passing - set(ends))
text = ('"""Opening positions and names from the lichess-org/chess-openings collection (CC0, public domain).\n\n'
        'Generated; one position per line, followed by "|name" where a named line ends there.\n"""\n\n'
        'POSITIONS = """\\\n' + "\n".join(lines) + '\n"""\n')
target.write_text(text, encoding="utf-8")
print(f"{count} openings, {len(ends)} named positions, {len(passing)} positions, {target.stat().st_size // 1024} KB")
