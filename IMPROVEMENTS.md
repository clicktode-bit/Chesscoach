# Chess Coach: improvements, and what became of each

First written 19 December 2026 from a read of the code. Updated the same day after the work.
Backups from before the work: `D:\ai\chesscoach_backups\2026-12-19_before-improvements` (source, old
exe, a copy of `coach.db`) and `2026-12-19_stage1-engine-db-friends` (source after the first stage).

Marks: **DONE** (built and tested), **SKIPPED** (looked at, nothing to change), **DEFERRED** (not done, with
the reason and what it needs from you).

188 tests pass (156 before). The friends and own editions of the web page were each clicked through in
the browser pane on a copy of your data: no console errors, no broken images.

## A. Bugs and risks

- **A1. An engine that cannot start gave an unreadable error. DONE** (message and fallback logic).
  [engine.py](coach/engine.py) now starts every Stockfish once to see that it answers, remembers the result,
  and uses the first one that works: your own, then `stockfish.exe`, then any `engine\stockfish-*.exe`.
  If none runs, Settings shows a plain sentence. Tested with stand-in programs that exit at once.
  **Correction:** I first wrote that the bundled Stockfish needs BMI2 and AVX2 and would not run on older
  PCs. That was wrong. On 19 December I downloaded the official Stockfish 19 "universal" build from
  github.com/official-stockfish/Stockfish (release sf_19, 77.7 MB) and its SHA-256 is identical to
  `engine\stockfish.exe`: the bundled file already is that build. It carries baseline, SSE4.1, AVX2, BMI2 and
  AVX-512 variants and picks one at start-up ("x86-64-bmi2" is only what it chose on this PC). So no second build
  is needed, and the downloaded copy was discarded. Still not tested on a real old PC, and not checked: whether
  `lc0.exe` (the human-like bots) has its own processor minimum. If it fails, the bots fall back to Stockfish.
