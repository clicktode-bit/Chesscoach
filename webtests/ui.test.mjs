import test from "node:test";
import assert from "node:assert/strict";
import { loadWeb } from "./helpers.mjs";

const withArt = await loadWeb("ui.js", true);
const without = await loadWeb("ui.js", false);
const PREFIX = "data:image/svg+xml;utf8,";
const NAMES = Object.keys(withArt.GRADES);

// drawnBadge is private to ui.js; gradeArt returns it when CHESSCOM_ART is false.
test("the drawn badge is an SVG data URI for every grade", () => {
  assert.equal(NAMES.length, 10);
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
