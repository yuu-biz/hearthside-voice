// The app's calls (src/core/api.mjs) against the contract (contract/hearthside-api-v1.json): each call goes to a path
// of the contract, by the method it takes, with the fields it takes and the scope the app's token has. And the app of before (0.3.11, a frozen copy
// of its api.mjs: test/frozen/) still finds every path it uses in the contract, among the ones before, which the server answers.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Server, STREAMS } from "../src/core/api.mjs";
import { NAMES, PATHS } from "../src/core/calls.mjs";
import { Server as Server0311 } from "./frozen/api-0.3.11.mjs";  // the app of before

const HERE = dirname(fileURLToPath(import.meta.url));
const SRC = join(dirname(HERE), "src");
const contract = JSON.parse(readFileSync(join(HERE, "..", "..", "..", "contract", "hearthside-api-v1.json"), "utf8"));
const BASE = "/api/v1";
const rx = (path) => new RegExp("^" + path.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{\w+\}/g, "[^/]+") + "$");
const WAV = new Uint8Array([82, 73, 70, 70]);

// what the app calls with, for each name of calls.mjs (a new name needs a line here, and so a place in the contract)
const SAMPLES = {
  view: [], wake: [WAV, { early: true, called: true }], listen: [WAV, { playing: true, early: true, peek: true, alike: 0.5 }], summon: ["こんにちは"], rest: [true],
  over: [["a"]], reacted: ["うん。", "late"], timer: ["t1", "rung"], clip: ["conversation/audio/a.wav"], times: [{ follow_seconds: 60, idle_minutes: 5, reactions: true }],
  character: ["luna"], record: [{ before: 100, limit: 5 }], clearRecord: ["luna"], kept: [], restore: ["20261220-231000", "luna"],
  answer: ["e1.ab", "a1b2c3d4", true], parts: [], useParts: [{ preset: "home" }],
};

// a fake fetch that writes down what it is asked and answers with nothing
function recorder() {
  const seen = [];
  const fetch = async (url, o) => {
    const u = new URL(url);
    let json = null;
    if (typeof o.body === "string") json = JSON.parse(o.body);
    seen.push({ method: o.method, path: u.pathname, query: [...u.searchParams.keys()], json, audio: o.body instanceof Uint8Array, type: o.headers["Content-Type"] });
    return new Response(o.method === "GET" && u.pathname.endsWith("/events") ? "" : "{}", { status: 200, headers: { "Content-Type": "application/json" } });
  };
  return { seen, fetch };
}

const BODIES = { chat: { text: "x", voice: true }, speak: { text: "x" }, tell: {} };  // what brain.mjs sends to each stream

// the calls the app of before (0.3.11) did not have yet
const SINCE = new Set(["clearRecord", "kept", "restore", "answer", "parts", "useParts"]);

async function callAll(M, samples = SAMPLES) {
  const r = recorder(), app = new M({ url: "http://server.example", token: "k", fetch: r.fetch });
  for (const name of NAMES) {
    assert.ok(Object.hasOwn(samples, name), `${name}: no sample in contract.test.mjs`);
    if (M !== Server && SINCE.has(name)) { assert.equal(app[name], undefined, `${name}: the app of before had it`); continue; }
    await app[name](...samples[name]);
  }
  for (const kind of Object.keys(STREAMS)) for await (const e of app.stream(kind, BODIES[kind])) assert.ok(e);
  const stop = new AbortController();
  await app.follow(() => stop.abort(), stop.signal, { sleep: async () => {} });  // one turn of the line
  return r.seen;
}

const find = (method, path, where) => {
  const found = [];
  for (const x of contract.routes) {
    if (where === "new" && x.method === method && rx(x.path).test(path)) found.push({ x, e: x });
    if (where === "legacy") for (const e of x.legacy) if ((e.method || x.method) === method && rx(e.path).test(path)) found.push({ x, e });
  }
  return found;
};

