# Chess Coach changelog

Newest first. This file started as the overnight report of 3 December 2026 and has been renamed.

## Unreleased

- **Mistakes**: a move now counts as a Mistake from 7 points of win chance lost, not 10, so more of what Chess.com calls a mistake is caught (on 16 of its reviewed games: 125 of 144 errors instead of 114, with 26 wrong flags instead of 6). Fewer moves are called Inaccuracy. Only the label changed: the profile, reports and coach chat still pick out moves losing 10 or more points, and the Book and Miss rules still use 10. Games you already analysed are regraded on first start, without the engine; a copy of your data is kept first.
- **Game search**: `%` and `_` typed in the search box are plain text now. Before, a lone `%` matched every game.
- **Lichess limits**: after a "too many requests" answer the app waits a full minute before trying again.
- **Analysis with python-chess 2**: a fresh `pip install -r requirements.txt` now installs python-chess 2.0, which renamed
  the PGN `comment` attribute; every game then failed to analyse. Clock times are read in a way that works with both versions.
- **Game review**: a Good move or Inaccuracy that leaves your opponent one good reply now says **Tricky** on its card, as Chess.com's review does
  (Chess.com defines Tricky as "a Good move or an Inaccuracy that puts your opponent in a hard spot"; its "hard spot" test is not public, so here it means the reply has one good answer, 15 or more points better than the second best).
- **Game review**: under the graph, a line says how often you have played that opening with that colour and how those games went
- **Ask the coach**: "what is my accuracy?" now gets an answer (last 10 games against the 10 before, and over all analysed games)
- **Game review**: when a retry ends, it says what your accuracy would have been had you played the moves you found
- **Analysis speed**: with the setting on Automatic, games are analysed on half the cores (was a quarter), so a long backlog should take about half as long on an otherwise idle machine (measured 1.8 times faster with two workers instead of one on a 4-core test machine; not timed on Windows). With one worker a run repeats exactly. With several, games share the early positions they have in common, so a few moves per hundred come out a fraction of a point different from run to run, as before. The engines already run at low priority; "Games analysed at once" in Settings sets it by hand
- **Game review card**: the label table now follows Chess.com's order (Brilliant, Great, Tricky, Book, Best, Excellent, Good, Inaccuracy, Mistake, Miss, Blunder), shows every row, has a Tricky row with its own purple badge, and calls "Missed chance" **Miss**. A Tricky move is counted as Tricky and no longer also as Good or Inaccuracy, as in Chess.com's table (whose rows add up to the number of moves).
- **Charts**: a day with many games no longer prints the same date under the chart again and again
- **Accuracy**: the move curve and the way moves are combined into a game number were fitted to 309 real Chess.com games, so the percentage now sits closer to the number Chess.com shows (fitted on the earlier games and checked on the later half by date: the average gap went from 3.7 to 1.4 points and the typical gap from 7.9 to 5.9). Games you already analysed are recalculated on first start, without the engine; a copy of your data is kept first.
- **Game review**: a move marked Book is no longer followed by "a better move was available" text.
- **Analysis board**: with no engine the Best move box says "Engine unavailable" instead of spinning "Thinking…".
- **Tests**: the interface code in `web/` has its first tests (`node --test webtests`). `python build.py` runs
  them after the Python tests when Node is installed. Two Python tests no longer fail on a copy without the
  engine or chess.com's artwork.

## Version 1.1.0 (19 December)

