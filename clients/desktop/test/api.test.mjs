import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { Server, events } from "../src/core/api.mjs";
import { Counts } from "../src/core/counts.mjs";
import { sleep, until } from "./fakes.mjs";

const serve = async (handler) => { const s = createServer(handler); await new Promise((r) => s.listen(0, "127.0.0.1", r)); return { url: `http://127.0.0.1:${s.address().port}`, close: () => { s.closeAllConnections(); s.close(); } }; };

test("events, cut anywhere", async () => {
  const b = new TextEncoder().encode('data: {"t":"あい"}\n\n: alive\n\ndata: {"t":2}\n\n');
  const got = [];
  for await (const e of events((async function* () { for (const x of b) yield Uint8Array.of(x); })())) got.push(e);
  assert.deepEqual(got, [{ t: "あい" }, null, { t: 2 }]);
});

test("the token goes with each call; refusals have words; a clip's address is checked", async () => {
  const s = await serve((q, r) => { r.writeHead(q.headers.authorization === "Bearer k" ? 200 : 401, { "Content-Type": "application/json" }); r.end('{"name":"ルナ"}'); });
  assert.equal((await new Server({ url: s.url + "/", token: "k" }).view()).name, "ルナ");
  for (const u of ["companion/audio/1-0.wav?v=1797340770", "companion/audio/abc.wav", "companion/desk/clips/0123456789abcdef.wav", "companion/desk/timers/b5fa5022/audio", "conversation/audio/1-0.wav?v=1797340770", "device/clips/0123456789abcdef.wav", "timers/b5fa5022/audio"]) await new Server({ url: s.url, token: "k" }).clip(u);
  await assert.rejects(new Server({ url: s.url, token: "x" }).view(), /トークンが違います/);
  for (const u of ["../admin", "companion/audio/../../x", "http://example.com/", "companion"]) await assert.rejects(new Server({ url: s.url, token: "k" }).clip(u), /おかしい/);
  await assert.rejects(new Server({ url: "http://127.0.0.1:9", token: "k" }).view(), /つながりません/);
  s.close();
});

test("the line: comes back after a cut, after silence and after a refusal (a server that has just started may refuse for a moment)", async () => {
  let n = 0;
  const s = await serve((q, r) => {
    n++;
    if (n === 4) { r.writeHead(403); r.end("{}"); return; }
    r.writeHead(200, { "Content-Type": "text/event-stream" }); r.write(`data: {"type":"state","state":"s${n}"}\n\n`);
    if (n === 1) r.end(); if (n === 2) setTimeout(() => r.destroy(), 20);  // 3: says nothing more; 5: stays
  });
  const got = [], stop = new AbortController(), waited = [];
  await new Server({ url: s.url, token: "k" }).follow((e) => { got.push(e.type === "link" ? (e.up ? "up" : e.refused ? "refused" : "down") : e.state); if (e.state === "s5") stop.abort(); }, stop.signal,
    { quiet: 80, waits: [5], refusedWait: 7, sleep: async (ms) => { waited.push(ms); await new Promise((r) => setTimeout(r, 5)); } });
  assert.deepEqual(got, ["up", "s1", "down", "up", "s2", "down", "up", "s3", "down", "refused", "up", "s5"]);
  assert.deepEqual(waited, [5, 5, 5, 7], "a refusal waits its own time (a minute by default), not none and not the short ones");
  s.close();
});

test("counts: numbers by day only", () => {
  let day = "2026-12-15";
  const c = new Counts({ "2026-12-14": { woke: 2, words: "x", wait_ms: [1, "x"] }, junk: 1 }, () => day);
  c.add("woke"); c.add("what they said"); c.waited(1234.5); c.waited(NaN);
  assert.deepEqual(JSON.parse(JSON.stringify(c)), { "2026-12-14": { woke: 2, not_called: 0, missed: 0, barge_in: 0, turn: 0, busy: 0, failed: 0, finished: 0, wait_ms: [1] }, "2026-12-15": { woke: 1, not_called: 0, missed: 0, barge_in: 0, turn: 0, busy: 0, failed: 0, finished: 0, wait_ms: [1235] } });
  assert.match(c.line(), /起きた 1.*1\.2 秒/);
});

test("choosing who to talk with is one PUT to /api/v1/character", async () => {
  const seen = [];
  const s = await serve(async (q, r) => { let b = ""; for await (const c of q) b += c; seen.push([q.method, q.url, b]); r.writeHead(200, { "Content-Type": "application/json" }); r.end('{"profile":"mio","applied":true}'); });
  assert.equal((await new Server({ url: s.url, token: "k" }).character("mio")).profile, "mio");
  assert.deepEqual(seen, [["PUT", "/api/v1/character", '{"profile":"mio"}']]);
  s.close();
});
