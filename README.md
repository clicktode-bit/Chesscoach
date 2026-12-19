# Chess Coach

A chess trainer that runs on your own computer. It imports your games, finds your
mistakes with Stockfish, builds a short daily plan around your weakest area, and
checks in later games whether that is working.

## Start it

Double-click **`ChessCoach.exe`**. It takes a few seconds to open.

It is the whole app in one file: its own window, no browser, no local web server,
no Python needed, engines and puzzles included. Move it wherever you like. To give it to someone
else, send `ChessCoach-friends.exe` instead (see below): `ChessCoach.exe` contains chess.com's artwork.

## Sending it to someone

Send the build for friends, not your own. Run `python build.py --friends` to make
`ChessCoach-friends.exe`: it is the same app without chess.com's artwork (pieces, grade badges,
sidebar icons, Hikaru's picture and the board sounds), which is not ours to pass on. It uses the
Lichess piece sets, its own drawn badges and icons, and sounds made inside the app. Your games and
training history are not inside either file; whoever runs it starts empty and links their own account.

- It is about 115 MB, and Gmail and many mail services block `.exe` files. Use Google
  Drive, a USB stick or similar.
- The file is not signed, so Windows may say "Windows protected your PC". Choose
  **More info**, then **Run anyway**.
- It needs 64-bit Windows 10 or 11. Windows 11 includes the Microsoft Edge WebView2 component it uses.
  The bundled Stockfish is the official "universal" build of Stockfish 19, which checks the processor
  when it starts and picks the fastest variant it can run, down to a plain 64-bit one. The human-like
  bots use Leela's CPU build, whose minimum processor has not been checked; if it cannot run, the
  bots fall back to Stockfish. Nobody has tried an older PC yet.
  The app starts Stockfish once to see that it answers, and if it does not, Settings says so in
  plain words. A second build placed in `engine\` as `stockfish-<name>.exe` is picked up
  automatically if the first one does not run.
- Several people on one PC: start with `ChessCoach.exe --profile Anna` for a separate set of games
  and history (kept under `profiles\Anna` in the data folder). Make one shortcut per person.
- It contains software and data by other people, some of it under the GPL (see
  [What is inside](#what-is-inside)). If you publish it beyond friends, offer the
  source code along with it.

## First five minutes

1. Enter your Chess.com or Lichess username. No password is needed; only public games are read.
2. Your recent games download and are analysed in the background. You can look around while it works.
3. Open **Today's plan** and do the three items.

The first results are rough. The coach waits for a fair sample of games before it
commits to a four-week focus.

## The pages

| Page | What you do there |
|---|---|
| **Home** | **Coach overview** first: where you stand, what your latest game showed and a box to ask the coach. Then your report: estimated rating, win rate, accuracy, rating chart, latest games, seven skill estimates and an activity calendar. Tabs for Blunders, Tactics, Openings, Conversion, Defence, Endgames and Clock link every number to the moves behind it, and each starts with **Train this**. |
| **Today's plan** | A 10, 15 or 30 minute plan: blunder cards, puzzles and a practice game. The 30 minute plan adds a few Level up positions and a short exercise; the 15 minute plan takes turns between them. **This week** counts days trained, positions practised and games against goals set by your daily time. Unfinished cards, puzzles and games carry over once. |
| **Train → Level up** | Your mistakes compared with how players around your rating, and about 300 points above, handle the same positions. Sorted into blind spots, next step, common traps and tough ones, with positions to practise. |
| **Train → Blunder cards** | Positions where you went wrong. Find the better move. A miss comes back tomorrow; a card retires after you solve it on three separate days. |
| **Train → Puzzles** | Sets matched to your level and weak spots, from your own games and about 39,000 puzzles built into the app. |
| **Train → Drills** | Short exercises (see [below](#exercises)), puzzle rush (3 or 5 minutes, survival, streak), classic endgames against Stockfish, replaying wins that got away and bad positions to hold, and the opening positions where you most often go wrong. |
| **Train → Sparring** | Five bot levels around your rating, with a clock and notes from the coach afterwards. |
| **Tools → Analysis board** | Any position: evaluation bar, the best three lines with arrows, adjustable depth, and what players of your level usually play there. Paste a FEN or PGN with Ctrl+V, or set the pieces up yourself. |
| **Tools → My games** | Every game with accuracy, move grades, an evaluation graph, a coach overview and an explanation of every move (see [below](#game-review)). Drag a piece to try your own idea. PGN paste or upload is here too. |
| **Tools → Ask coach** | Questions about your own games ("Why do I keep losing won endgames?"), with the positions to try again right in the answer (see [below](#ask-coach)). |
| **Progress** | Weekly summary, trends, and the before/after comparison since you started training. |
| **Settings** | Accounts, daily time, analysis depth, theme, board colours, piece style, sounds, colour-blind friendly colours (blue and orange instead of green and red) and the coach voice. |

## How to improve with it

- Do the plan most days. Fifteen minutes regularly beats two hours once a week.
- On a blunder card, work out checks, captures and threats for both sides before you move.
- Keep playing real games. They are how the coach measures whether training helps.
- Play slower time controls when you can; there is more to learn from them.
- After four weeks the coach judges the focus area on your new games. If it has not
  improved, it says so and changes the method, then the area.

## Exercises

| Exercise | What it trains |
|---|---|
| **Pick the safe move** | Two moves from a real position, one of them a blunder. Play the other, then see how the blunder is punished. |
| **Safe or blunder?** | One move from your games: is it bad? |
| **Spot the slip** | Step through a few moves of one of your games, both sides, and say which one went wrong. |
| **Board vision** | Remember where a piece stood, count the checking moves, find the undefended pieces, follow moves in your head. |
| **Best move, no hints** | Attacking, defending and quiet moves mixed, without being told which. |
| **Stop the threat** | Work out what the other side wants and find the defence. |
| **Opening fixer** | Early positions where your games went wrong. |
| **Clock sense** | One shared clock for ten positions. Some have a single good move, some many: spend your time where it matters. |
| **Mate patterns** | Back rank, smothered, Arabian and other named mates against the clock, with your best clean time. |
| **Blindfold mates** | The pieces are only written down; find the mate in one on an empty board. |
| **Endgame essentials** | Nine classic endings to win or draw against Stockfish at full strength, each with a note on how. |

Pick the safe move, Spot the slip, Best move, Opening fixer and Clock sense are made from
analysed games, so they need some first. Best move, Opening fixer and Clock sense accept
any move about as good as the engine's. Stop the threat, Mate patterns and Blindfold mates
have a level that moves with your first answers. Each card on the Drills page shows how
you have done lately.

## Game review

A game opens on the **coach overview**: how the opening went, where the game turned, the
chances your opponent gave you, accuracy by phase and one lesson to take away, with the key
moments one press away.

- **Every move is explained**, yours and your opponent's: what it does (captures, forks,
  pins, threats, defending, developing and so on), the engine's verdict, what was better and
  what to expect next. Blue arrows show what the move now threatens. **Every move
  explained** under the board lists the whole game as text.
- **Walk me through** steps through the game by itself and stops at your mistakes.
- **Retry my mistakes** puts you back in each position with the engine hidden. Find
  something better; the ones you miss can go to your blunder cards.
- Trying your own moves, here or on the analysis board, explains those moves too.

The descriptions are read from the position by the app's own rules, so quiet moves with no
concrete point get a short, plain one. How good a move is always comes from Stockfish.

- **Why a costly move is costly**: when nothing drops at once, the review compares where the
  expected line leads with where the engine's best move leads, and names the difference that
  shows on the board (material given up, a chance missed, a chased piece, an open file next to
  the king, an isolated or doubled pawn, a passed pawn given away and so on).
- **Badges on the board** show each move's grade on the square it landed on: brilliant, great,
  best, excellent, book, inaccuracy, missed chance, mistake and blunder (a good move gets none).
  They are chess.com's own pictures in your own build, and plain round badges (!!, !, ★, ✓, B, ?!,
  ×, ?, ??) in the build for friends. The **Green** board is the default for new installs.
- **Time per move**: under the move list, bars show how many seconds each move took: yours green,
  your costly moves highlighted, your opponent's grey. Click a bar to jump to that move.
- **Coach voice** (Settings → App): the plain coach, or "Hikaru" (fan-made lines with chess.com's
  coach picture; only in your own build).
- **Reviewed games**: a game counts as reviewed once you have looked at all its mistakes or
  replayed them. My games has a Review column and filter; Home names the next game to review.

## Ask coach

Ask in your own words; small typos are fine. It answers about:

- why you lose, blunders, hanging pieces, forks, pins, mates, threats, material
- won games you let slip, endgames, openings, playing White or Black, the clock
- your rating, higher rated opponents, tilt after a loss, strengths and best moves
- your last game, one move ("explain move 17"), today's plan, chess words ("what is a skewer?")

It opens with where you stand, and each answer says what to try and offers the next
question. **show more**, **why?** and **how do I fix that?** follow on from the last answer.
Press a position in an answer to get a board there: move a piece to find something better
than what was played, and Stockfish says whether it is. **Show answer** draws the best move
and the one played, with both lines.

## Level up: you next to other players

The app has small neural networks (Maia) built in that say how likely a player of a given
rating is to choose each move. Every position where somebody slipped in your analysed
games is put to the network for your rating and to one about 300 points above (on
Chess.com the networks cover about 775 to 1575; on Lichess 1100 to 1900). Your costly
moves are then sorted:

- **Blind spots**: most players at your level find the better move. Fix these first.
- **Next step**: players a step up find it noticeably more often.
- **Common traps**: many players at your level go wrong the same way.
- **Tough ones**: hard even for stronger players.

**Practise** gives you positions from your games and your opponents' with one clearly best
move. A miss comes back another day; a position missed and then solved is asked once more
a few days later. The score compares your first tries with what the networks expect of
each level in the same positions. The same comparison appears under mistakes in game review
and after blunder cards, and **Ask coach** answers "What separates me from stronger
players?".

The percentages are estimates for moves made in real games, mostly blitz; with unlimited
time you should beat them. Everything runs on your computer. The first comparison takes
under a minute on a fast PC, a few minutes on a slow one, and runs in the background.

## What the numbers mean

- **Win-chance points**: a move that turns a 60% winning chance into 40% costs 20 points.
- **Score out of 100** on the report tabs: 50 means level with the opponents in your games,
  who are normally close to your rating. Higher is better.
- **Estimated Elo** is the rating that would explain your results against those opponents.
- **Your Elos** move your rating up or down by how you compare with your opponents in
  that skill. They are rough guides, not official ratings.
- **Accuracy** is this app's own calculation, so it will not exactly match Chess.com or Lichess. Its move curve was fitted to one player's Chess.com games and typically lands within about 6 points of Chess.com's number for a game (about 1 to 2 points off on average).

## Move grades

**Brilliant (!!)** is a sound sacrifice: a move that offers material (the piece that
moved, or another one left to be taken; a knight or bishop for two pawns counts) and is
the engine's choice or as good. The position must not be worse afterwards, the game must
not already be won without the sacrifice, and a piece that was already hanging after your
previous move is not praised again. A trapped piece grabbing something on its way out does
not count, nor does an offer whose acceptance leaves nobody able to win. Other apps draw
these lines differently, so their counts will not match exactly.

**Great** is the only good move in a position. The rest go by how many win-chance points
the move gave away. Games analysed with an older version are re-graded automatically.

## How puzzles are chosen

Your **puzzle rating** starts from the performance rating of your last 50 games (the rating
that would explain those results; puzzle numbers run about 300 above Chess.com ratings) in
the time control you mostly play. Every first try at a puzzle then moves it up or down. A
solve after pressing **Hint** does not count as solved.

A set made for you leans towards the themes that cost you most in your last 100 analysed
games and that you miss most in puzzles, with no theme taking more than half. Themes you
struggle with are served a little easier, themes you solve well a little harder. When
tactics are your focus, the daily plan mixes your weak tactical patterns, so the set does
not give the answer away. Puzzles taken from your own games have no real rating, so they
count as ones at your level, at half weight.

On a **blunder card**, a solve after **Hint** brings the card back tomorrow and does not
count towards the three days that retire it.

## How the sparring bots work

Up to about 1750 (Chess.com) the bots use **Maia**, small neural networks trained on
millions of human games to predict what a player of a given rating actually plays. They
make the kind of mistakes people make, including natural-looking ones. Above that, and if
Maia cannot run, a bot scores every legal move with Stockfish, decides how big a mistake
this one should be, and picks the most natural-looking move of that size.

How often Maia errs was matched against analysed Chess.com blitz games of roughly 1050 to
1450. Other levels are estimates, and no bot is a guaranteed exact rating.

The bot takes time to move, like a person: quick on openings, recaptures and forced moves,
longer in busy positions, faster as its clock runs down. Your clock starts when its move
appears.

If you tend to move too fast, tick **Think first** before a game: after move 5, a move made
within 3 seconds is held until you move again (once a turn; not on recaptures, forced moves
or with under 20 seconds left). Your clock keeps running.

## Things to know

- **The AI is built in.** Stockfish and the Maia networks run on your processor. No
  account, key or graphics card is needed.
- **Ask coach is not a chatbot.** It recognises a set of question types and answers
  from your analysed data, so use the suggested questions as a guide. It cannot discuss
  things outside your games and a few chess words.
- **Nothing runs after you close the window.** New games are checked when you open the
  app, then every few hours while it stays open (change this in Settings). Analysis
  that was not finished carries on next time. Minimise the window to let it work.
- **Internet** is only needed to fetch your public games from Chess.com and Lichess.
  Fetching extra puzzles from lichess.org is optional and off by default.
- **Analysis** uses part of your processor at low priority. Pause it or change the
  depth in Settings.

## Your data

Everything is stored in `%LOCALAPPDATA%\ChessCoach` (paste that into the Explorer
address bar), including copies of the engines that the app runs from there. Back up
that folder to keep your history. Delete it to start again. Rebuilding or moving the
app does not touch it.

The app keeps a version number inside `coach.db`. When a new version needs to change how the data
is stored, or re-grades your moves, it first saves a copy in `backups\` in the data folder (the
newest three are kept, named like `coach-before-grading-3.db`). To go back, close the app and
replace `coach.db` with one of them. An older app refuses data saved by a newer one instead of
damaging it.

## If something goes wrong

- Read `coach.log` in the data folder.
- "Engine not found": set the path to a `stockfish.exe` in Settings.

## What is inside

| Part | From | Licence |
|---|---|---|
| Stockfish | [stockfishchess.org](https://stockfishchess.org) | GPL v3 |
| python-chess | [github.com/niklasf/python-chess](https://github.com/niklasf/python-chess) | GPL v3 |
| Leela Chess Zero 0.32.1 (CPU, OpenBLAS), runs Maia | [github.com/LeelaChessZero/lc0](https://github.com/LeelaChessZero/lc0) | GPL v3 (`engine\lc0\COPYING`) |
| Maia networks 1100–1900 | [github.com/CSSLab/maia-chess](https://github.com/CSSLab/maia-chess) | GPL v3 (`engine\maia\LICENSE`) |
| Puzzle pack (`data\puzzles.tsv.gz`) | [database.lichess.org](https://database.lichess.org) | CC0 |
| Opening names (`coach\opening_data.py`) | [github.com/lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) | CC0 |
| Piece sets | cburnett (recoloured), and others listed in `web\sets\CREDITS.txt` | see that file |
| chess.com's artwork: pieces (`web\sets\chesscom`), grade badges (`web\icons\grades`), sidebar icons (`web\icons\chesscom`), Hikaru picture (`web\coach`), board sounds (`web\sounds`) | chess.com | owner's private copy; do not pass this build on. Use `python build.py --friends` |

## Changing the app

The source is Python (`coach/`) and plain JavaScript (`web/`). The page calls the
Python code directly inside the app. To try a change, then rebuild the `.exe`:

```powershell
cd D:\ai\chesscoach; pip install -r requirements.txt
```

```powershell
cd D:\ai\chesscoach; python run.py
```

```powershell
cd D:\ai\chesscoach; python -m unittest discover -s tests -t . -q
```

```powershell
cd D:\ai\chesscoach; python build.py
```

`python build.py` runs the tests first and stops if one fails (`--skip-tests` skips that), and it
leaves the old `.exe` alone if the new one is missing anything. `python build.py --friends` makes
`ChessCoach-friends.exe` without chess.com's artwork and refuses to publish it if any is left in.
Close the app before rebuilding. App options: `--data <folder>`, `--profile <name>`, `--no-sync`.

Building needs `engine\stockfish.exe`, `engine\lc0\` and `engine\maia\`. They are not in the git
repository (too large). Get Stockfish's "universal" Windows build from the
[Stockfish releases](https://github.com/official-stockfish/Stockfish/releases), rename it
`stockfish.exe`, and take lc0 and the Maia networks from the links under Credits. The scripts in
`tools\` rebuild the puzzle pack and opening names from the Lichess downloads.
The repository also leaves out chess.com's artwork, so a build from a fresh clone is the friends
build (`python build.py --friends`).

### Running the tests

The Python tests are above. The interface code in `web/` has a small separate suite in `webtests/`,
run with Node's built-in test runner (no `npm install`; passes on Node 18, 20, 22 and 24):

```powershell
cd D:\ai\chesscoach; node --test webtests
```

It covers the pure parts of `charts.js`, `board.js`, `voice.js` and `ui.js`, with and without chess.com's
artwork. `python build.py` runs it after the Python tests when Node is installed, and says so when it is not.
