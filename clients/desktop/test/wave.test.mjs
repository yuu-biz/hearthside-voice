import test from "node:test";
import assert from "node:assert/strict";
import { height, thickness, WAITING_MAX } from "../src/core/wave.mjs";

test("the line: waiting follows the microphone, small; listening follows it fully; closed looks stay flat", () => {
  assert.equal(height("waiting", -120), 0);  // a still room
  const quiet = height("waiting", -45), voice = height("waiting", -10);
  assert.ok(quiet > 0 && quiet < voice);  // the level can be seen
  assert.equal(voice, WAITING_MAX);  // but never more than a little
  assert.ok(height("listening", -10) > WAITING_MAX);
  assert.equal(height("hearing", 0), 1);
  for (const f of ["muted", "locked", "offline", "nomic", "setup"]) assert.equal(height(f, -10), 0, f);  // the microphone is closed: nothing to show
  assert.equal(height("speaking", -10, 0, () => 1), 0.7);
  assert.ok(Math.abs(height("thinking", -120, 0)) - 0.12 < 1e-9);
});

test("the line while waiting: a voice at the desk stands out of the line by several pixels, a still room by less than one", () => {
  const room = 14;  // the line is 34 px high: 14 px from the middle to the edge, less the margin
  assert.ok(height("waiting", -30) * room >= 5, "a voice at about -30 dB (the settings' meter at half)");
  assert.ok(height("waiting", -22) * room >= 7, "the voice the owner's meter showed at 63%");
  assert.ok(height("waiting", -60) * room < 0.5, "a still room");
  assert.equal(height("busy", -30), height("waiting", -30));
  let last = -1;
  for (const db of [-80, -60, -50, -40, -30, -20, -10]) { const a = height("waiting", db); assert.ok(a >= last, `${db} dB`); last = a; }  // louder is never lower
});

test("for those who asked for less motion: straight, thicker with the voice, only where the microphone is shown", () => {
  assert.equal(thickness("waiting", -120), 1.5);
  assert.ok(thickness("waiting", -30) >= 3);
  assert.ok(thickness("listening", -30) > thickness("listening", -50));
  assert.ok(thickness("waiting", 0) <= 4.5);
  for (const f of ["muted", "locked", "offline", "nomic", "setup", "speaking", "thinking", "waking"]) assert.equal(thickness(f, -10), 1.5, f);
});
