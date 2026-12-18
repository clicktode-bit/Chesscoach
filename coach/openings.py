"""Opening knowledge: used to mark 'book' moves and to name openings offline.

LINES is a short list of what people commonly play (the bots follow it). Naming and book moves
also draw on the much larger collection in opening_data.py.
"""

from __future__ import annotations

import functools
import re

import chess

from .opening_data import POSITIONS

LINES = """
King's Pawn Game|e4 e5
King's Pawn Game: Open|e4 e5 Nf3 Nc6
Italian Game|e4 e5 Nf3 Nc6 Bc4
Italian Game: Giuoco Piano|e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4 cxd4 Bb4+
Italian Game: Giuoco Pianissimo|e4 e5 Nf3 Nc6 Bc4 Bc5 d3 Nf6 c3 d6 O-O O-O
Italian Game: Evans Gambit|e4 e5 Nf3 Nc6 Bc4 Bc5 b4 Bxb4 c3 Ba5 d4
Italian Game: Two Knights Defense|e4 e5 Nf3 Nc6 Bc4 Nf6 d3 Bc5
Italian Game: Fried Liver Attack|e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Na5 Bb5+ c6 dxc6 bxc6
Ruy Lopez|e4 e5 Nf3 Nc6 Bb5
Ruy Lopez: Morphy Defense|e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O h3
Ruy Lopez: Berlin Defense|e4 e5 Nf3 Nc6 Bb5 Nf6 O-O Nxe4 d4 Nd6 Bxc6 dxc6 dxe5 Nf5
Ruy Lopez: Exchange Variation|e4 e5 Nf3 Nc6 Bb5 a6 Bxc6 dxc6 O-O
Scotch Game|e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Nf6 Nxc6 bxc6 e5
Scotch Game: Classical|e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Bc5 Be3 Qf6 c3
Four Knights Game|e4 e5 Nf3 Nc6 Nc3 Nf6 Bb5 Bb4 O-O O-O d3 d6
Petrov's Defense|e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4 d4 d5 Bd3
Philidor Defense|e4 e5 Nf3 d6 d4 Nf6 Nc3 Nbd7 Bc4 Be7
Vienna Game|e4 e5 Nc3 Nf6 f4 d5 fxe5 Nxe4
Vienna Game: Anderssen Defense|e4 e5 Nc3 Nc6 Bc4 Nf6 d3
King's Gambit|e4 e5 f4 exf4 Nf3 g5
King's Gambit Declined|e4 e5 f4 Bc5 Nf3 d6
Bishop's Opening|e4 e5 Bc4 Nf6 d3 c6 Nf3 d5
Center Game|e4 e5 d4 exd4 Qxd4 Nc6 Qe3
Wayward Queen Attack|e4 e5 Qh5 Nc6 Bc4 g6 Qf3 Nf6
Sicilian Defense|e4 c5
Sicilian Defense: Open|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3
Sicilian Defense: Najdorf Variation|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6
Sicilian Defense: Dragon Variation|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6 Be3 Bg7 f3 O-O
Sicilian Defense: Classical Variation|e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6 Bg5 e6 Qd2
Sicilian Defense: Sveshnikov Variation|e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 e5 Ndb5 d6 Bg5 a6
Sicilian Defense: Accelerated Dragon|e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6 Nc3 Bg7 Be3 Nf6
Sicilian Defense: Taimanov Variation|e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nc6 Nc3 Qc7 Be3 a6
Sicilian Defense: Kan Variation|e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6 Bd3 Bc5
Sicilian Defense: Alapin Variation|e4 c5 c3 d5 exd5 Qxd5 d4 Nf6 Nf3
Sicilian Defense: Alapin, 2...Nf6|e4 c5 c3 Nf6 e5 Nd5 d4 cxd4 Nf3
Sicilian Defense: Closed|e4 c5 Nc3 Nc6 g3 g6 Bg2 Bg7 d3 d6
Sicilian Defense: Rossolimo Variation|e4 c5 Nf3 Nc6 Bb5 g6 O-O Bg7
Sicilian Defense: Moscow Variation|e4 c5 Nf3 d6 Bb5+ Bd7 Bxd7+ Qxd7
Sicilian Defense: Smith-Morra Gambit|e4 c5 d4 cxd4 c3 dxc3 Nxc3 Nc6 Nf3
French Defense|e4 e6 d4 d5
French Defense: Advance Variation|e4 e6 d4 d5 e5 c5 c3 Nc6 Nf3 Qb6 a3
French Defense: Exchange Variation|e4 e6 d4 d5 exd5 exd5 Nf3 Nf6 Bd3 Bd6
French Defense: Winawer Variation|e4 e6 d4 d5 Nc3 Bb4 e5 c5 a3 Bxc3+ bxc3 Ne7
French Defense: Classical Variation|e4 e6 d4 d5 Nc3 Nf6 Bg5 Be7 e5 Nfd7
French Defense: Tarrasch Variation|e4 e6 d4 d5 Nd2 Nf6 e5 Nfd7 Bd3 c5 c3 Nc6
Caro-Kann Defense|e4 c6 d4 d5
Caro-Kann Defense: Advance Variation|e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2 c5
Caro-Kann Defense: Classical Variation|e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6 h4 h6 Nf3 Nd7
Caro-Kann Defense: Karpov Variation|e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7 Nf3 Ngf6
Caro-Kann Defense: Exchange Variation|e4 c6 d4 d5 exd5 cxd5 Bd3 Nc6 c3 Nf6
Caro-Kann Defense: Panov Attack|e4 c6 d4 d5 exd5 cxd5 c4 Nf6 Nc3 e6 Nf3
Caro-Kann Defense: Two Knights|e4 c6 Nc3 d5 Nf3 Bg4 h3 Bxf3 Qxf3
Caro-Kann Defense: Fantasy Variation|e4 c6 d4 d5 f3 e6 Nc3
Scandinavian Defense|e4 d5 exd5 Qxd5 Nc3 Qa5 d4 Nf6 Nf3
Scandinavian Defense: Modern|e4 d5 exd5 Nf6 d4 Nxd5 Nf3 g6
Alekhine's Defense|e4 Nf6 e5 Nd5 d4 d6 Nf3
Pirc Defense|e4 d6 d4 Nf6 Nc3 g6 Nf3 Bg7 Be2 O-O
Modern Defense|e4 g6 d4 Bg7 Nc3 d6
Queen's Pawn Game|d4 d5
Queen's Pawn Game: London|d4 d5 Bf4 Nf6 e3 c5 c3 Nc6 Nd2
London System|d4 d5 Nf3 Nf6 Bf4 e6 e3 Bd6 Bg3 O-O Bd3 c5 c3
London System: vs King's Indian|d4 Nf6 Nf3 g6 Bf4 Bg7 e3 O-O Be2 d6 h3
Queen's Gambit|d4 d5 c4
Queen's Gambit Declined|d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3 h6 Bh4 b6
Queen's Gambit Declined: Exchange|d4 d5 c4 e6 Nc3 Nf6 cxd5 exd5 Bg5 Be7 e3
Queen's Gambit Accepted|d4 d5 c4 dxc4 Nf3 Nf6 e3 e6 Bxc4 c5 O-O a6
Slav Defense|d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 a4 Bf5 e3 e6 Bxc4 Bb4
Semi-Slav Defense|d4 d5 c4 c6 Nf3 Nf6 Nc3 e6 e3 Nbd7 Bd3 dxc4 Bxc4 b5
Albin Countergambit|d4 d5 c4 e5 dxe5 d4 Nf3 Nc6
Blackmar-Diemer Gambit|d4 d5 e4 dxe4 Nc3 Nf6 f3
Colle System|d4 d5 Nf3 Nf6 e3 e6 Bd3 c5 c3 Nc6
Trompowsky Attack|d4 Nf6 Bg5 Ne4 Bf4 c5
Indian Defense|d4 Nf6 c4
King's Indian Defense|d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O Be2 e5 O-O Nc6 d5 Ne7
King's Indian Defense: Saemisch|d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 f3 O-O Be3
Grunfeld Defense|d4 Nf6 c4 g6 Nc3 d5 cxd5 Nxd5 e4 Nxc3 bxc3 Bg7
Nimzo-Indian Defense|d4 Nf6 c4 e6 Nc3 Bb4 e3 O-O Bd3 d5 Nf3 c5
Nimzo-Indian Defense: Classical|d4 Nf6 c4 e6 Nc3 Bb4 Qc2 O-O a3 Bxc3+ Qxc3
Queen's Indian Defense|d4 Nf6 c4 e6 Nf3 b6 g3 Ba6 b3 Bb4+ Bd2 Be7
Catalan Opening|d4 Nf6 c4 e6 g3 d5 Bg2 Be7 Nf3 O-O O-O dxc4 Qc2
Bogo-Indian Defense|d4 Nf6 c4 e6 Nf3 Bb4+ Bd2 Qe7
Benoni Defense|d4 Nf6 c4 c5 d5 e6 Nc3 exd5 cxd5 d6 e4 g6
Benko Gambit|d4 Nf6 c4 c5 d5 b5 cxb5 a6
Budapest Gambit|d4 Nf6 c4 e5 dxe5 Ng4
Dutch Defense|d4 f5 g3 Nf6 Bg2 e6 Nf3 Be7 O-O O-O c4
Englund Gambit|d4 e5 dxe5 Nc6 Nf3 Qe7
English Opening|c4 e5 Nc3 Nf6 Nf3 Nc6 g3
English Opening: Symmetrical|c4 c5 Nf3 Nf6 Nc3 Nc6 g3 g6 Bg2 Bg7
English Opening: Anglo-Indian|c4 Nf6 Nc3 e6 e4 d5
Reti Opening|Nf3 d5 c4 e6 g3 Nf6 Bg2 Be7 O-O
King's Indian Attack|Nf3 d5 g3 Nf6 Bg2 c6 O-O Bg4 d3
Zukertort Opening|Nf3 Nf6 g3 g6 Bg2 Bg7 O-O O-O
Bird's Opening|f4 d5 Nf3 Nf6 e3 g6
Larsen's Opening|b3 e5 Bb2 Nc6 e3 d5 Bb5
King's Fianchetto Opening|g3 d5 Bg2 e5
"""


