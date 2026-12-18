import test from "node:test";
import assert from "node:assert/strict";
import { loadWeb } from "./helpers.mjs";

const withArt = await loadWeb("ui.js", true);
const without = await loadWeb("ui.js", false);
const PREFIX = "data:image/svg+xml;utf8,";

test("drawnBadge returns an SVG data URI for every grade", () => {
  const names = Object.keys(withArt.GRADES);
  assert.equal(names.length, 10);
  for (const name of names) {
    const uri = without.drawnBadge(name);
    assert.ok(uri.startsWith(PREFIX), name);
    const svg = decodeURIComponent(uri.slice(PREFIX.length));
    assert.match(svg, /^<svg [^>]*xmlns="http:\/\/www\.w3\.org\/2000\/svg"/, name);
    assert.ok(svg.endsWith("</svg>"), name);
  }
});

test("drawnBadge gives each grade its own look, and unknown names a grey one", () => {
  const uris = Object.keys(withArt.GRADES).map((n) => without.drawnBadge(n));
  assert.equal(new Set(uris).size, uris.length);
  assert.ok(decodeURIComponent(without.drawnBadge("nope")).includes('fill="#777"'));
});

test("gradeArt uses the png with chess.com art and the drawn badge without", () => {
  assert.equal(withArt.gradeArt("best"), "icons/grades/best.png");
  assert.equal(without.gradeArt("best"), without.drawnBadge("best"));
});
