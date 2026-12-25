import test from "node:test";
import assert from "node:assert/strict";
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { carryOver, MARK } from "../src/main/carry.mjs";
import { APP, BUILD, CONNECT, PAGES } from "../src/main/defaults.mjs";
import { readHouse, settle } from "../src/main/house.mjs";
import { houseUrl } from "../src/main/rules.mjs";
import { ARGS, loginPlan, shortcutPlan } from "../src/main/startup.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
// a made-up house (what a house's own file says; the real one of this repository is tested beside it, not here)
const SAMPLE = {
  connect: { url: "https://home.example.net:8395", https: [".example.net"], http: [], hint: "つなぐ先は、https で始まる example.net の住所にしてください。", moved_from: ["https://home.example.net:8190"] },
  pages: { talk: "/#talk", record: "/#record" },
  build: { cache: "~/.cache/sample-house", speech: "/opt/hearthside/speechcpp", silero: "/opt/hearthside/silero-vad" },
  app: { before: [{ id: "sample.companion", dataDir: "sample-companion" }] },
};
const ME = { ...APP, before: settle(SAMPLE).app.before };  // the app's names, with the ids and folders that house shipped before
const tmp = () => mkdtempSync(join(tmpdir(), "hearthside-"));

test("without a house file the app runs on the table: no address, no pages, https for any host, http for this machine", () => {
  const s = settle();
  assert.deepEqual(s.connect, CONNECT);
  assert.deepEqual(s.pages, PAGES);
  assert.deepEqual(s.pages, {});
  assert.equal(s.connect.url, "");
  assert.equal(houseUrl("https://example.org:9000", s.connect), "https://example.org:9000");
  assert.equal(houseUrl("http://127.0.0.1:8190", s.connect), "http://127.0.0.1:8190");
  for (const u of ["http://example.org", "http://192.168.0.5:8190", "https://u@example.org", "https://example.org/x"]) assert.equal(houseUrl(u, s.connect), null, u);
  assert.deepEqual(readHouse(join(tmp(), "nothing.json")), {});
});

test("a house's file gives the values the app takes over the table (A5): the address, the rule, the pages, where it is built, what it shipped before", () => {
  const dir = tmp(), file = join(dir, "house.json");
  writeFileSync(file, JSON.stringify(SAMPLE));
  const s = settle(readHouse(file));
  assert.deepEqual(s.connect, SAMPLE.connect);
  assert.deepEqual(s.pages, SAMPLE.pages);
  assert.deepEqual(s.build, { ...BUILD, ...SAMPLE.build });
  assert.equal(s.build.electron, BUILD.electron);
  assert.equal(s.build.speechVersion, BUILD.speechVersion);
  assert.deepEqual(s.app, SAMPLE.app);
  assert.deepEqual(APP.before, [], "the table has no id of a house's before");
  assert.deepEqual(settle().app, { before: [] });
  assert.deepEqual(settle().parts, [], "no part of this PC unless a house says one");
  // the setup c of examples/setups (the ears on this PC) is a house file this app takes as it is
  assert.equal(settle(readHouse(join(dirname(fileURLToPath(import.meta.url)), "../../../examples/setups/c-house.json"))).parts[0].name, "app-ears");
  assert.deepEqual(settle({ parts: [{ name: "app-ears", kind: "stt", url: "http://127.0.0.1:8401", token_file: "~/part.token" }] }).parts,
    [{ name: "app-ears", kind: "stt", url: "http://127.0.0.1:8401", token_file: "~/part.token" }]);
  // the app's own address passes its own rule, the old one-by-one cases hold in rules.test.mjs
  assert.equal(houseUrl(s.connect.url, s.connect), s.connect.url);
});

test("a house file with a part of the wrong kind is an error naming it", () => {
  for (const [bad, what] of [
    [{ connect: { https: "x" } }, "connect.https"], [{ connect: { https: ["a/b"] } }, "connect.https"], [{ connect: { http: ["*"] } }, "connect.http"],
    [{ connect: { http: [".lan"] } }, "connect.http"], [{ connect: { url: 3 } }, "connect.url"], [{ connect: { hint: 3 } }, "connect.hint"],
    [{ pages: { talk: "https://evil.example/" } }, "pages.talk"], [{ pages: { talk: 1 } }, "pages.talk"],
    [{ build: { nothing: "x" } }, "build.nothing"], [{ app: { before: [{ id: "x" }] } }, "app.before"], [{ app: { before: [{ id: "x", dataDir: "../y" }] } }, "app.before"], [{ build: { cache: 3 } }, "build.cache"], [[], "object"], [null, "object"],
    [{ connect: { moved_from: "https://a.example" } }, "connect.moved_from"], [{ connect: { url: "https://a.example", moved_from: [3] } }, "connect.moved_from"],
    [{ connect: { moved_from: ["https://a.example"] } }, "connect.moved_from"],
    [{ parts: {} }, "parts"], [{ parts: [{ name: "a b", kind: "stt", url: "http://127.0.0.1:8401" }] }, "0].name"],
    [{ parts: [{ name: "e", kind: "tts", url: "http://127.0.0.1:8401" }] }, "0].kind"],
    [{ parts: [{ name: "e", kind: "stt", url: "http://192.0.2.1:8401" }] }, "0].url"], [{ parts: [{ name: "e", kind: "stt", url: "https://127.0.0.1:8401" }] }, "0].url"],
    [{ parts: [{ name: "e", kind: "stt", url: "http://127.0.0.1:8401", token_file: 3 }] }, "0].token_file"],
    [{ parts: [{ name: "e", kind: "stt", url: "http://127.0.0.1:8401" }, { name: "e", kind: "stt", url: "http://127.0.0.1:8402" }] }, "twice"],
  ]) assert.throws(() => settle(bad), new RegExp(what.replace(".", "\\.")), JSON.stringify(bad));
  const dir = tmp(); writeFileSync(join(dir, "h.json"), "{ not json");
  assert.throws(() => readHouse(join(dir, "h.json")), /h\.json/);
});

