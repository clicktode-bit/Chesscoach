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

const charts = await loadWeb("charts.js", true);
const svgOf = (el) => findAll(el, "svg")[0];

test("lineChart says so when there is no data, and skips a missing value", () => {
  const none = charts.lineChart({ labels: ["a", "b"], series: [{ name: "x", color: "#111", values: [null, null] }] });
  assert.equal(none.tag, "p");
  const chart = charts.lineChart({ labels: ["a", "b", "c"], series: [{ name: "x", color: "#111", values: [1, null, 3] }] });
  assert.equal(findAll(chart, "circle").length, 2); // no dot for the gap
});

test("lineChart prints a repeated axis label once", () => {
  const labels = ["17 Dec", "17 Dec", "17 Dec", "17 Dec", "18 Dec", "18 Dec"];
  const chart = charts.lineChart({ labels, series: [{ name: "x", color: "#111", values: [1, 2, 3, 4, 5, 6] }] });
  const axis = findAll(chart, "text").map((t) => t.textContent).filter((t) => /Dec/.test(t));
  assert.deepEqual(axis, ["17 Dec", "18 Dec"]);
});

test("lineChart tooltip and click use the nearest label", () => {
  const picks = [];
  const chart = charts.lineChart({ labels: ["a", "b", "c"], suffix: "%", onPick: (i) => picks.push(i),
    series: [{ name: "x", color: "#111", values: [10, 20, 30] }] });
  const svg = svgOf(chart);
  svg.listeners.pointermove[0]({ clientX: 600 });
  const tip = findAll(chart, "div").find((d) => d.className.includes("tooltip"));
  assert.equal(tip.textContent, "c: 30%");
  svg.listeners.click[0]({ clientX: 0 });
  svg.listeners.click[0]({ clientX: 600 });
  assert.deepEqual(picks, [0, 2]);
});

test("trendChart keeps one point per day, the last one", () => {
  const t = 1700050033; // not near midnight in any time zone
  const chart = charts.trendChart([[t, 1500], [t + 100, 1510], [t + 86400 * 2, 1530]], {});
  assert.equal(findAll(chart, "circle").length, 2 + 1); // two end dots and the hidden hover dot
  const svg = svgOf(chart);
  svg.listeners.pointermove[0]({ clientX: 0 });
  const tip = findAll(chart, "div").find((d) => d.className.includes("tooltip"));
  assert.match(tip.textContent, /: 1510$/); // not 1500: the later game of that day wins
});

test("gauge shows no needle without an estimate, and clamps the arc to the scale", () => {
  const empty = charts.gauge(null);
  assert.equal(empty.attrs["aria-label"], "No estimate yet");
  assert.equal(findAll(empty, "path").length, 1);
  const set = charts.gauge(1500);
  assert.equal(set.attrs["aria-label"], "Estimated rating 1500 on a scale to 3000");
  assert.equal(findAll(set, "path").length, 2);
  assert.equal(findAll(set, "line").length, 7 + 1); // seven ticks and the needle
  assert.doesNotThrow(() => charts.gauge(5000));
});
