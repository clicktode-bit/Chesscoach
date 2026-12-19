import test from "node:test";
import assert from "node:assert/strict";
import { loadWeb } from "./helpers.mjs";

const withArt = await loadWeb("ui.js", true);
const without = await loadWeb("ui.js", false);
const PREFIX = "data:image/svg+xml;utf8,";
const NAMES = Object.keys(withArt.GRADES);

// drawnBadge is private to ui.js; gradeArt returns it when CHESSCOM_ART is false.
test("the drawn badge is an SVG data URI for every grade", () => {
  assert.equal(NAMES.length, 11); // Chess.com's ten and Tricky
  for (const name of NAMES) {
    const uri = without.gradeArt(name);
    assert.ok(uri.startsWith(PREFIX), name);
    const svg = decodeURIComponent(uri.slice(PREFIX.length));
    assert.match(svg, /^<svg [^>]*xmlns="http:\/\/www\.w3\.org\/2000\/svg"/, name);
    assert.ok(svg.endsWith("</svg>"), name);
  }
});

test("each grade has its own badge, and an unknown name gets a grey one", () => {
  const uris = NAMES.map((n) => without.gradeArt(n));
  assert.equal(new Set(uris).size, uris.length);
  assert.ok(decodeURIComponent(without.gradeArt("nope")).includes('fill="#777"'));
});

test("with chess.com art gradeArt is the png path, without it a data URI", () => {
  assert.equal(withArt.gradeArt("best"), "icons/grades/best.png");
  assert.ok(without.gradeArt("best").startsWith(PREFIX));
});

test("Tricky has no artwork file, so it is drawn even with chess.com art", () => {
  assert.ok(withArt.gradeArt("tricky").startsWith(PREFIX));
  assert.equal(withArt.GRADES.miss[1], "Miss"); // chess.com's name for it
});

test("clockText: tenths under 20 seconds, minutes and seconds after", () => {
  const { clockText } = withArt;
  assert.equal(clockText(5000), "5.0");
  assert.equal(clockText(0), "0.0");
  assert.equal(clockText(-300), "0.0"); // a clock below zero shows zero
  assert.equal(clockText(20000), "0:20");
  assert.equal(clockText(65000), "1:05");
  assert.equal(clockText(600000), "10:00");
});

test("rich makes bold text only, one paragraph per non-empty line", async () => {
  const { findAll } = await import("./helpers.mjs");
  const paragraphs = withArt.rich("a **b** c\n\n<i>d</i>");
  assert.equal(paragraphs.length, 2);
  const bold = findAll(paragraphs[0], "strong");
  assert.equal(bold.length, 1);
  assert.equal(bold[0].children[0].text, "b");
  assert.equal(findAll(paragraphs[1], "i").length, 0); // markup stays plain text
  assert.equal(paragraphs[1].children[0].text, "<i>d</i>");
});

test("h puts classes on the tag, text in as text and skips empty children", () => {
  const el = withArt.h("div.card.stack", { title: "t" }, "x", null, false, [1, 2]);
  assert.equal(el.className, "card stack");
  assert.equal(el.attrs.title, "t");
  assert.deepEqual(el.children.map((c) => c.text), ["x", "1", "2"]);
});

test("resultPill labels win, loss, draw and anything else", () => {
  const label = (r) => withArt.resultPill(r).children.at(-1).text;
  assert.deepEqual(["win", "loss", "draw", "x"].map(label), ["Won", "Lost", "Draw", "—"]);
});

test("date: empty for no time, no year for this year, the year for another", () => {
  assert.equal(withArt.date(0), "");
  assert.doesNotMatch(withArt.date(Math.floor(Date.now() / 1000)), /\d{4}/);
  assert.match(withArt.date(1000000000), /2001$/);
});

test("dayLabel names the weekday", () => {
  assert.match(withArt.dayLabel("2026-12-19"), /^Saturday,? 19 December$/);
});