test("the table is the one place: no address, name, folder or path of this house is written in the app's other files", () => {
  const files = [];
  const walk = (d) => { for (const f of readdirSync(d)) { const p = join(d, f); if (statSync(p).isDirectory()) { if (!["vad", "node_modules"].includes(f)) walk(p); } else if (/\.(mjs|cjs|js|html)$/.test(f)) files.push(p); } };
  walk(join(ROOT, "src")); files.push(join(ROOT, "scripts/build.mjs"));
  const words = /\.ts\.net|tail[0-9a-f]{4,}|\/srv\/|\.cache\/|DEFAULT_URL|example\.net/;
  const where = files.filter((f) => !f.endsWith("defaults.mjs")).flatMap((f) => readFileSync(f, "utf8").split("\n").map((l, i) => [f, i + 1, l]).filter(([, , l]) => words.test(l.replace(/\/\/.*$/, ""))));
  assert.deepEqual(where.map(([f, i]) => `${f.slice(ROOT.length)}:${i}`), []);
  assert.deepEqual(JSON.parse(readFileSync(join(ROOT, "package.json"), "utf8")).productName, APP.name);
});

// ---------- the folder of before, carried once ----------

function before(appData, files = { "settings.json": '{"url":"https://home.example.net:8190","secret":"AAAA"}', "counts.json": "{}", "Local State": '{"os_crypt":{"encrypted_key":"KEY"}}' }) {
  const old = join(appData, ME.before[0].dataDir);
  mkdirSync(join(old, "Cache"), { recursive: true });
  for (const [f, v] of Object.entries(files)) writeFileSync(join(old, f), v);
  writeFileSync(join(old, "Cache", "data_0"), "cache");
  return old;
}

test("the folder of before is carried over once: settings, counts and the key (Local State), not the caches; the old one stays", () => {
  const a = tmp(), old = before(a);
  const r = carryOver(a, ME), now = join(a, APP.dataDir);
  assert.equal(r.from, old);
  for (const f of ["settings.json", "counts.json", "Local State"]) assert.equal(readFileSync(join(now, f), "utf8"), readFileSync(join(old, f), "utf8"), f);
  assert.equal(existsSync(join(now, "Cache")), false);
  assert.equal(existsSync(join(old, "settings.json")) && existsSync(join(old, "Cache", "data_0")), true, "the old folder is left as it was");
  assert.equal(JSON.parse(readFileSync(join(now, MARK), "utf8")).from, old);
  // the second start does nothing, and what changed in either folder since is not touched
  writeFileSync(join(old, "settings.json"), '{"secret":"BBBB"}'); writeFileSync(join(now, "settings.json"), '{"secret":"MINE"}');
  assert.equal(carryOver(a, ME), null);
  assert.equal(readFileSync(join(now, "settings.json"), "utf8"), '{"secret":"MINE"}');
  assert.equal(readFileSync(join(old, "settings.json"), "utf8"), '{"secret":"BBBB"}');
  // even if the new folder is made empty again (the mark is what says it was done), nothing comes again
  rmSync(join(now, "settings.json"));
  assert.equal(carryOver(a, ME), null);
  assert.equal(existsSync(join(now, "settings.json")), false);
});

test("nothing to carry: no folder of before, no mark; a start that was cut short goes on and does not write over", () => {
  const a = tmp();
  assert.equal(carryOver(a, ME), null);
  assert.equal(existsSync(join(a, APP.dataDir)), false, "nothing is made when there is nothing to carry");
  const old = before(a), now = join(a, APP.dataDir);
  mkdirSync(now); writeFileSync(join(now, "settings.json"), '{"secret":"HALF"}');  // cut short: one file there, no mark
  const r = carryOver(a, ME);
  assert.ok(r);
  assert.equal(readFileSync(join(now, "settings.json"), "utf8"), '{"secret":"HALF"}');
  assert.equal(readFileSync(join(now, "Local State"), "utf8"), readFileSync(join(old, "Local State"), "utf8"));
  assert.ok(existsSync(join(now, MARK)));
  // the new folder is the old one's own name: nothing to carry from itself
  const same = { ...ME, dataDir: ME.before[0].dataDir };
  assert.equal(carryOver(a, same), null);
});