def _build():
    book: dict[str, str] = {}
    lengths: dict[str, int] = {}
    for line in LINES.strip().splitlines():
        name, moves = line.split("|")
        board = chess.Board()
        tokens = moves.split()
        for i, san in enumerate(tokens, start=1):
            board.push_san(san)
            key = board.epd()
            # The shortest line passing through a position names it best.
            if key not in book or len(tokens) < lengths[key]:
                book[key] = name
                lengths[key] = len(tokens)
    return book


BOOK = _build()


def _popularity():
    """How many book lines run through each position: a rough measure of how common it is."""
    seen: dict[str, int] = {}
    for line in LINES.strip().splitlines():
        board = chess.Board()
        for san in line.split("|")[1].split():
            board.push_san(san)
            seen[board.epd()] = seen.get(board.epd(), 0) + 1
    return seen


POPULARITY = _popularity()


@functools.lru_cache(maxsize=None)
def _library():
    """The large Lichess collection: (positions on some opening line, {position: name})."""
    positions, names = set(), {}
    for line in POSITIONS.splitlines():
        epd, _, name = line.partition("|")
        positions.add(epd)
        if name:
            names[epd] = name
    return positions, names


def in_book(board: chess.Board) -> bool:
    epd = board.epd()
    return epd in BOOK or epd in _library()[0]