- **Engine check**: the app now tries Stockfish before using it. If this PC cannot run it, Settings
  says so in plain words, and a second Stockfish build placed in `engine\` is used instead. (The bundled
  Stockfish is the official universal build and already adapts to older processors.)
- **Build for friends**: `python build.py --friends` makes `ChessCoach-friends.exe` without chess.com's
  artwork (pieces, badges, icons, Hikaru picture, board sounds), with drawn badges and icons and
  sounds made in the app instead. The build checks that none of it is inside.
- **Data safety**: `coach.db` has a version number. A change to how data is stored, or a re-grade of
  moves, first saves a copy in `backups\` (newest three kept). An older app refuses newer data.
- **Time per move**: bars under the move list in game review.
- **Colour-blind colours** (Settings → App): blue and orange for good and bad.
- **Profiles**: `--profile Anna` keeps a separate set of games and history for another person.
- **Build**: `python build.py` runs all tests first. The version shows in `coach.log`.
- **Start-up**: a data folder that cannot be written now shows a message instead of failing silently.
- 32 new tests (188 in all), including `reasons.py`, which had none.
- Not done: see `IMPROVEMENTS.md`.

## Review fixes (11 December)

- **Retry my mistakes** is back on the Game Review start screen, under Start Review.
- **Badge** on the board now sits in the square's top-right corner, as on chess.com; it was in
  the top-left by mistake. The "Brilliant!" bubble no longer covers it, and on the board's left
  column it goes to the right so the board edge doesn't cut it off.
- **Next** is hidden on the game's last move, where it did nothing.
- **The brilliant chime** plays only when you step forward onto the move, not when the same
  position is redrawn.
- **The ⌄ button** on the review card no longer closes "More from the coach".
- Board colours look the same but no longer go lighter when the mouse is over the square.

## Chess.com's full grade set and board colours (4 December)

- **All ten grade badges** are now chess.com's own pictures, cropped from the Game Review
  screenshots you sent. The four drawn-by-hand badges are gone.
- **Board**: a brilliant move's square turns chess.com's teal, a book move's tan, a great move's
  blue and a blunder's red, with a bigger badge on the square.
- **Brilliant sound**: a three-note chime plays when you land on a brilliant move. I could not get
  chess.com's own brilliant sound, so this one is made in the app.
- **"Brilliant!" bubble** on the board, over the square of a brilliant move.
- **Next button** under each move's coach bubble, to go straight to the following move.
- **Not done**: chess.com's Explain button, and the side-panel icon.

## Chess.com's grade badges and sidebar icons (4 December)

- **Grade badges** (Brilliant, Great, Best, Mistake, Missed chance, Blunder) are chess.com's own
  pictures, cropped from their Game Review screenshot. They show on the review card, the move list
  and the board.
- **Excellent, Good, Book and Inaccuracy** were not in that screenshot, so their badges are drawn
  to match chess.com's colours. Swap in the real ones if you find them.
- **Sidebar**: Train, Tools, Analysis board and the Level up, Puzzles and Sparring entries use chess.com's icons.
  Other entries keep the app's icons, because chess.com has no matching picture for them.

## Chess.com's Hikaru coach and Game Review card (4 December)

- **Hikaru**: the voice is now "Hikaru" with chess.com's coach picture (built into the `.exe`),
  shown in a white speech bubble like chess.com's. His lines are written for this app.
  **Pick "Hikaru" in Settings to use him.**
- **Game Review start screen** now copies chess.com's card: coach line, graph, players,
  accuracy boxes (white left), coloured counts for Brilliant, Great, Best, Mistake, Miss and
  Blunder (the arrow opens the rest), accuracy per phase, and a big green **Start Review**.
  The story, key moments and lesson are folded under "More from the coach".
  No "Game Rating" row: chess.com's number is their own estimate, which the app can't copy.

## Game Review screen, tabs, sounds and better explanations (4 December)

`ChessCoach.exe` is rebuilt with all of this. Data export/import was left out, as asked.

- **Game Review start screen**: opening a game shows the coach bubble with the story of the game,
  both players' accuracy and a table counting every grade (Brilliant … Blunder) for each side,
  then a **▶ Start review** button that walks you through the moves.
- **Tabbed side panel**: Review / Engine / Moves, like chess.com, instead of one long column.
- **Chess.com sounds**: move, capture, castle, check, promotion, game start and end, and the
  illegal-move sound. They are built into the `.exe`.
- **Coach voice in more places**: with "Hikaru style" chosen, you get short reactions when you
  solve or miss blunder cards, puzzles, Level up, drills and retries, and when you try a move
  on the analysis board. The plain coach stays quiet there. **Your saved voice is still Coach:
  pick "Hikaru style" in Settings if you want it.**
- **Clearer mistake explanations**: a move can now be blamed for not taking back a piece that
  just captured, or for missing a fork, pin, discovered attack or free material. On your games,
  the generic text on bigger mistakes went from 24% to 19% of moves.
- **Sidebar**: the « button already shrank it to icons. It now also does that by itself when the
  window is narrower than 1280 px (for example on a laptop), until you choose yourself.

## Chess.com pieces, arrows, colours and a coach voice (4 December)

`ChessCoach.exe` is rebuilt with all of this (swapped in by the build).

- **Pieces inside the app**: chess.com's Neo pieces are now built into the `.exe`, so they work on
  your laptop too. New installs start with them. **Your saved choice is still Classic: pick
  "chess.com" in Settings → App → Pieces.** The old `pieces` folder in your data folder is no
  longer used; you can delete it.
- **Page colour**: the dark theme now uses chess.com's #302e2b page, #262421 sidebar and darker
  panels.
- **Arrows**: chess.com's shape (flat shaft, wide head, knight moves bent in an L), slightly
  see-through. The engine's lines are no longer numbered; the strongest is the most solid.
  **Draw your own**: right-drag for an arrow, right-click a square to colour it (Shift green,
  Ctrl red, Alt blue); the same again removes it, a left click clears all.
- **Coach in game review**: a face and speech bubble say what each move was, with the
  explanation inside. **Settings → App → Coach voice**: "Coach" (plain) or "Hikaru style", a
  fan-made streamer voice ("Oh no no no. That's a blunder."). It is not Hikaru himself and uses
  no photo of him. Your saved voice is Coach.
- Checked: all 154 tests pass; in a TEST window on a copy of your data the pieces load from the
  app, the page is #302e2b, hand-drawn arrows and squares appear, both voices show, no page
  errors; the new `.exe` passes its own check and the build confirms the pieces are packed in.
## Chess.com-style look (4 December, later)

`ChessCoach.exe` is rebuilt with this look (swapped in by the build).

- **Colours**: a warm dark grey page and sidebar, with green for the main buttons, the selected
  page and the active numbers. The light theme uses white and off-white with the same green.
- **Shapes**: flatter buttons and cards with smaller corners. The sidebar shows the current
  page with a green edge rather than a raised box.
- **Own branding**: the name, logo and icons are still ours.
- Checked: the dark and light home and game screens in a TEST window on a copy of your data,
  no page errors; the new `.exe` run alone from an empty folder and on a copy of your data.
- Limit: I matched the look by eye and did not compare it side by side with chess.com.

## Board, badges and review tracking (4 December)

`ChessCoach.exe` is now this build, swapped in by the build (the app was not running).

- **Board**: the Green board now uses chess.com's colours: cream and green, with a yellow
  last-move highlight. New installs start on it. **Your saved board is still Slate**: pick
  **Green** in Settings → App to change it. I did not change your saved setting.
- **Grade badges**: each move gets a coloured badge on the square it landed on: !!, !, ★, ✓,
  B, ?!, ×, ?, ??. Good moves get none. Shown in game review and when you try a move yourself.
  The grade colours in lists and charts now match the badges.
- **Sound**: the move click has a sharper contact sound. I tuned it by ear and from the
  description; I did not compare it side by side with chess.com.
- **Reviewed games**: a game counts as reviewed once you have looked at all its mistakes or
  replayed them. My games has a Review column and filter. Home names the next game to review.
  A replay records "found at the first try" only when you tried at least one move.
  Existing games all start as "to review".
- **Why mistakes are mistakes**: the review explains more costly moves in concrete terms. On
  a copy of your data, costly moves with only the plain fallback ("the engine likes the
  position clearly less") are now **395 of 1,621** (24%) for losses of 10 or more, and
  **378 of 1,201** (31%) for losses of 5 to 10. Before this work it was 53% and 64%. The
  share rose from about 14% partway through because I removed weaker reasons that were
  wrong ("it gives check", a recapture described as a reason).
- Checked: 153 automated tests pass; the review screens were clicked through in a TEST window
  on a copy of your data (dark, light, narrow, no page errors); the new `.exe` was run alone
  from an empty folder and on a copy of your data.
- Limits: explanations are rules reading the board, not a language model. Some are thin, for
  example a brilliant move with only "Gives check." as its description. The board and sound
  were not compared with chess.com side by side, and nothing has been tried on another PC.
- Backup from before the board changes: `D:\ai\chesscoach_backups\2026-12-04_before-release`.

## Game review explains every move (about 14:30)

`ChessCoach.exe` is now this build (swapped in after the app was closed).

- **Every move is explained**, yours and your opponent's: what it does, the engine's verdict,
  what was better and what to expect next, with blue arrows for new threats. The same on the
  analysis board and when you try your own move. **Every move explained** lists a whole game.
- **Coach overview** opens each game: the story of it, key moments, accuracy by phase and one
  lesson.
- **Walk me through** plays the game and stops at your mistakes. **Retry my mistakes** hides
  the engine and lets you find better moves; missed ones can go to blunder cards.
- **Home** now starts with the coach overview: where you stand, your latest game and a box to
  ask the coach.
- Checked: 142 automated tests pass; 4,253 moves from 60 of your games (a copy) all got an
  explanation; the screens were clicked through in a TEST window (dark, light and narrow, no
  page errors); the new `.exe` was run alone from an empty folder.
- Limits: the explanations are rules reading the board, not a language model. Roughly 1 move
  in 12 only gets a plain line such as "advances the pawn", and a few may miss the real point.
  Not tried on another PC.
- Backup from before this: `D:\ai\chesscoach_backups\2026-12-03_before-narration`.

## A better Ask coach

Built at about 13:58; that `.exe` was also run alone from an empty folder, with no games and
on a copy of your data.

- **Understands more:** why you lose, how to stop blundering, strengths, rating, higher
  rated opponents, tilt, worst and brilliant moves, today's plan, playing Black or White,
  chess words. Small typos are read correctly.
- **Follows on:** "show more", "why?" and "how do I fix that?" refer to the last answer.
- **Positions open in the chat:** press one, find a better move on the board, and
  Stockfish judges it; or have the best move and both lines shown.
- Opens with where you stand, and answers now say what to try and where to practise it.
- Checked: 127 automated tests pass; questions tried on a copy of your data; the screen
  clicked through in a TEST window (dark, light and narrow, no page errors).
- Still not a chatbot: it recognises question types and answers from your analysed games.
- Previous version: `D:\ai\chesscoach_backups\2026-12-03_training\ChessCoach.exe`.

## New training exercises (about 12:00–13:30)

I looked at how Aimchess trains players and built the same kinds of practice into your
app, with its own names, text and look. Everything is free, offline and works on any
supported PC.

**`ChessCoach.exe` is now this build** (replaced at about 13:31, after the app was closed).
A plan you already started keeps its items; the new exercise appears from the next plan,
or press **New set**.

- **Train → Drills** has nine new exercises: Pick the safe move, Spot the slip, Board
  vision, Best move (no hints), Stop the threat, Opening fixer, Clock sense, Mate patterns
  and Blindfold mates. "Safe or blunder?" is still there.
- **Endgame essentials:** nine classic endings against Stockfish at full strength. These
  games stay out of your game list and statistics.
- **Home** now has seven skills (Defence and Endgames are new), and every tab starts with
  **Train this**.
- **Today's plan** adds a short exercise (30 minutes: every day; 15 minutes: every other
  day, taking turns with Level up) and **This week** goals.
- Checked: 118 automated tests pass; the new screens were clicked through in a TEST window
  on a copy of your data (dark, light and narrow, no page errors); the new `.exe` was run
  alone from an empty folder, with no games and on an older copy of your games.
- Fixed while checking: in Spot the slip, the punishing line looked as if it followed the
  better move.
- Limits: the exercises made from your games need analysed games first (with only two,
  three of them say "Not enough analysed games yet"). I have not measured whether any of
  this raises a rating, and it has not been tried on another PC.
- Backup: `D:\ai\chesscoach_backups\2026-12-03_training`.

## Level up: built-in AI coaching (about 11:00–11:30)

`ChessCoach.exe` is now this build (the app was not running when it was replaced). It
works offline and needs no account, key or graphics card.

- **Train → Level up** compares every costly move with how players around your rating
  (about 1375) and a step up (about 1575) handle the same position, using the neural
  networks already inside the app. On a copy of your data, last 100 games, 335 costly moves:
  **60 blind spots** (most players at your level find the better move), **40 next step**
  (1575 players find it noticeably more often), **73 common traps**, **162 tough ones**.
  32 of the 60 blind spots were played in 5 seconds or less with time to spare.
- **Practise 10 positions** from your games and your opponents' with one clearly best move.
  Misses come back, and your first tries are scored next to both levels.
- The same comparison now shows under mistakes in game review and after blunder cards,
  as a card on Home, and in **Ask coach** ("What separates me from stronger players?").
- The 15 and 30 minute plans include a few of these positions. A plan you already started
  keeps its items; they appear from the next plan (or press **New set**).
- The first comparison of your games runs by itself, about 20 seconds here.
- Checked: 98 automated tests pass; the screens were clicked through in a TEST window on a
  copy of your data (dark, light, narrow, no page errors); the new `.exe` was run alone
  from an empty folder, and nothing was left running after closing.
- Limits: the percentages are estimates from networks trained on mostly blitz games. They
  cover about 775 to 1575 on Chess.com; above that the page says so. Not tried on another PC.

## Morning follow-up (about 09:00–09:20)

`ChessCoach.exe` was replaced with this build at about 10:52, after the app was closed.

- Checked all brilliants by eye and removed two false ones: a trapped knight grabbing a
  pawn, and a rook given for the last pawn to reach bare kings. On your data: **14 to 27,
  16 of them yours** (this replaces the numbers below).
- A blunder card solved after **Hint** no longer counts towards retiring it.
- With a tactics focus, new daily plans mix your weak tactical patterns. Unfinished puzzles
  carried over from the day before still come first.
- Puzzles from your own games had a placeholder difficulty (about 900) that would have
  dragged your puzzle rating down. They now count as ones at your level, at half weight.
- New, off by default: **Think first** in Sparring holds a move made within 3 seconds.
  (40% of your blunders were played in 5 seconds or less with time to spare.)
- Small fixes: "clean" beside a brilliant in My games, "1 sparring games", clearer wording
  on the focus card, the blunder card count and the puzzle themes.
- 82 automated tests pass; the new screens were tried in a TEST window on a copy of your
  data, and the new `.exe` was run alone from an empty folder.

## Brilliants

Why sacrifices were missed: the old rule only looked at the piece that moved, demanded
practically the exact best move, and dropped anything once you were above 95% winning.

Now a move is brilliant when:

- it offers material: the piece that moved **or another one you leave to be taken**,
  including exchange sacrifices and a knight or bishop for two pawns;
- it is the engine's move, or loses less than 2 win-chance points;
- you are not worse afterwards, and the game was not already won without it;
- the piece was not already hanging after your previous move (so one sacrifice is not
  praised twice).

Checked with the real engine on famous games: Opera game 10.Nxb5, 13.Rxd7 and 16.Qb8+,
and Legal's mate 5.Nxe5 all come out brilliant (also through the finished `.exe`).
On a copy of your data, brilliants go from **14 to 29, 17 of them yours**.
Counts will still differ from Chess.com, which does not publish its exact rule.

## New in the app

- **Human-like bots (Maia).** Neural networks trained on real games, so mistakes look like
  a person's. Used up to about 1750; Stockfish takes over above that.
- **The bot takes human time to move** (your request): at least about a second, quicker in
  the opening and on recaptures, a few seconds in the middlegame, longer now and then,
  faster in time trouble. Your clock does not run while it thinks.
- **Puzzles follow your performance and weak spots** (your request). On your data: recent
  games perform at 1477, so your puzzle rating starts at 1777 (puzzle numbers run higher
  than game ratings). Sets lean to hanging pieces, winning and losing material, and
  endgames, and the rating moves with every first try. A solve after pressing **Hint** does
  not raise it. The puzzle page shows all of this. A plan already made for a day keeps its
  old puzzles; new plans use the new choice.
- **"What players around your rating play here"** on the analysis board and game review.
- **Train → Drills** (ideas from Aimchess and similar trainers): puzzle rush (3 min, 5 min,
  survival, streak), "Safe or blunder?" from your games, "Win the won game",
  "Hold the line", and opening trouble spots you can add to your cards.
- **39,047 puzzles built in**, so puzzles work offline.
- **About 3,800 named openings.**
- **Five more piece sets and board sounds** (Settings → App).

## Testing

- 76 automated tests pass.
- Clicked through every screen in an off-screen window marked TEST, on a copy of your data:
  drills, puzzles, blunder cards, sparring, PGN import and analysis, coach questions,
  light theme, small window sizes. No page errors, no broken images.
- Copied only the `.exe` to an empty folder and ran it: engines, Maia, puzzles, drills and
  analysis work; nothing was left running after closing.

## Bot strength, honestly

Compared move by move with your own opponents (about 590 positions per band; loss in
win-chance points, blunder = 20 or more):

| Opponents | Real people: loss / blunders | New bot: loss / blunders |
|---|---|---|
| 1050–1200 | 4.44 / 4.7% | 4.43 / 5.0% |
| 1250–1450 | 4.15 / 4.9% | 3.97 / 5.3% |

Whole games at 1417 (48 bot-against-bot games compared with your opponents' games):

| | Real opponents | New Maia bot | Stockfish-only bot |
|---|---|---|---|
| Typical loss per move (median game) | 4.0 | 3.9 | 2.8 |
| Blunders per 40 moves | 2.1 | 2.4 | 1.3 |
| Someone clearly winning by move 10 | 18% | 6% | 31% |

So the bot now errs about as much as your opponents, but its games are decided early less
often than theirs.

Below 1050 and above 1450 there was no data of yours to compare with, so those levels are
estimates. Maia's favourite move is the move the real person played about half the time.

## Not checked

- Not tried on another PC.
- The sounds run without errors, but nobody has listened to them.

## Downloads (in `D:\ai\chesscoach_downloads\`)

| What | From | Size | Licence |
|---|---|---|---|
| `lc0-v0.32.1-windows-cpu-openblas.zip` (SHA-256 matched) | github.com/LeelaChessZero/lc0 | 23 MB | GPL v3 |
| `maia-1100` … `maia-1900.pb.gz` | github.com/CSSLab/maia-chess | 1.2–1.3 MB each | GPL v3 |
| Opening tables `a`–`e.tsv` | github.com/lichess-org/chess-openings | 0.4 MB | CC0 |
| `lichess_db_puzzle.csv.zst` | database.lichess.org | 297 MB | CC0 |
| Piece sets Chessnut, Merida, Fantasy, RhosGFX, Papercut | github.com/lichess-org/lila | 0.2 MB | Apache 2.0, GPL, MIT, CC0, CC BY 4.0 |

The 297 MB puzzle file is only needed to rebuild the puzzle pack; delete it if you want
the space.

If you ever publish the app beyond friends, it contains GPL programs (Stockfish, lc0,
Maia, python-chess), so offer the source with it.

## Backups (`D:\ai\chesscoach_backups\`)

- `2026-12-03_before-overnight`: source, old `.exe`, engine, original pieces, your database.
- `2026-12-03_after-overnight`: the finished source and `.exe`, plus your database.
- `2026-12-03_morning`: after the morning follow-up, before Level up.
- `2026-12-03_levelup`: the current source and `.exe`, plus your database.

To go back, copy the `.exe` from the first folder. To also restore the old grades, close
the app, delete `coach.db-wal` and `coach.db-shm` in `%LOCALAPPDATA%\ChessCoach\` if
present, and copy that folder's `userdata\coach.db` there (this loses anything done in
the app since).
