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