def continuations(board: chess.Board) -> dict:
    """{move: weight} for the moves that keep a well-known opening going from here.

    Only the short list above is used: it holds what people really play, not every sideline.
    """
    if board.fullmove_number > 12 or not (board.fen() == chess.STARTING_FEN or board.epd() in BOOK):
        return {}
    out = {}
    for move in board.legal_moves:
        board.push(move)
        weight = POPULARITY.get(board.epd())
        board.pop()
        if weight:
            out[move] = weight
    return out


def name_for(moves) -> str:
    """Name of the deepest book position reached by this move list from the start."""
    board = chess.Board()
    names = _library()[1]
    name = ""
    for i, mv in enumerate(moves):
        if i > 36:
            break
        board.push(mv)
        epd = board.epd()
        name = names.get(epd) or BOOK.get(epd) or name
    return name


def clean_chesscom(eco_url: str) -> str:
    seg = (eco_url or "").rstrip("/").split("/")[-1]
    seg = re.split(r"(?:-|\.\.\.)?\d+\.", seg)[0]
    seg = seg.split("...")[0]
    return seg.replace("-", " ").strip(" .")


def family(name: str) -> str:
    """Group variations under one opening name."""
    if not name:
        return "Unknown"
    name = name.split(":")[0].split(",")[0].replace("Caro Kann", "Caro-Kann")
    m = re.match(r"^(.*?\b(?:Defense|Defence|Game|Opening|Gambit|Attack|System|Countergambit))\b(\s+(?:Declined|Accepted))?", name)
    if m:
        return (m.group(1) + (m.group(2) or "")).strip()
    return name.strip()