test("every call of the app is a path of the contract, by its method, with the fields it takes and a scope the app's token has", async () => {
  const seen = await callAll(Server);
  assert.ok(seen.length >= NAMES.length + 3);
  for (const c of seen) {
    const what = `${c.method} ${c.path}`;
    assert.ok(c.path.startsWith(BASE + "/"), what);
    const f = find(c.method, c.path, "new");
    assert.equal(f.length, 1, `${what}: not in the contract (or in it twice)`);
    const { x } = f[0];
    assert.ok(x.scopes.includes("companion"), `${what}: the app's token has the scope companion, and ${x.id} asks for ${x.scopes}`);
    assert.deepEqual(c.query.filter((q) => !(q in (x.query || {}))), [], `${what}: a query the contract does not say`);
    if (x.body === "audio") assert.ok(c.audio && /audio/.test(c.type), `${what}: takes the recording itself`);
    else if (x.body) {
      for (const k of Object.keys(c.json || {})) assert.ok(k in x.body, `${what}: the field ${k} is not in the contract`);
      for (const [k, t] of Object.entries(x.body)) if (!t.endsWith("?")) assert.ok(c.json && k in c.json, `${what}: the field ${k} is needed`);
    } else assert.ok(!c.audio && Object.keys(c.json || {}).length === 0, `${what}: takes nothing (an empty object is what the app sends where the contract says nothing)`);
  }
});

test("the app uses each job by one path, and the ones the contract names for the app are all there", async () => {
  const seen = await callAll(Server);
  const used = new Set(seen.map((c) => find(c.method, c.path, "new")[0].x.id));
  for (const id of ["device.view", "device.wake", "device.summon", "device.rest", "settings.change", "characters.choose", "memory.record", "memory.clear", "memory.kept", "memory.restore", "events.stream", "timers.end",
    "conversation.listen", "conversation.over", "conversation.reacted", "conversation.chat", "conversation.speak", "errands.tell", "conversation.audio", "errands.answer"]) {
    if (id === "conversation.audio") continue;  // the address of a clip is the one the server gave (the next test)
    assert.ok(used.has(id), `${id} is called by the app`);
  }
});

test("a clip's address: the ones of the contract and the ones before are asked for, others are not", async () => {
  const r = recorder(), app = new Server({ url: "http://server.example", token: "k", fetch: r.fetch });
  const fill = (p) => p.replace(BASE + "/", "").replace(/\{\w+\}/g, "a1b2");
  const ok = [];
  for (const x of contract.routes) {
    if (x.returns.audio) { ok.push(fill(x.path)); for (const e of x.legacy) ok.push(fill(e.path)); }
  }
  assert.ok(ok.length >= 7);
  for (const u of [...ok, ...ok.map((u) => u + "?v=1797340770")]) await app.clip(u);
  assert.equal(r.seen.length, ok.length * 2);
  for (const u of ["../admin", "conversation/audio/../../x", "http://example.com/", "conversation", "settings", "companion", "timers/a1/audio/x", "device/clips/a/b"]) await assert.rejects(app.clip(u), /おかしい/, u);
});

test("the app of before (0.3.11) finds each path it uses in the contract, among the ones before, as the contract says it uses", async () => {
  const seen = await callAll(Server0311, { ...SAMPLES, clip: ["companion/audio/a.wav"] });
  const asked = new Set();
  for (const c of seen) {
    const f = find(c.method, c.path, "legacy");
    assert.equal(f.length, 1, `${c.method} ${c.path}: the server of now must still answer it (a path before, in the contract)`);
    assert.ok(f[0].e.used_by.includes("legacy-client"), `${c.method} ${c.path}: the contract does not say the app of before uses it`);
    asked.add(`${f[0].e.method || f[0].x.method} ${f[0].e.path}`);
  }
  // the clips that the server hands over, and the timer's the app builds, are asked as they were
  const app = new Server0311({ url: "http://server.example", token: "k", fetch: recorder().fetch });
  for (const u of ["companion/audio/a.wav", "companion/desk/clips/a.wav", "companion/desk/timers/a1/audio"]) await app.clip(u);
  for (const x of contract.routes) {
    for (const e of x.legacy) {
      if (!e.used_by.includes("legacy-client")) continue;
      const key = `${e.method || x.method} ${e.path}`;
      assert.ok(asked.has(key) || e.via === "url", `${key}: the contract says the app of before uses it, and it does not`);
    }
  }
});

