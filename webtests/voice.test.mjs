import test from "node:test";
import assert from "node:assert/strict";
import { loadWeb } from "./helpers.mjs";

const withArt = await loadWeb("voice.js", true);
const without = await loadWeb("voice.js", false);

test("setVoice keeps a known voice", () => {
  withArt.setVoice("hikaru");
  assert.equal(withArt.voiceNow(), "hikaru");
  withArt.setVoice("coach");
  assert.equal(withArt.voiceNow(), "coach");
});

test("setVoice turns an unknown value into coach", () => {
  for (const bad of ["nobody", "", undefined, null, 5]) {
    withArt.setVoice("hikaru");
    withArt.setVoice(bad);
    assert.equal(withArt.voiceNow(), "coach", `value ${String(bad)}`);
  }
});

test("without chess.com art hikaru is not a voice, so it becomes coach", () => {
  assert.deepEqual(without.VOICES.map(([id]) => id), ["coach"]);
  without.setVoice("hikaru");
  assert.equal(without.voiceNow(), "coach");
});
