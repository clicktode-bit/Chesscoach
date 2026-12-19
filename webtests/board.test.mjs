import test from "node:test";
import assert from "node:assert/strict";
import { loadWeb } from "./helpers.mjs";

const withArt = await loadWeb("board.js", true);
const without = await loadWeb("board.js", false);

test("with chess.com art the saved chesscom set is kept", () => {
  assert.equal(withArt.PIECE_SETS[0][0], "chesscom");
  assert.equal(withArt.activePieces("chesscom"), "chesscom");
  assert.equal(withArt.activePieces("merida"), "merida");
});

test("without chess.com art the chesscom set is filtered out", () => {
  assert.equal(without.PIECE_SETS.length, withArt.PIECE_SETS.length - 1);
  assert.ok(!without.PIECE_SETS.some(([id]) => id === "chesscom"));
});

test("without chess.com art a saved chesscom choice falls back to the first set", () => {
  const first = without.PIECE_SETS[0][0];
  assert.equal(first, "classic");
  assert.equal(without.activePieces("chesscom"), first);
  assert.equal(without.activePieces("no-such-set"), first);
  assert.equal(without.activePieces(undefined), first);
  assert.equal(without.activePieces("merida"), "merida"); // a real set is untouched
});

test("parseFen reads the pieces of the start position", () => {
  const squares = withArt.parseFen(withArt.START_FEN);
  assert.equal(Object.keys(squares).length, 32);
  assert.equal(squares.e1, "wK");
  assert.equal(squares.d8, "bQ");
  assert.equal(squares.a2, "wP");
  assert.equal(squares.e4, undefined);
  assert.equal(withArt.parseFen("8/8/8/8/8/8/8/R3K3 w - - 0 1").h1, undefined); // digits skip files
  assert.equal(withArt.parseFen("8/8/8/8/8/8/8/R3K3 w - - 0 1").e1, "wK");
});

test("winPercent is 50 at zero, rises with the score and is capped at mate", () => {
  assert.equal(withArt.winPercent(0), 50);
  assert.ok(withArt.winPercent(100) > 50 && withArt.winPercent(300) > withArt.winPercent(100));
  assert.ok(Math.abs(withArt.winPercent(200) + withArt.winPercent(-200) - 100) < 1e-9); // symmetric
  assert.equal(withArt.winPercent(9400), 100);
  assert.equal(withArt.winPercent(-9400), 0);
});

test("evalText and evalShort show pawns, mates and results", () => {
  const { evalText, evalShort } = withArt;
  assert.equal(evalText(34), "+0.34");
  assert.equal(evalText(-150), "-1.50");
  assert.equal(evalText(9990), "+M10");
  assert.equal(evalText(-9997), "-M3");
  assert.equal(evalText(10000), "1-0");
  assert.equal(evalText(-10000), "0-1");
  assert.equal(evalShort(34), "+0.3");
  assert.equal(evalShort(-150), "-1.5");
  assert.equal(evalShort(-4), "0.0"); // rounds to zero: no sign, and no "-0.0"
  assert.equal(evalShort(9990), "+M10");
});

test("arrowShape draws a straight arrow and a bent knight arrow", () => {
  const straight = withArt.arrowShape([4, 6], [4, 4]); // e2 to e4
  assert.equal(straight.length, 7);
  assert.deepEqual(straight[3], [4.5, 4.5]); // the tip sits in the middle of the target square
  const knight = withArt.arrowShape([6, 7], [5, 5]); // g1 to f3
  assert.equal(knight.length, 9);
  assert.deepEqual(knight[4], [5.5, 5.5]); // the tip follows 3 left points and the head's corner
});
