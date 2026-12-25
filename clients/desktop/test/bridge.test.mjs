import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createServer } from "node:http";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { Server } from "../src/core/api.mjs";
import { NAMES, remote } from "../src/core/remote.mjs";
import { choice } from "../src/core/devices.mjs";
import { words as finishWords } from "../src/core/finish.mjs";
import { TELLS } from "../src/core/calls.mjs";
import { CALLS, callOk, keepTell } from "../src/main/rules.mjs";

const SRC = join(dirname(dirname(fileURLToPath(import.meta.url))), "src");
const read = (p) => readFileSync(join(SRC, p), "utf8");

function preloadKeys() {
  const src = read("main/preload.cjs");
  const m = src.match(/exposeInMainWorld\(\s*"hearthside"\s*,\s*\{([\s\S]*?)\}\s*\)/);
  assert.ok(m, "preload.cjs must expose window.hearthside");
  return new Set([...m[1].matchAll(/^\s*(\w+)\s*:/gm)].map((x) => x[1]));
}

test("preload exposes every bridge call used by panel.mjs and remote.mjs", () => {
  const exposed = preloadKeys();
  for (const file of ["ui/panel.mjs", "core/remote.mjs"]) {
    const src = read(file);
    const used = new Set([...src.matchAll(/\bbridge\.(\w+)\s*\(/g)].map((x) => x[1]));
    for (const name of used) assert.ok(exposed.has(name), `${file} calls bridge.${name}(), which is missing from preload.cjs`);
  }
});

test("remote.mjs, rules.mjs CALLS, and api.mjs Server stay in sync with every api call in the window", () => {
  const api = remote({ onStream: () => {}, call: async () => ({ value: null }), stream: () => {}, cancel: () => {} });
  const remoteNames = Object.keys(api).filter((k) => k !== "stream").sort();
  const ruleNames = Object.keys(CALLS).sort();
  assert.deepEqual(remoteNames, [...NAMES].sort());
  assert.deepEqual(remoteNames, ruleNames, "remote.mjs NAMES and rules.mjs CALLS must match");
  for (const name of remoteNames) assert.equal(typeof Server.prototype[name], "function", `Server.prototype.${name} must be a function`);
  for (const file of ["core/brain.mjs", "ui/panel.mjs", "ui/full.mjs"]) {
    const src = read(file);
    const used = new Set([...src.matchAll(/\b(?:this\.)?api\.(\w+)\s*\(/g)].map((x) => x[1]));
    for (const name of used) {
      assert.equal(typeof api[name], "function", `${file} calls api.${name}(), which remote(bridge) does not provide`);
      if (name !== "stream") assert.ok(Object.hasOwn(CALLS, name), `${file} calls api.${name}(), which rules.mjs CALLS refuses`);
    }
  }
});

test("character change goes from remote(bridge) through callOk to Server PUT /character", async () => {
  const seen = [];
  const server = createServer(async (q, r) => {
    let body = "";
    for await (const c of q) body += c;
    seen.push([q.method, q.url, body]);
    r.writeHead(200, { "Content-Type": "application/json" });
    r.end('{"profile":"mio","applied":true}');
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  try {
    const app = new Server({ url: `http://127.0.0.1:${server.address().port}`, token: "k" });
    const bridge = {
      onStream: () => {},
      cancel: () => {},
      call: async (_id, name, args) => {
        if (!callOk(name, args)) return { error: { message: "できない頼みです", code: "refused" } };
        return { value: await app[name](...args) };
      },
    };
    const api = remote(bridge);
    assert.equal(callOk("character", ["mio"]), true);
    assert.equal(callOk("character", ["mio", "extra"]), false);
    const res = await api.character("mio");
    assert.deepEqual(res, { profile: "mio", applied: true });
    assert.deepEqual(seen, [["PUT", "/api/v1/character", '{"profile":"mio"}']]);
  } finally {
    server.closeAllConnections();
    server.close();
  }
});

test("one table: remote's names and rules' CALLS are made from core/calls.mjs", async () => {
  const table = await import("../src/core/calls.mjs");
  assert.equal(CALLS, table.CALLS);
  assert.deepEqual([...NAMES], Object.keys(table.CALLS));
  for (const f of ["core/remote.mjs", "main/rules.mjs"]) assert.doesNotMatch(read(f), /\bview\s*:\s*0|"view",\s*"wake"/, `${f} must not carry its own list`);
});

test("every bridge.tell kind the window uses is in TELLS and has a receiver in main.mjs", async () => {
  const { TELLS } = await import("../src/core/calls.mjs");
  const main = read("main/main.mjs"), rules = read("main/rules.mjs");
  const used = new Set();
  for (const f of ["ui/panel.mjs", "ui/full.mjs"]) for (const m of read(f).matchAll(/\bbridge\.tell\(\s*"(\w+)"/g)) used.add(m[1]);
  used.add("mic").add("speaker");  // told by id in panel.mjs: bridge.tell(id, c)
  for (const k of used) assert.ok(TELLS.includes(k), `bridge.tell("${k}") is not in TELLS`);
  for (const k of TELLS) assert.ok(new RegExp(`kind === "${k}"`).test(main + rules), `tell "${k}" has no receiver in main.mjs / rules.mjs`);
});

// the settings screen, one operation at a time, through a fake bridge that answers like main.mjs does
function fakeMain() {
  const settings = {}, log = [];
  const bridge = {
    tell: (kind, v) => { if (!TELLS.includes(kind)) throw new Error("no receiver: " + kind); log.push(kind); keepTell(settings, kind, v) && log.push("keep"); },
  };
  return { settings, log, bridge };
}

test("settings screen: mute is kept as a boolean", () => {
  const { settings, bridge } = fakeMain();
  bridge.tell("muted", 1); assert.equal(settings.muted, true);
  bridge.tell("muted", false); assert.equal(settings.muted, false);
});

test("settings screen: microphone and speaker choices are kept, junk becomes the default", () => {
  const { settings, bridge } = fakeMain();
  bridge.tell("mic", { id: "m1", label: "Mic" }); assert.deepEqual(settings.mic, choice({ id: "m1", label: "Mic" }));
  bridge.tell("speaker", { id: "s1", label: "Spk" }); assert.deepEqual(settings.speaker, choice({ id: "s1", label: "Spk" }));
  bridge.tell("mic", null); assert.equal(settings.mic, choice(null));
  bridge.tell("speaker", 42); assert.equal(settings.speaker, choice(42));
});

test("settings screen: the words that end the talk are kept through finish.words", () => {
  const { settings, bridge } = fakeMain();
  bridge.tell("finish", ["おわり", "  ", "おやすみ"]); assert.deepEqual(settings.finish, finishWords(["おわり", "  ", "おやすみ"]));
  bridge.tell("finish", "junk"); assert.deepEqual(settings.finish, finishWords("junk"));
});

test("settings screen: look keeps a known theme and palette, anything else is the default", () => {
  const { settings, bridge } = fakeMain();
  bridge.tell("look", { theme: "dark", palette: "sakura" }); assert.deepEqual(settings.look, { theme: "dark", palette: "sakura" });
  bridge.tell("look", { theme: "neon", palette: 3 }); assert.deepEqual(settings.look, { theme: "system", palette: "midori" });
});

test("settings screen: seen keeps the last 200 strings only", () => {
  const { settings, bridge } = fakeMain();
  bridge.tell("seen", [...Array.from({ length: 250 }, (_, i) => "n" + i), 7]);
  assert.equal(settings.seen.length, 200); assert.equal(settings.seen.at(-1), "n249"); assert.ok(settings.seen.every((x) => typeof x === "string"));
  bridge.tell("seen", "junk"); assert.deepEqual(settings.seen, []);
});

test("settings screen: tells that are not kept (up, face, notice, count, waited, login) are not touched by keepTell", () => {
  const { settings, log, bridge } = fakeMain();
  for (const k of ["up", "face", "notice", "count", "waited", "login"]) bridge.tell(k, {});
  assert.deepEqual(settings, {}); assert.ok(!log.includes("keep"));
});

test("the window may not tell what main does not answer (the old tell(\"vad\"))", () => {
  assert.throws(() => fakeMain().bridge.tell("vad", true), /no receiver/);
});
