// Is it the PC's own sound? Made-up voices: noise whose bands rise and fall by themselves, as a voice's do. The numbers the limits were
// chosen by (recorded voices, a room, the microphone's noise) are beside other_same in server/hearthside/companion/defaults.py.
import test from "node:test";
import assert from "node:assert/strict";
import { Other } from "../src/core/other.mjs";

const R = 16000;
function rng(seed) { return () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; }; }
// syllables of 80 to 240 ms, each with its own loudness and two tones of its own
function voice(seed, s, db) {
  const r = rng(seed), out = new Float32Array(Math.floor(s * R)), g = 10 ** (db / 20) * 2;
  for (let i = 0; i < out.length;) {
    const n = Math.floor((0.08 + r() * 0.16) * R), a = r() < 0.2 ? 0 : 0.2 + r(), f1 = 200 + r() * 700, f2 = 900 + r() * 2500, m = r();
    for (let k = 0; k < n && i < out.length; k++, i++) out[i] = g * a * Math.sin(Math.PI * k / n) * (Math.sin(2 * Math.PI * f1 * k / R) + m * Math.sin(2 * Math.PI * f2 * k / R) + 0.2 * (r() - 0.5));
  }
  return out;
}
// what the microphone makes of the speakers: later, quieter, with an echo, duller, and its own noise
function heard(x, late, gain) {
  const r = rng(99), out = new Float32Array(x.length); let l = 0;
  for (let i = 0; i < x.length; i++) { const a = x[i - late] || 0, b = x[i - late - 700] || 0; l += 0.5 * (a + 0.35 * b - l); out[i] = l * gain + (r() - 0.5) * 0.002; }
  return out;
}
const mix = (a, b, at = 0) => { const o = Float32Array.from(a); for (let i = 0; i < b.length && at + i < o.length; i++) o[at + i] += b[i]; return o; };
function played(x) { const o = new Other(); for (let i = 0; i + 1600 <= x.length; i += 1600) o.push(x.subarray(i, i + 1600), i / 16); return o; }
const cut = (x, from, s) => x.slice(from * R, (from + s) * R);

test("the video heard back is alike, however late and quiet; a voice in the room is not", () => {
  const pc = voice(1, 12, -22), o = played(pc), now = 12000;
  for (const [late, gain] of [[0, 0.5], [1600, 0.1], [4000, 0.3]]) {
    const j = o.judge(cut(heard(pc, late, gain), 7, 4), 1000, now);
    assert.equal(j.sound, true); assert.ok(j.alike >= 0.8, `late ${late}: ${j.alike}`);
  }
  const alone = o.judge(voice(2, 4, -24), 1000, now);  // into headphones: only the owner is in the microphone
  assert.equal(alone.sound, true); assert.ok(alone.alike < 0.6, String(alone.alike));
  assert.ok(o.judge(mix(cut(heard(pc, 1600, 0.3), 7, 4), voice(2, 4, -26)), 1000, now).alike < 0.8);
});

test("someone speaking for two seconds in the middle of a long video is not taken for the video", () => {
  const pc = voice(3, 20, -22), mic = heard(pc, 1600, 0.3), o = played(pc);
  assert.ok(o.judge(cut(mic, 5, 14), 1000, 20000).alike >= 0.8);
  assert.ok(o.judge(mix(cut(mic, 5, 14), voice(4, 2, -22), 6 * R), 1000, 20000).alike < 0.6);
});

test("nothing is said of it when the PC is quiet, when it is too short to tell, or when the PC's sound does not come", () => {
  const pc = voice(5, 10, -22), mic = heard(pc, 800, 0.4);
  assert.deepEqual(played(new Float32Array(10 * R)).judge(cut(mic, 6, 2), 500, 10000), { sound: false, alike: null });
  assert.deepEqual(played(pc).judge(cut(mic, 7, 0.6), 2400, 10000), { sound: true, alike: null });
  assert.equal(new Other().judge(cut(mic, 6, 2), 500, 10000), null);
  assert.equal(played(pc).judge(cut(mic, 6, 2), 500, 14000), null);  // it stopped coming 4 s ago
  const o = played(pc); o.clear(); assert.equal(o.judge(cut(mic, 6, 2), 500, 10000), null);
});
