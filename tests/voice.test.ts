import test from "node:test";
import assert from "node:assert/strict";
import { audioIssue, maxBytes, wav } from "../src/lib/voice";

const audio = wav(new Float32Array(44100).fill(0.1), 44100);
test("PCM normalization, silence, short capture and hard duration limit", () => {
  assert.equal(audio.byteLength, 32044);
  assert.equal(audioIssue(audio), undefined);
  assert.match(audioIssue(wav(new Float32Array(48000), 48000))!, /没有听清/);
  assert.match(audioIssue(wav(new Float32Array(4000), 16000))!, /太短/);
  const stereo = audio.slice(0);
  new DataView(stereo).setUint16(22, 2, true);
  assert.ok(audioIssue(stereo));
  assert.equal(wav(new Float32Array(61 * 16000), 16000).byteLength, maxBytes);
});
