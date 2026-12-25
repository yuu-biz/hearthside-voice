import { voicedMs } from "../src/core/voiced.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { desk, fakeServer, piece, player, sleep, until } from "./fakes.mjs";
import { wav } from "../src/core/ears.mjs";

const start = (o) => { const d = desk(o); d.b.event({ type: "link", up: true }); return d; };
const feed = async (d, n, db) => { for (let i = 0; i < n; i++) { d.b.ears.push(piece(db), db); await sleep(1); } };

test("waiting: a voice is asked about, quiet is not", async () => {
  const d = start();
  await feed(d, 30, -70); assert.deepEqual(d.names(), []);
  await feed(d, 8, -20); await feed(d, 12, -70);
  await until(() => d.names().length > 0);
  assert.ok(d.names().every((x) => x === "wake"));
  assert.equal(d.b.face(), "waiting");
});

test("the call, by sound alone, to the answer", async () => {
  const d = start();
  d.api.wake = async (w, o) => { d.api.did.push(["wake", o]); return { wake: true, rest: "元気？", ending: "done" }; };
  await feed(d, 10, -70); await feed(d, 8, -20); await feed(d, 8, -70);
  await until(() => d.names().includes("chat"));
  assert.equal(d.names().filter((x) => x === "wake").length, 1);  // the early text was enough
});

test("the call heard in the first part stays heard; what follows is asked about without it", async () => {
  const d = start(), asked = [];
  d.api.wake = async (w, o) => { asked.push([o.called, Math.round((w.length - 44) / 3200)]); return o.called ? { wake: true, rest: "今何時？", ending: "done" } : { wake: true, rest: "", ending: "call" }; };
  await feed(d, 10, -70); await feed(d, 8, -20); await feed(d, 4, -70);
  assert.equal(d.b.face(), "hearing");
  await feed(d, 8, -20); await feed(d, 8, -70);
  await until(() => d.names().includes("summon"));
  assert.deepEqual(d.api.did[0], ["summon", "今何時？"]);
  assert.equal(asked[0][0], false); assert.equal(asked[1][0], true); assert.ok(asked[1][1] < 18, String(asked));
});

test("a vowel is voiced; key strokes are not, nor what is left of the app's own voice", async () => {
  const x = (f) => Float32Array.from({ length: 16000 }, (_, i) => f(i / 16000, i)); let seed = 7; const noise = () => { seed = seed * 16807 % 2147483647; return seed / 1073741824 - 1; };
  const vowel = (a) => x((t) => a * [1, 2, 3, 4, 5].reduce((v, k) => v + Math.sin(2 * Math.PI * 150 * k * t) / k, 0));
  const keys = x((t, i) => 0.5 * noise() * Math.exp(-(i % 2400) / 160));
  assert.ok(voicedMs(vowel(0.2)) > 800); assert.ok(voicedMs(keys) <= 20, String(voicedMs(keys)));
  assert.equal(voicedMs(vowel(0.005), { floor_db: -36 }), 0);
});

test("a knock is not asked about", async () => {
  const d = start();
  await feed(d, 10, -70); await feed(d, 1, -10); await feed(d, 15, -70);
  assert.deepEqual(d.names(), []);
});

test("louder than the echo for barge_in_ms: the voice pauses; not for the echo itself", async () => {
  const vad = async (s) => { const loud = (i) => Math.abs(Math.max(...s.slice(i, i + 1600))) > 0.1; let a = 10; while (a > 0 && loud((a - 1) * 1600)) a--; return a < 10 ? [{ start: a / 10, end: 1 }] : []; };
  const d = start({ out: player(5000), vad });
  d.b.mode = "talk"; d.b.turn({ kind: "chat", body: { text: "x" } });
  await until(() => d.out.heard.length === 1);
  await feed(d, 15, -40); assert.equal(d.out.paused, false);
  await feed(d, 8, -15); assert.equal(d.out.paused, true);
  assert.deepEqual(d.log.counts, ["barge_in"]);
  await feed(d, 12, -75);
  await until(() => !d.out.paused);  // the server said it was nothing: it goes on
  d.out.hush();
});

test("muted in the middle: nothing is asked afterwards, the last sound is wiped", async () => {
  const d = start();
  await feed(d, 10, -70); await feed(d, 6, -20);
  d.b.mute(true);
  assert.ok(d.b.ears.ring.every((x) => x === 0));
  const n = d.api.did.length; await feed(d, 20, -70); assert.equal(d.api.did.length, n);
});

test("how alike the utterance and the PC's own sound are goes with what is asked, only in the talk, only when known, not over the reading", async () => {
  const asks = [], with_ = async (like, prepare = () => {}) => {
    const d = start({ like: (x, ago) => { asks.push([x.length, ago]); return like; } });
    d.b.mode = "talk"; prepare(d);
    await feed(d, 10, -70); await feed(d, 12, -20); await feed(d, 14, -70);
    await until(() => d.names().includes("listen"));
    return d.api.did.find((x) => x[0] === "listen")[1];
  };
  assert.equal((await with_(0.91)).alike, 0.91);
  assert.ok(asks[0][0] >= 1.2 * 16000 && asks[0][1] >= 0 && asks[0][1] < 1000, "the utterance, and how long ago it ended: " + asks[0]);
  assert.equal("alike" in (await with_(null)), false);
  const n = asks.length;
  assert.equal("alike" in (await with_(0.91, (d) => { d.out.playing = () => true; })), false);
  assert.equal(asks.length, n);
  const d = start({ like: () => { throw new Error("asked while waiting for the call"); } });
  await feed(d, 10, -70); await feed(d, 12, -20); await feed(d, 14, -70);
  await until(() => d.names().includes("wake"));
});

test("wav", () => {
  const w = wav(new Int16Array([1, -1])), v = new DataView(w.buffer);
  assert.equal(w.length, 48); assert.equal(v.getUint32(24, true), 16000); assert.equal(v.getInt16(46, true), -1);
});
