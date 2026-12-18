import test from "node:test";
import assert from "node:assert/strict";
import { loadWeb, findAll } from "./helpers.mjs";

const { clockBars } = await loadWeb("charts.js", true);

// Move i is white on even i, black on odd; `loss`/`best` only matter for "mine".
const move = (i, over = {}) => ({ number: Math.floor(i / 2) + 1, color: i % 2 ? "black" : "white", san: "e4", uci: "e2e4", best_uci: "e2e4", loss: 0, time_spent: 3, ...over });
const rects = (chart) => findAll(chart.el, "rect");
const marker = (chart) => findAll(chart.el, "line").at(-1);

test("clockBars is null below 4 timed moves, even with many moves", () => {
  const untimed = (i) => move(i, { time_spent: null });
  assert.equal(clockBars([0, 1, 2].map((i) => move(i)), "white", () => {}), null);
  assert.equal(clockBars([0, 1, 2, 3, 4, 5].map((i) => (i < 3 ? move(i) : untimed(i))), "white", () => {}), null);
  assert.notEqual(clockBars([0, 1, 2, 3].map((i) => move(i)), "white", () => {}), null);
});

test("clockBars draws one bar per timed move", () => {
  const moves = [0, 1, 2, 3, 4].map((i) => move(i, i === 2 ? { time_spent: null } : {}));
  assert.equal(rects(clockBars(moves, "white", () => {})).length, 4);
});

test("clockBars fill: mine, mine and costly, opponent's", () => {
  const moves = [
    move(0),                                          // mine, fine
    move(1, { loss: 50, uci: "a7a6", best_uci: "h7h6" }), // opponent's, never costly
    move(2, { loss: 10, uci: "d2d4", best_uci: "e2e4" }), // mine, costly (boundary)
    move(3),                                          // opponent's
    move(4, { loss: 9, uci: "d2d4", best_uci: "e2e4" }),  // mine, just under the boundary
    move(5),
    move(6, { loss: 40 }),                            // mine, big loss but it was the best move
  ];
  const fills = rects(clockBars(moves, "white", () => {})).map((r) => r.attrs.fill);
  assert.deepEqual(fills, [
    "var(--accent)", "var(--ink-3)", "var(--critical)", "var(--ink-3)", "var(--accent)", "var(--ink-3)", "var(--accent)",
  ]);
});

test("clockBars marker follows set()", () => {
  const chart = clockBars([0, 1, 2, 3].map((i) => move(i)), "white", () => {});
  assert.equal(marker(chart).attrs.visibility, "hidden");
  const slot = 600 / 4;
  chart.set(2); // after two plies: marker sits at the centre of the second move's slot
  assert.equal(marker(chart).attrs.visibility, "visible");
  assert.equal(marker(chart).attrs.x1, String(1.5 * slot));
  chart.set(3);
  assert.equal(marker(chart).attrs.x1, String(2.5 * slot));
  chart.set(0);
  assert.equal(marker(chart).attrs.visibility, "hidden");
});

test("clockBars click picks the ply after the move", () => {
  const picks = [];
  const chart = clockBars([0, 1, 2, 3].map((i) => move(i)), "white", (n) => picks.push(n));
  findAll(chart.el, "svg")[0].listeners.click[0]({ clientX: 160 }); // second slot (150..300)
  assert.deepEqual(picks, [2]);
});
