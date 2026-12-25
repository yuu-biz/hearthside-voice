// The parts this PC runs itself (src/core/near.mjs): told to the server, its own ears write an utterance down and only the text goes to the
// server; a part that cannot be reached gives that utterance (and the next ones) to the server's ears.
import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { wav } from "../src/core/ears.mjs";
import { loudest, Near, pcmOf } from "../src/core/near.mjs";

const serve = async (handler) => { const s = createServer(handler); await new Promise((r) => s.listen(0, "127.0.0.1", r)); return { url: `http://127.0.0.1:${s.address().port}`, close: () => { s.closeAllConnections(); s.close(); } }; };
const body = (q) => new Promise((r) => { let b = ""; q.on("data", (c) => (b += c)); q.on("end", () => r(JSON.parse(b))); });
const tone = (secs, amp = 8000) => wav(Int16Array.from({ length: Math.round(16000 * secs) }, (_, i) => Math.round(amp * Math.sin(i / 5))));

// what the server does with it: the calls it got, in order
function fakeServer(at = { stt: "app-ears" }) {
  const calls = [];
  return {
    calls,
    declareParts: async (names) => { calls.push(["parts", names]); return { parts: names, at_client: names.length ? at : {}, ...(names.length && at.stt ? { ears: { rate: 16000, language: "ja", prompt: "ルナ", keywords: "ルナ" } } : {}) }; },
    wake: async (w, o) => { calls.push(["wake", w.length, o]); return { wake: false }; },
    listen: async (w, o) => { calls.push(["listen", w.length, o]); return { action: "send", text: "サーバーの耳" }; },
    wakeText: async (text, seconds, o) => { calls.push(["wakeText", text, seconds, o]); return { wake: true, rest: "", ending: "call" }; },
    heardText: async (text, seconds, o) => { calls.push(["heardText", text, seconds, o]); return { action: "send", text, stt_s: 0 }; },
  };
}

test("a WAV of this app: its samples, how long, how loud", () => {
  const w = tone(1.5);
  const { pcm, seconds, levelDb } = pcmOf(w);
  assert.equal(pcm.length, 1.5 * 16000 * 2);
  assert.equal(seconds, 1.5);
  assert.ok(levelDb > -16 && levelDb < -14, String(levelDb));  // a sine of 8000: RMS 5657, -15.3 dBFS
  assert.equal(loudest(new Uint8Array(3200)), -120);
  assert.throws(() => pcmOf(new Uint8Array(10)), /WAV/);
});

test("with its own ears, only the text goes to the server, with what the server said to give them", async () => {
  const got = [];
  const part = await serve(async (q, r) => {
    got.push({ path: q.url, auth: q.headers.authorization, body: await body(q) });
    r.writeHead(200, { "Content-Type": "application/json" }); r.end(JSON.stringify({ text: "ねえルナ", stt_s: 0.4 }));
  });
  const s = fakeServer(), near = new Near([{ name: "app-ears", kind: "stt", url: part.url, token: "t".repeat(20) }]);
  assert.deepEqual(await near.declare(s), { stt: "app-ears" });
  assert.equal((await near.hear(s, "wake", tone(1.2), { called: false })).wake, true);
  const j = await near.hear(s, "listen", tone(0.8), { playing: true, early: true, alike: 0.7 });
  assert.equal(j.text, "ねえルナ");
  assert.equal(typeof j.stt_s, "number");
  assert.deepEqual(s.calls.map((c) => c[0]), ["parts", "wakeText", "heardText"]);  // no audio went to the server
  assert.deepEqual(s.calls[1].slice(1), ["ねえルナ", 1.2, { called: false }]);
  assert.equal(s.calls[2][2], 0.8);
  assert.equal(s.calls[2][3].playing, true);
  assert.equal(s.calls[2][3].alike, 0.7);  // how like the PC's own sound: measured here, judged there
  assert.ok(Number.isFinite(s.calls[2][3].levelDb));
  assert.equal(got[0].path, "/v1/stt/transcribe");
  assert.equal(got[0].auth, "Bearer " + "t".repeat(20));
  assert.equal(got[0].body.prompt, "ルナ");
  assert.equal(Buffer.from(got[0].body.pcm, "base64").length, 1.2 * 16000 * 2);
  assert.equal(got[1].body.early, true);
  // peek (someone speaks over the reading, not finished): the server's quick look on its own ears, as before
  await near.hear(s, "listen", tone(0.5), { peek: true });
  assert.equal(s.calls.at(-1)[0], "listen");
  part.close();
});

test("ears that cannot be reached give the utterance to the server's ears, and the server is told", async () => {
  const s = fakeServer(), notes = [];
  const near = new Near([{ name: "app-ears", kind: "stt", url: "http://127.0.0.1:9", token: "" }], { note: (w, d) => notes.push(w) });
  await near.declare(s);
  const j = await near.hear(s, "listen", tone(1), {});
  assert.equal(j.text, "サーバーの耳");
  assert.deepEqual(s.calls.map((c) => c[0]), ["parts", "parts", "listen"]);
  assert.deepEqual(s.calls[1][1], []);  // this PC runs none now
  assert.ok(notes.includes("near-ears-down"));
  await near.hear(s, "wake", tone(1), {});
  assert.equal(s.calls.at(-1)[0], "wake");  // and from then on, until the next connect
  assert.equal(near.hearsHere(), false);
});

test("a newer utterance stops the early one at the part, as at the server's ears", async () => {
  const part = await serve(async (q, r) => { await body(q); r.writeHead(409, { "Content-Type": "application/json" }); r.end(JSON.stringify({ error: { code: "refused", message: "stt_replaced: a newer one" } })); });
  const s = fakeServer(), near = new Near([{ name: "app-ears", kind: "stt", url: part.url, token: "" }]);
  await near.declare(s);
  await assert.rejects(near.hear(s, "listen", tone(1), { early: true }), (e) => e.code === "stt_replaced" && e.status === 409);
  assert.equal(near.hearsHere(), true);  // not taken as down
  part.close();
});

test("no parts, a server that runs every role, or an older server: everything as before", async () => {
  const s = fakeServer();
  const none = new Near([]);
  assert.deepEqual(await none.declare(s), {});
  assert.equal(s.calls.length, 0);  // nothing is asked of a server when this PC runs no part
  await none.hear(s, "wake", tone(1), {});
  assert.equal(s.calls[0][0], "wake");
  const server = fakeServer({}), near = new Near([{ name: "app-ears", kind: "stt", url: "http://127.0.0.1:9", token: "" }]);
  await near.declare(server);
  assert.equal(near.hearsHere(), false);
  const old = { declareParts: async () => { throw Object.assign(new Error("not found"), { status: 404 }); } };
  assert.deepEqual(await near.declare(old), {});
});