- **A2. No schema version for `coach.db`. DONE.** [db.py](coach/db.py) now stores a version (1 = today's layout),
  runs numbered additive steps for older data, copies the database first and refuses newer data with a message.
  Tested, and the real database (a copy) opens unchanged.
- **A3. No safety copy before a re-grade. DONE.** The copy uses SQLite's own backup (safe with the write-ahead
  log) and goes to `backups\` in the data folder, newest three kept.
- **A4. A data folder that could not be created crashed silently. DONE.**
- **A5. Seven blocks swallow errors. SKIPPED.** All seven are parse fallbacks (a bad time control, a missing
  rating, a missing sibling settings file) where the value is replaced on purpose; none hides a real failure.
- **A6. Little is tested. PARTLY DONE.** `reasons.py` now has 14 tests (material, pawn structure, open files,
  missed chances, castling). The 5,000 lines of `web/` still have no automated tests (Node is not installed
  here); I checked the pages by hand in the browser pane instead. `opening_data.py` is generated data.
- **A7. The build did not run the tests. DONE.** `python build.py` runs them and stops on a failure.
- **A8. A Lichess download interrupted part-way can lose up to 9 games. SKIPPED.** They are fetched again at the
  next sync.
- **A9. Leftover developer path in `engine.py`. DONE** (removed).
- **A10. `build\` is 243 MB and there are 12 backup folders. DEFERRED.** I did not delete any of your backups.
  Tell me which to remove, or when to keep only the newest few.

## B. Sharing it

- **B1. The `.exe` for friends contained chess.com's artwork. DONE.** `python build.py --friends` makes
  `ChessCoach-friends.exe` without chess.com's pieces, badges, sidebar icons, Hikaru picture and board sounds, and
  refuses to publish if any of it is inside. In that build the app uses the Lichess piece sets, drawn round
  badges, its own sidebar icons, only the plain coach voice and sounds made inside the app. Your own
  `ChessCoach.exe` is unchanged in look. The drawn badges and the synthesized sounds are plain; judge them by eye
  and ear.
- **B2. Are the sounds chess.com's? OPEN.** The page's own comment says they are chess.com's recordings, so
  the friends build leaves them out. `CREDITS.txt` did not list them; the friends build's credits drop every
  chess.com line anyway.
- **B3. Signing the `.exe`. DEFERRED.** It needs a paid certificate. Friends see "Windows protected your PC" and
  must choose More info, then Run anyway.

## C. Documentation

- **C1. README out of date. DONE** (badges, voice, time bars, friends build, old processors, profiles, data safety,
  colour-blind option, build options, chess.com row).
- **C2. Version number. DONE (smaller than I said).** Settings already showed it; I wrongly wrote that it did not.
  What was missing: it was still 1.0.0 after weeks of changes, and `coach.log` did not state it. It is 1.1.0
  and is written to the log at every start, and the build prints it.
- **C3. The report was hard to follow. DONE.** Renamed to `CHANGELOG.md`, with an entry for 19 December.

## D. Coaching quality

- **D1. 19% of costly moves get a generic reason. MEASURED, NOT CHANGED.** On a copy of your data: 293 of 1,588
  moves losing 10 or more (18.5%) and 345 of 1,115 losing 5 to 10 (31%), the same as the report. I read 14 of
  them. Most are quiet positional slips where nothing on the board explains the loss. Writing rules for those
  would mean inventing reasons, which the 4 December report says was removed once because it was wrong. A real
  gain needs the engine's help, for example comparing the pawn structure and piece activity in the two lines,
  and tests per rule.
  Side finding: a move graded **Book** can still be a 0.7-point loss with "d4 is stronger" next to it (game 238, 4. b4).
  The grade comes from the opening table, so the explanation and the grade disagree; worth a look.
- **D2. Chess.com's Explain button and the side-panel icon. DEFERRED.** I do not know what you want it to show.
  A screenshot of chess.com's button and what it opens would settle it.
- **D3. The bots are decided too rarely early. DEFERRED.** It needs hours of bot-against-bot games compared with
  your opponents', and tuning without that would be guessing.
- **D4. Nobody has listened to the sounds. DEFERRED.** It needs your ears.
- **D5. Level up reaches only about 775-1575 on Chess.com.** No change planned.
- **D6. More endgames. DEFERRED.** I checked about two dozen candidate positions with Stockfish (depth 36-40). The ones I could
  verify as decisive need the side that is *not* to move to be the one that wins (for example king and pawn
  against king, where the defender moves first and the attacker wins by taking the opposition). The exercise
  screen and its test assume you move first. Adding them means changing both.

## E. New features

- **E1. Opening repertoire. DEFERRED.** Too large to finish and check alongside the rest.
- **E2. Windows notifications. DEFERRED.** The page runs in a window I cannot drive from here, and a reliable
  toast needs either a new library or a test on a real window.
- **E3. Keep analysing after the window closes. DEFERRED, by design.** It reverses "nothing runs after you close
  the window".
- **E4. Several profiles on one PC. PARTLY DONE.** `ChessCoach.exe --profile Anna` works (tested). There is no
  switcher inside the app; each person gets a shortcut.
- **E5. Faster start. DEFERRED.** A folder build would break "send one file". Measure the real start time first.
- **E6. Clock use per game. DONE.** Bars for seconds per move under the move list; yours, costly moves and your
  opponent's are told apart. Checked with real games in the browser pane.
- **E7. Colour-blind colours. PARTLY DONE.** Settings → App has an option that changes the page's good/bad
  colours (win and loss pills, the time bars, the best-move label, blunder dots) to blue, orange and purple. The ten grade
  badges stay as they are: in your own build they are chess.com's pictures, and they differ by symbol and shape.

## Needs you

1. Both exes are built (`ChessCoach.exe`, `ChessCoach-friends.exe`, version 1.1.0). Your own was replaced; the
   old one is in `2026-12-19_before-improvements`. Send the friends one to someone with an older PC if you can.
2. Decide on D2 (a screenshot) and which old backups to delete (A10).
