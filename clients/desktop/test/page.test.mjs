// The owner's page of hearthside serve (server/hearthside/page/core.mjs): read here, as the page reads it in a browser, without
// the DOM. It lives with the server; the tests of the JavaScript live here.
import test from "node:test";
import assert from "node:assert/strict";
import { actions, headers, lines, oldest, order, sizeText, voiceLabel, voiceNote, words } from "../../../server/hearthside/page/core.mjs";

test("errands: those to answer first, then those under way, then the newest finished", () => {
  const got = order([
    { id: "a", state: "done", updated: 5 }, { id: "b", state: "asking", updated: 1 }, { id: "c", state: "running", updated: 2 },
    { id: "d", state: "done", updated: 9 }, { id: "e", state: "cancelled", updated: 10 }, { id: "f", state: "written", created: 3 },
  ]).map((e) => e.id);
  assert.deepEqual(got, ["b", "c", "f", "d", "a", "e"]);
});

test("what may be done: answer an ask, end one under way, take a finished one off", () => {
  assert.deepEqual(actions({ state: "asking", ask: { id: "q1" } }), { answer: true, cancel: false, remove: false });
  assert.deepEqual(actions({ state: "asking" }), { answer: false, cancel: false, remove: false });
  assert.deepEqual(actions({ state: "handed" }), { answer: false, cancel: true, remove: false });
  assert.deepEqual(actions({ state: "done" }), { answer: false, cancel: false, remove: true });
});

test("the record: oldest first, hidden turns and resets as they are", () => {
  const turns = [{ t: 30, user: "ありがとう", reply: "どういたしまして", cut: true }, { reset: 20 }, { t: 10, user: "x", hidden: true }, { t: 5, user: "こんにちは", reply: "やあ" }];
  assert.deepEqual(lines(turns).map((x) => x.kind), ["me", "her", "reset", "me", "her"]);
  assert.equal(lines(turns).at(-1).cut, true);
  assert.equal(oldest(turns), 5);
  assert.equal(oldest([]), null);
});

test("a change carries the page's mark; the token only when given", () => {
  assert.deepEqual(headers("", "GET"), {});
  assert.deepEqual(headers("tok", "POST", true), { Authorization: "Bearer tok", "X-Hearthside-Request": "1", "Content-Type": "application/json" });
  assert.deepEqual(headers("", "DELETE"), { "X-Hearthside-Request": "1" });
});

test("sizes and the words of errors", () => {
  assert.equal(sizeText(512), "512 B");
  assert.equal(sizeText(2048), "2 KB");
  assert.equal(sizeText(3 << 20), "3.0 MB");
  assert.equal(sizeText(-1), "");
  assert.match(words(401), /トークン/);
  assert.match(words(403, { error: { message: "needs tasks" } }), /needs tasks/);
  assert.match(words(500, null), /500/);
});

test("a light voice says what does nothing with it; the others say nothing", () => {
  assert.equal(voiceLabel({ name: "a", label: "" }), "a");
  assert.equal(voiceNote({ name: "a", label: "いつもの声" }), "");
  assert.match(voiceNote({ name: "b", label: "ルナ (速い)", style: false, note: "話し方の指示と感情のタグは効きません" }), /^ルナ \(速い\): .*効きません。$/);
  assert.match(words(409, { error: { code: "part_failed", message: "準備ができませんでした" } }), /準備/);
});