// ---------- Windows' records with the id ----------

const EXE = "C:\\Apps\\hearthside\\companion.exe";
const run = (name, over = {}) => ({ name, path: EXE, args: ARGS, scope: "user", enabled: true, ...over });

test("0.3.12 -> 0.4.0 on the same PC: the folder, the id and the value that starts it are the same, so nothing moves and nothing is lost", () => {
  // what 0.3.12 left: %APPDATA%\\hearthside with its settings, counts, key and its mark of the carry it did (from the folder of before, which is still there)
  const a = tmp(), old = before(a), now = join(a, APP.dataDir);
  assert.ok(carryOver(a, ME), "0.3.12's own first start");
  writeFileSync(join(now, "settings.json"), '{"url":"https://home.example.net:8190","secret":"CHANGED-SINCE","mode":"full","seen":["a"]}');
  const left = Object.fromEntries(readdirSync(now).map((f) => [f, readFileSync(join(now, f))]));
  // 0.4.0's first start: carryOver finds its mark and does nothing; not one byte of the folder changes, the old folder is as it was
  assert.equal(carryOver(a, ME), null);
  assert.deepEqual(Object.fromEntries(readdirSync(now).map((f) => [f, readFileSync(join(now, f))])), left);
  assert.equal(existsSync(join(old, "settings.json")), true);
  // Windows' value (HKCU Run, "hearthside", --hidden) and the shortcut are the ones 0.3.12 made: nothing to change, switched off stays off
  assert.deepEqual(loginPlan([run(ME.id)], ME, EXE), []);
  assert.deepEqual(loginPlan([run(ME.id, { enabled: false })], ME, EXE), []);
  assert.deepEqual(shortcutPlan({ target: EXE, appUserModelId: ME.id }, null, ME, EXE), { removeOld: false, write: false });
  // a PC that never had the folder of before (0.3.11 or later from the start): nothing to carry, nothing made
  assert.equal(carryOver(tmp(), ME), null);
});

test("start with Windows: the value of the id before moves to the id now, as it was set (on or off), and the old one is removed", () => {
  const was = ME.before[0].id;
  assert.deepEqual(loginPlan([run(was)], ME, EXE), [{ set: { name: ME.id, path: EXE, args: ARGS, enabled: true } }, { remove: { name: was, path: EXE, args: ARGS } }]);
  assert.deepEqual(loginPlan([run(was, { enabled: false })], ME, EXE)[0].set.enabled, false);
  assert.deepEqual(loginPlan([run(was), run(ME.id, { enabled: false })], ME, EXE), [{ remove: { name: was, path: EXE, args: ARGS } }], "the one that is there stays as it is");
  assert.deepEqual(loginPlan([], ME, EXE), []);
  assert.deepEqual(loginPlan([run(ME.id)], ME, EXE), []);
  assert.deepEqual(loginPlan([run("Something else")], ME, EXE), []);
  assert.deepEqual(loginPlan([run(was, { scope: "machine" })], ME, EXE), [], "only the user's own values");
  // the folder moved: the value follows, with what it was
  assert.deepEqual(loginPlan([run(ME.id, { path: "C:\\Old\\companion.exe", enabled: false })], ME, EXE), [{ set: { name: ME.id, path: EXE, args: ARGS, enabled: false } }]);
  assert.deepEqual(loginPlan([run(ME.id, { path: EXE.toLowerCase() })], ME, EXE), []);
});

test("the start menu's shortcut: written again when it does not carry the id now; the old Electron one goes when it was ours", () => {
  const link = (over = {}) => ({ target: EXE, appUserModelId: ME.id, ...over });
  assert.deepEqual(shortcutPlan(link(), null, ME, EXE), { removeOld: false, write: false });
  assert.equal(shortcutPlan(null, null, ME, EXE).write, true);
  assert.equal(shortcutPlan(link({ appUserModelId: ME.before[0].id }), null, ME, EXE).write, true, "the id before: notices would not follow it");
  assert.equal(shortcutPlan(link({ target: "C:\\other.exe" }), null, ME, EXE).write, true);
  assert.equal(shortcutPlan(link({ target: EXE.toUpperCase() }), null, ME, EXE).write, false);
  assert.equal(shortcutPlan(link(), link({ appUserModelId: ME.before[0].id }), ME, EXE).removeOld, true);
  assert.equal(shortcutPlan(link(), link({ appUserModelId: ME.id }), ME, EXE).removeOld, true);
  assert.equal(shortcutPlan(link(), link({ appUserModelId: "someone.else" }), ME, EXE).removeOld, false);
  assert.ok(!APP.namesBefore.includes(APP.name), "the shortcut just written is not one to take away");
});
