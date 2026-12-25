// The log in the app's data folder (src/main/log.mjs): it does not grow, it does not take the token, and it says how the run before ended.
import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, LinkNote, Log, NAME } from "../src/main/log.mjs";

const tmp = () => mkdtempSync(join(tmpdir(), "hearthside-log-"));
const text = (d) => readFileSync(join(d, NAME), "utf8");
const TOKEN = "k7Qm2-pXz9.Tn4~vB8+rLc3Yw6/Ea0Dh=";

test("a line is one line: the time, the process, the event, a short text", () => {
  const d = tmp(), at = new Date(2026, 11, 19, 3, 30, 5, 7), log = new Log(d, { now: () => at, pid: 4242 });
  log.write("start", "hearthside 0.4.0\nsecond line\twith   spaces");
  log.write("will-quit");
  log.write("long", "x ".repeat(500));
  const lines = text(d).split("\n").filter(Boolean);
  assert.equal(lines.length, 3);
  assert.match(lines[0], /^2026-12-19T03:30:05\.007[+-]\d\d:\d\d 4242 start hearthside 0\.4\.0 second line with spaces$/);
  assert.match(lines[1], / 4242 will-quit$/);
  assert.ok(lines[2].length < 340);
});

test("the token is never in it: not as Bearer, not as the secret that was given, not as a long run of token characters", () => {
  const d = tmp(), log = new Log(d);
  log.hide(TOKEN);
  log.write("a", `Authorization: Bearer ${TOKEN}`);
  log.write("b", `fetch failed for ${TOKEN} at once`);
  log.write("c", "the url was https://home.example.net:8190/api/v1/device?x=" + "A".repeat(60));
  log.write("d", describe(new Error(`bad Bearer ${TOKEN}`)));
  const all = text(d);
  assert.ok(!all.includes(TOKEN) && !all.includes(TOKEN.slice(0, 20)), all);
  assert.match(all, /Bearer \[secret\]/);
  assert.match(all, /\[long\]/);
});

test("it does not grow: past `max` the file becomes hearthside.log.1, the one before is replaced, and the two stay within twice max", () => {
  const d = tmp(), max = 2000, log = new Log(d, { max });
  for (let i = 0; i < 2000; i++) log.write("alive", `rss ${i} MB, window hidden`);
  assert.deepEqual(readdirSync(d).sort(), [NAME, NAME + ".1"]);
  assert.ok(statSync(join(d, NAME)).size <= max && statSync(join(d, NAME + ".1")).size <= max);
  assert.match(text(d), /rss 1999 MB/, "the newest line is in the file");
});

test("the size is counted in bytes: lines in Japanese (3 bytes a character) keep the two files within twice max too", () => {
  const d = tmp(), max = 2000, log = new Log(d, { max });
  for (let i = 0; i < 500; i++) log.write("link", `down: ${"サーバーにつながりません".repeat(20)} ${i}`);
  assert.ok(statSync(join(d, NAME)).size <= max && statSync(join(d, NAME + ".1")).size <= max, `${statSync(join(d, NAME)).size} ${statSync(join(d, NAME + ".1")).size}`);
});

test("what a run before left: no log, a run that ended with exit, a run that stopped without a word (its last line says when it was last alive)", () => {
  const d = tmp();
  assert.match(new Log(d).previous(), /^none/);
  const a = new Log(d, { pid: 1 }); a.write("start"); a.write("exit", "code 0");
  assert.equal(new Log(d).previous(), "ended with exit");
  a.write("quit", "code 0");  // Electron's `quit` comes after its `exit`
  assert.equal(new Log(d).previous(), "ended with exit");
  const b = new Log(d, { pid: 2, now: () => new Date(2026, 11, 19, 1, 2, 3) }); b.write("start"); b.write("alive", "rss 90 MB");  // then: nothing
  const c = new Log(d, { pid: 3 }).previous();
  assert.match(c, /^no exit line; its last line: 2026-12-19T01:02:03.* alive rss 90 MB/);
  // a start that found another one running ends with its own word, so the run that is going on is not taken for an ended one
  writeFileSync(join(d, NAME), "2026-12-19T01:02:03.000+09:00 7 alive rss 90 MB\n");
  assert.match(new Log(d).previous(), /^no exit line/);
});

test("a log that cannot be written does not stop anything", () => {
  const d = join(tmp(), "a-file");
  writeFileSync(d, "not a folder");
  const log = new Log(join(d, "inside"));
  assert.doesNotThrow(() => { log.write("start"); log.hide(null); log.previous(); });
});

test("the line to the server: down and up are lines, a server that stays down is a line at the first try and at 10, 100 ... and when the error changes", () => {
  let t = 0;
  const n = new LinkNote(() => (t += 30000)), lines = [];
  const feed = (e) => { const l = n.feed(e); if (l) lines.push(l); };
  feed({ up: true }); feed({ up: true });
  feed({ up: false, error: "サーバーにつながりません" });
  for (let i = 0; i < 12; i++) feed({ up: false, error: "サーバーにつながりません" });
  feed({ up: false, error: "サーバーが断りました（502）" });
  feed({ up: false, refused: true, error: "トークンが違います" });
  feed({ up: true });
  assert.equal(lines.length, 6, lines.join("\n"));
  assert.match(lines[0], /^up$/);
  assert.match(lines[1], /^down: サーバーにつながりません$/);
  assert.match(lines[2], /^still down \(try 10,/);
  assert.match(lines[3], /^still down, now: サーバーが断りました（502）/);
  assert.match(lines[4], /refused/);
  assert.match(lines[5], /^up again after \d+ s and 15 tries$/);
});

test("where it went wrong keeps the file's name and line, not the folders (they are long, and name the user)", () => {
  const e = new TypeError("x is not a function"), log = new Log(tmp());
  e.stack = "TypeError: x is not a function\n    at connect (file:///C:/Apps/hearthside/companion/resources/app/src/main/main.mjs:108:12)\n    at D:\\apps\\hearthside\\resources\\app\\src\\core\\api.mjs:40:3\n    at async Promise.all (index 0)";
  const t = log.clean(describe(e));
  assert.equal(t, "TypeError: x is not a function | at connect (main.mjs:108:12) | at api.mjs:40:3 | at async Promise.all (index 0)");
});