test("the kinds of events the app handles are the contract's, and it handles each kind the device's stream sends", () => {
  const brain = readFileSync(join(SRC, "core", "brain.mjs"), "utf8");
  const handled = new Set([...brain.matchAll(/\be\.type === "(\w+)"/g)].map((m) => m[1]));
  const all = new Set(Object.values(contract.streams).flatMap((s) => Object.keys(s.events)));
  for (const t of handled) assert.ok(t === "link" || all.has(t), `${t}: handled, and not in the contract`);  // link: made by the app itself (api.mjs follow)
  for (const t of Object.keys(contract.streams.device.events)) assert.ok(handled.has(t), `${t}: the device's stream sends it, and the app does not handle it`);
  for (const t of ["sentence", "audio", "done", "tts_error", "error"]) assert.ok(handled.has(t), t);
});

test("a file of an errand's result: the address the record gives (the contract's, and the one before) is asked for, others are not", async () => {
  const r = recorder(), app = new Server({ url: "http://server.example", token: "k", fetch: r.fetch });
  const fill = (p) => p.replace(BASE + "/", "").replace("{tid}", "e1.ab").replace("{n}", "3");
  const x = contract.routes.find((y) => y.returns.file);
  assert.ok(x && x.scopes.includes("companion"), "the app's token may read it");
  const ok = [fill(x.path), ...x.legacy.map((e) => fill(e.path))];
  for (const u of ok) assert.deepEqual(Object.keys(await app.file(u)), ["type", "bytes"]);
  assert.deepEqual(r.seen.map((c) => `${c.method} ${c.path}`), ok.map((u) => `GET ${BASE}/${u}`));
  for (const c of r.seen) assert.equal(find(c.method, c.path, c.path.includes("/companion/") ? "legacy" : "new").length, 1, c.path);
  for (const u of ["../admin", "errands/e1/files/../../x", "errands/e1/files", "errands/e1/files/1?x", "http://example.com/", "errands/e1/files/a", "settings"]) await assert.rejects(app.file(u), /おかしい/, u);
});

test("the table of paths (calls.mjs PATHS, what the Tauri version lets the window ask for) is what the app asks for, and nothing more", async () => {
  const r = recorder(), app = new Server({ url: "http://server.example", token: "k", fetch: r.fetch });
  const clips = ["conversation/audio/a.wav", "device/clips/a", "timers/t1/audio", "companion/audio/a.wav", "companion/desk/clips/a", "companion/desk/timers/t1/audio", "companion/timers/t1/audio"];
  for (const u of clips) await app.clip(u);
  for (const u of ["errands/e1.ab/files/1", "companion/errands/e1.ab/files/1"]) await app.file(u);
  await app.declareParts(["ears"]); await app.wakeText("x", 1); await app.heardText("x", 1);
  const seen = [...await callAll(Server), ...r.seen], used = new Set();
  const match = (p) => new RegExp("^" + BASE + "/" + p.replaceAll("*", "[\\w.-]+") + "$");
  for (const c of seen) {
    const found = PATHS.filter(([m, p, kind]) => m === c.method && match(p).test(c.path) && (kind === "sound") === c.audio);
    assert.ok(found.length >= 1, `${c.method} ${c.path}: not in PATHS`);
    found.forEach((x) => used.add(x));
  }
  assert.deepEqual(PATHS.filter((x) => !used.has(x)), [], "in PATHS, and never asked for");
});
