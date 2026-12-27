import test from "node:test";
import assert from "node:assert/strict";
import { badSound, CROWDED } from "../src/core/brain.mjs";
import { about, desk, fakeServer, piece, player, sleep, until } from "./fakes.mjs";

const up = (d) => { d.b.event({ type: "link", up: true }); d.b.event({ type: "state", state: "stopped" }); return d; };
const call = (text = "", ending = "call") => ({ action: "send", call: true, text, ending });
const line = (text, more = {}) => ({ action: "send", text, ending: "done", ...more });

test("waiting: only the call wakes it; the rest of the line is answered", async () => {
  const d = up(desk());
  assert.equal(d.b.face(), "waiting");
  assert.equal(d.log.mic, true);
  await d.b.heard({ action: "none" }, about("wait"));
  assert.deepEqual(d.names(), []);
  await d.b.heard(call("今日は疲れた。"), about("wait"));
  await until(() => d.out.heard.length === 2);
  assert.deepEqual(d.api.did, [["summon", "今日は疲れた。"], ["chat", { text: "今日は疲れた。", voice: true }]]);
  assert.deepEqual(d.out.heard, ["a0", "a1"]);  // the answer, no 「はーい」 before it
  assert.deepEqual(d.log.counts, ["woke", "turn"]);
  assert.equal(d.log.waits.length, 1);
  await until(() => d.b.face() === "listening");
});

test("the name alone: 「はーい」, then listening without a call, then waiting again", async () => {
  const d = up(desk());
  await d.b.heard(call(), about("wait"));
  await until(() => d.b.face() === "listening");
  assert.deepEqual(d.out.heard, ["ack"]);
  await d.b.heard(line("ねえ聞いて。"), about("talk"));
  await until(() => d.out.heard.length === 3 && d.b.face() === "listening");
  d.b.tick(); assert.equal(d.b.mode, "talk");
  d.b.active -= 46000; d.b.tick();
  assert.equal(d.b.face(), "waiting");
});

test("the server sleeps: what is said while it gets ready goes as one line", async () => {
  const d = up(desk());
  d.api.summons = { state: "starting", say: [{ text: "ちょっと待ってね、今、準備するから。", url: "wait" }], answer: null };
  await d.b.heard(call("聞いてよ"), about("wait"));
  assert.equal(d.b.pending.texts.length, 1);
  await d.b.heard(line("ちょっと待ってね"), about("talk"));  // our own voice back
  await d.b.heard(line("今日ね、犬を見たんだ。"), about("talk"));
  await d.b.heard({ action: "ask", ask: "もう一回言って？" }, about("talk"));
  assert.equal(d.names().includes("chat"), false);
  await until(() => d.b.face() === "waking");
  d.b.event({ type: "state", state: "ready" });
  await until(() => d.names().includes("chat"));
  assert.deepEqual(d.api.did.at(-1), ["chat", { text: "聞いてよ。今日ね、犬を見たんだ。", voice: true }]);
});

test("the GPU is busy: the fixed line and the reason, told when it is free, nothing started by itself", async () => {
  const d = up(desk());
  await until(() => d.b.name === "ルナ"); d.b.lines = { free: [{ text: "お待たせ。", url: "free" }] };
  d.api.summons = { state: "busy", reason: "gpu_busy", message: "サーバーの GPU を「会話の試験」が使っています。", say: [{ text: "ごめんね", url: "busy" }], answer: null };
  await d.b.heard(call("ねえ"), about("wait"));
  await until(() => d.b.face() === "busy");
  assert.deepEqual(d.out.heard, ["busy"]);
  assert.match(d.log.view.blocked, /会話の試験/);
  assert.deepEqual(d.log.counts, ["woke", "busy"]);
  assert.equal(d.log.notices.length, 0); assert.equal(d.log.mic, true);  // it can be called again meanwhile
  d.b.event({ type: "gpu", busy: true, message: "まだです" }); assert.equal(d.log.view.blocked, "まだです");
  d.b.event({ type: "gpu", busy: false });
  assert.match(d.log.notices[0].body, /空きました。「ねえ、ルナ」/);
  await until(() => d.out.heard.includes("free")); await until(() => d.b.face() === "waiting");
  d.b.event({ type: "gpu", busy: false }); assert.equal(d.log.notices.length, 1);  // once
  assert.equal(d.names().filter((x) => x === "chat").length, 0);
  d.api.summons = { ...d.api.summons, say: [] }; d.b.lines = {};  // the lines are not made yet: a notice instead of silence
  await d.b.heard(call(), about("wait")); assert.equal(d.log.notices.length, 2);
  d.b.unblock(); d.b.event({ type: "gpu", busy: false }); assert.equal(d.log.notices.length, 2);  // no longer waited for
});

test("spoken over while waiting for the call: the fixed line goes on, and the next talk has its voice", async () => {
  const d = up(desk({ out: player(300) })), ready = d.api.summons;
  d.api.summons = { state: "busy", message: "使用中", say: [{ text: "ごめんね", url: "busy" }], answer: null };
  await d.b.heard(call(), about("wait"));
  await until(() => d.out.heard.includes("busy"));
  d.out.pause();  // the ears: someone speaks over it
  await d.b.heard({ action: "none" }, about("wait", { barged: true, playing: true }));  // not to her: read on
  assert.equal(d.out.paused, false);
  await until(() => !d.out.playing());
  await d.b.heard(call(), about("wait"));
  await until(() => d.out.playing());
  d.out.pause(); d.api.summons = ready;
  await d.b.heard(call("今日は疲れた。"), about("wait", { barged: true, playing: true }));  // the call: what is left of the line is dropped
  await until(() => d.out.heard.includes("a1"));
  assert.deepEqual(d.out.heard, ["busy", "busy", "busy", "a0", "a1"]);  // the first one twice: where it was stopped, it went on
});

test("spoken over while it gets ready, and refused meanwhile: the voice does not stay stopped", async () => {
  const d = up(desk({ out: player(300) }));
  d.api.summons = { state: "starting", say: [{ text: "ちょっと待ってね", url: "wait" }] };
  await d.b.heard(call(), about("wait"));
  await until(() => d.out.heard.includes("wait"));
  d.out.pause();
  d.b.lines = { busy: [{ text: "ごめんね", url: "busy" }] };
  d.b.event({ type: "state", state: "error", code: "gpu_busy", error: "使用中" });
  await d.b.heard(line("あのね。"), about("talk", { barged: true, playing: true, clear: true }));
  await until(() => d.out.heard.includes("busy"));
  assert.equal(d.out.paused, false);
});

test("taken while the server was getting ready: the same as busy, not a failure", async () => {
  const d = up(desk());
  d.api.summons = { state: "starting", say: [] };
  await d.b.heard(call("ねえ"), about("wait"));
  d.b.event({ type: "state", state: "error", code: "gpu_busy", error: "GPU を別の仕事が使っています" });
  assert.equal(d.b.blocked, "GPU を別の仕事が使っています"); assert.ok(!d.log.counts.includes("failed"));
});

test("answered without the GPU", async () => {
  const d = up(desk());
  d.api.summons = { state: "answered", answer: "今は、午後3時10分だよ。", say: [{ text: "今は、午後3時", url: "h15" }, { text: "10分だよ。", url: "m10" }] };
  await d.b.heard(call("今何時？"), about("wait"));
  await until(() => d.out.heard.length === 2);
  assert.deepEqual(d.out.heard, ["h15", "m10"]);
  assert.deepEqual(d.log.view.said, ["今は、午後3時10分だよ。"]);
  assert.equal(d.b.mode, "wait");
});

test("the server fails to get ready", async () => {
  const d = up(desk());
  d.api.summons = { state: "starting", say: [] };
  await d.b.heard(call("ねえ"), about("wait"));
  await sleep(5);
  d.b.event({ type: "state", state: "error", error: "だめでした" });
  assert.equal(d.b.mode, "wait");
  await until(() => d.out.heard.includes("failed"));
  assert.equal(d.log.notices[0].body, "だめでした");
  assert.ok(d.log.counts.includes("failed"));
});

test("spoken over: the reading stops and the answer is told how far it was read", async () => {
  const d = up(desk({ out: player(400) }));
  await d.b.heard(call("話して。"), about("wait"));
  await until(() => d.out.heard.length === 1);
  d.out.pause();
  await d.b.heard(line("いや、ちがう。"), about("talk", { barged: true, playing: true, clear: true }));
  assert.deepEqual(d.api.did.at(-1), ["chat", { text: "いや、ちがう。", voice: true, spoken: ["うん。"] }]);
  assert.equal(d.out.paused, false);
});

test("over the reading, a word made of key strokes is not taken; a clear voice and 「止めて」 are", async () => {
  const d = up(desk({ out: player(5000) }));
  await d.b.heard(call("話して。"), about("wait"));
  await until(() => d.out.heard.length === 1);
  const chats = () => d.names().filter((x) => x === "chat").length;
  await d.b.heard(line("うなぎ。"), about("talk", { playing: true, clear: false }));
  assert.equal(chats(), 1); assert.equal(d.out.playing(), true); assert.equal(d.out.paused, false);
  await d.b.heard({ ...line("止めて。"), intent: "stop" }, about("talk", { playing: true, clear: false }));
  assert.equal(chats(), 2);
  d.out.hush();
});

test("「マイクを止める」: the microphone closes at once, the server is told that nobody listens, a reply is read to its end", async () => {
  const d = up(desk({ out: player(200) }));
  await d.b.heard(call("話して。"), about("wait"));
  await until(() => d.out.heard.length === 1);
  d.b.mute(true);
  assert.equal(d.log.mic, false); assert.deepEqual(d.api.did.at(-1), ["rest", false]);
  await until(() => d.out.heard.length === 2);
  d.b.mute(false); assert.equal(d.log.mic, true); await until(() => d.b.face() === "waiting");
  d.b.sleep(true); await sleep(5); assert.ok(d.api.did.some(([n, now]) => n === "rest" && now === true));  // the PC sleeps: at once
});

test("a sound that fails says why; one that was stopped says nothing", async () => {
  const fail = (e) => ({ load: async (url) => { await sleep(20); throw Object.assign(new Error("x"), e); } });
  const d = up(desk({ out: Object.assign(player(), fail({ code: "not_found", status: 404 })) }));
  d.out.play("a"); d.out.hush(); await sleep(50);
  assert.equal(d.log.view.note, "");
  d.out.play("a"); await until(() => d.log.view.note); assert.match(d.log.view.note, /残っていなかった/);
  assert.match(badSound({ code: "offline" }), /つながらず/); assert.match(badSound(new DOMException("x", "EncodingError")), /壊れて/); assert.match(badSound(new Error("x")), /スピーカー/);
});

test("an aizuchi over the voice goes on from there; a noise reads the sentence again", async () => {
  const d = up(desk({ out: player(500) }));
  await d.b.heard(call("話して。"), about("wait"));
  await until(() => d.out.heard.length === 1);
  await sleep(400); d.out.pause(); d.b.ears.over();
  await d.b.heard({ action: "continue" }, about("talk", { barged: true, playing: true }));
  await until(() => d.out.heard.length === 2);
  assert.match(d.out.heard[1], /^a0@0\.\d/);
  d.out.pause();
  await d.b.heard({ action: "drop" }, about("talk", { barged: true, playing: true }));
  await until(() => d.out.heard.length === 3);
  assert.equal(d.out.heard[2], "a0");
  assert.deepEqual(d.api.did.filter((x) => x[0] === "over"), [["over", ["うん。"]], ["over", null]]);
});

test("spoken on before the reply is heard: one line with the last", async () => {
  const d = up(desk());
  d.b.ears.cfg.merge = true; d.api.slow = 60;
  await d.b.heard(call(), about("wait"));
  await until(() => d.b.face() === "listening");
  await d.b.heard(line("今日さ、", { ending: "open" }), about("talk"));
  await sleep(10);
  await d.b.heard(line("駅で犬を見た。"), about("talk"));
  assert.deepEqual(d.api.did.at(-1), ["chat", { text: "今日さ、駅で犬を見た。", voice: true, replaces: "今日さ、" }]);
});

test("the last answer is still ending on the server: asked again; the server let go: woken for this line", async () => {
  const d = up(desk());
  d.api.fails = ["busy", "busy"];
  await d.b.heard(call("やあ。"), about("wait"));
  await until(() => d.out.heard.length === 2);
  assert.equal(d.names().filter((x) => x === "chat").length, 3);
  d.api.fails = ["not_ready"];
  await until(() => d.b.face() === "listening");
  await d.b.heard(line("まだいる？"), about("talk"));
  await until(() => d.out.heard.length === 4);
  assert.deepEqual(d.api.did.slice(-3).map((x) => x[0]), ["chat", "summon", "chat"]);
});

test("locked: the mic closes, the voice stops, the screen is wiped, the GPU goes back, news waits", async () => {
  const d = up(desk({ out: player(500) }));
  await d.b.heard(call("話して。"), about("wait"));
  await until(() => d.b.face() === "speaking");
  await d.b.lock(true);
  assert.equal(d.log.mic, false); assert.equal(d.b.face(), "locked"); assert.equal(d.out.playing(), false);
  assert.equal(d.log.view.heard, ""); assert.deepEqual(d.log.view.said, []);
  assert.ok(d.names().includes("rest"));
  const n = d.api.did.length;
  d.b.event({ type: "news", items: [{ id: "t1", state: "done", text: "店を調べる", summary: "3 軒あった" }] });
  assert.equal(d.log.notices.length, 0); assert.deepEqual(d.log.view.news, []);
  d.b.ears.push(piece(-20), -20);
  await d.b.heard(call("ねえ"), about("wait", {}));  // what was on its way is too late
  await d.b.lock(false);
  assert.equal(d.log.notices.length, 1);
  assert.equal(d.b.face() === "locked", false);
  assert.ok(d.api.did.length >= n);
});

test("muted: no mic; asleep and back: the line is set anew", async () => {
  const d = up(desk());
  d.b.mute(true); assert.equal(d.log.mic, false); assert.equal(d.b.face(), "muted");
  await d.b.lock(true); await d.b.lock(false); assert.equal(d.log.mic, false);  // unlocking does not unmute
  d.b.mute(false); assert.equal(d.log.mic, true);
  await d.b.sleep(true); assert.equal(d.log.mic, false);
  await d.b.sleep(false); assert.equal(d.log.mic, true);
  d.b.event({ type: "link", up: false, error: "サーバーにつながりません" }); assert.equal(d.b.face(), "offline"); assert.equal(d.log.mic, false);
  d.b.event({ type: "link", up: false, refused: true, error: "トークンが違います" }); assert.equal(d.b.face(), "setup");
});

test("news: one notice each, told aloud at a pause of the talk, a yes is only shown", async () => {
  const d = up(desk({ seen: ["old:done"] }));
  const items = [{ id: "old", state: "done", text: "x", summary: "" }, { id: "a", state: "asking", text: "予約", ask: "18 時でよい？" }];
  d.b.event({ type: "news", items }); d.b.event({ type: "news", items });
  assert.deepEqual(d.log.notices.map((n) => [n.kind, n.body]), [["ask", "18 時でよい？"]]);
  await d.b.open(); await until(() => d.b.face() === "listening");
  d.b.event({ type: "state", state: "ready" });
  d.b.active -= 4000; d.b.tick();
  await until(() => d.names().includes("tell"));
  await until(() => d.b.face() === "listening");
  d.b.active -= 4000; d.b.tick();
  assert.equal(d.names().filter((x) => x === "tell").length, 1);
});

test("news: what is said again about an errand just taken on (say) has no notice and follows the reply sooner", async () => {
  const d = up(desk());
  d.b.event({ type: "news", items: [{ id: "say-1", state: "say", text: "こもれび珈琲のこと、調べてくるね。" }] });
  assert.equal(d.log.notices.length, 0);
  await d.b.open(); await until(() => d.b.face() === "listening");
  d.b.event({ type: "state", state: "ready" });
  d.b.active -= 1000; d.b.tick();  // 1 s of quiet: too soon for news, not for this
  await until(() => d.names().includes("tell"));
});

test("news: two that finished together are told one after the other, each to its end; one told over another window's reading waits", async () => {
  const d = up(desk());
  d.b.event({ type: "news", items: [{ id: "a", state: "done", text: "川を調べる", summary: "あ" }, { id: "b", state: "done", text: "ペンギンを調べる", summary: "い" }] });
  await d.b.open(); await until(() => d.b.face() === "listening");
  d.b.event({ type: "state", state: "ready" });
  d.b.active -= 4000; d.b.tick();
  await until(() => d.names().filter((x) => x === "tell").length === 1);
  d.b.tick(); d.b.tick();  // reading: nothing over it
  assert.equal(d.names().filter((x) => x === "tell").length, 1);
  await until(() => d.b.face() === "listening");
  assert.deepEqual(d.b.news.map((n) => n.told), [true, false]);  // only the first was marked: the second still waits for its turn
  d.b.active -= 4000; d.b.tick();
  await until(() => d.names().filter((x) => x === "tell").length === 2);

  // the server says something is still being read (another window): not lost, told later
  const e = up(desk());
  e.api.chat = [{ type: "done", reply: "", stats: {}, wait: 0.05 }];
  e.b.event({ type: "news", items: [{ id: "c", state: "done", text: "x", summary: "" }] });
  await e.b.open(); await until(() => e.b.face() === "listening");
  e.b.event({ type: "state", state: "ready" });
  e.b.active -= 4000; e.b.tick();
  await until(() => e.names().includes("tell"));
  await until(() => e.b.news[0].told === false);
  e.api.chat = [{ type: "sentence", i: 0, text: "終わったよ。" }, { type: "done", reply: "終わったよ。", turn: 5, stats: {} }];
  e.b.active -= 4000; e.b.tick();
  assert.equal(e.names().filter((x) => x === "tell").length, 1);  // too early (wait is 0.05 s)
  await sleep(80); e.b.active -= 4000; e.b.tick();
  await until(() => e.names().filter((x) => x === "tell").length === 2);
});

test("timers: rings by its own clock, also locked (the sound alone); one that was missed is said", async () => {
  const d = up(desk()), order = [], load = d.out.load, timer = d.api.timer;
  d.out.load = (u) => { order.push("load"); return load(u); }; d.api.timer = (...a) => { order.push(a[1]); return timer(...a); };
  const t = (o) => ({ id: "t1", label: "3分", text: "3分たったよ。", due: Date.now() / 1000 + 0.05, state: "on", audio: true, ...o });
  d.b.event({ type: "timers", now: Date.now() / 1000, timers: [t()] });
  assert.equal(d.log.view.timers.length, 1);
  await until(() => d.out.heard.length === 1);
  assert.equal(d.log.beeps, 1); assert.deepEqual(d.out.heard, ["timers/t1/audio"]); assert.deepEqual(order, ["load", "rung"]);  // the server forgets its voice once it has rung
  assert.deepEqual(d.api.did.at(-1), ["timer", "t1", "rung"]);
  d.b.event({ type: "timers", now: Date.now() / 1000, timers: [t()] }); await sleep(80);
  assert.equal(d.log.beeps, 1);  // not twice
  await d.b.lock(true);
  d.b.event({ type: "timers", now: Date.now() / 1000, timers: [t({ id: "t2" })] });
  await until(() => d.log.beeps === 2); await sleep(20);
  assert.equal(d.log.notices.at(-1).body, "時間です。"); assert.equal(d.out.heard.length, 1);
  await d.b.lock(false);
  d.b.event({ type: "timers", now: Date.now() / 1000, timers: [t({ id: "t3", state: "missed" })] });
  assert.match(d.log.notices.at(-1).body, /つながっていない間/);
});

test("a clock that differs from the server's", async () => {
  const d = up(desk({ clock: () => Date.now() - 3600e3 }));
  d.b.event({ type: "timers", now: Date.now() / 1000, timers: [{ id: "t", label: "1分", text: "", due: Date.now() / 1000 + 0.03, state: "on" }] });
  await until(() => d.log.beeps === 1);
});

test("「今のは呼んでない」: counted, silent, the GPU goes back", async () => {
  const d = up(desk({ out: player(500) }));
  await d.b.heard(call("x"), about("wait")); await until(() => d.b.face() === "speaking");
  await d.b.notCalled();
  assert.equal(d.b.face(), "waiting"); assert.ok(d.log.counts.includes("not_called")); assert.ok(d.names().includes("rest"));
});

test("a slow recognition says the server is crowded, and the words go away with the next quick one", async () => {
  const d = up(desk());
  await d.b.heard({ action: "none", busy: true, stt_s: 11.4 }, about("wait"));
  assert.match(d.b.page.note, new RegExp(CROWDED));
  assert.match(d.b.page.note, /11 秒/);
  await d.b.heard({ action: "none", busy: false, stt_s: 0.3 }, about("wait"));
  assert.equal(d.b.page.note, "");
});

test("who to talk with: the list comes with the view, a choice goes to the server, and a choice made elsewhere changes the name", async () => {
  const server2 = { name: "ルナ", profile: "luna", characters: [{ profile: "mio", name: "ミオ" }, { profile: "luna", name: "ルナ" }], names: ["ルナ"], clips: {} };
  const d = desk({ api: fakeServer({ view: async () => ({ ...server2, state: "stopped", vad: {}, gaps_ms: {}, follow_seconds: 45 }) }) });
  d.api.character = async (p) => { d.api.did.push(["character", p]); Object.assign(server2, p === "mio" ? { name: "ミオ", profile: "mio", names: ["ミオ", "みお"] } : {}); return { profile: p, applied: true }; };
  up(d); await until(() => d.b.characters.length === 2);
  assert.deepEqual([d.b.profile, d.b.name], ["luna", "ルナ"]);
  await d.b.setCharacter("mio");
  assert.deepEqual(d.api.did.at(-1), ["character", "mio"]);
  assert.deepEqual([d.b.profile, d.b.name, d.log.view.name], ["mio", "ミオ", "ミオ"]);
  Object.assign(server2, { name: "ルナ", profile: "luna", names: ["ルナ"] });  // chosen on the page
  let told = 0; d.b.changedChoice = () => { told++; };
  d.b.event({ type: "character", name: "ルナ" });
  await until(() => d.b.profile === "luna" && told === 1);
  assert.equal(d.log.view.name, "ルナ");
});

test("an older server that does not know who to talk with shows no choice", async () => {
  const d = up(desk());
  await until(() => d.log.view?.name === "ルナ");
  assert.deepEqual([d.b.profile, d.b.characters], ["", []]);
});

test("a refusal (a server that had just started) asks for a token only until the line is there again; a token asked for by hand stays asked", () => {
  const d = up(desk());
  d.b.event({ type: "link", up: false, refused: true, error: "トークンが違います" }); assert.equal(d.b.face(), "setup");
  d.b.event({ type: "link", up: true }); assert.notEqual(d.b.face(), "setup");
  d.b.setup = true;  // 「トークンを入れ直す」 from the tray
  d.b.event({ type: "link", up: false, error: "x" }); d.b.event({ type: "link", up: true });
  assert.equal(d.b.face(), "setup");
});

test("what an errand asks: answered here only when this PC's token has the mark, in words for the screen when it cannot be", async () => {
  const d = up(desk());
  await until(() => d.log.view?.answers === false);
  assert.match((await d.b.answer("e1", "a1", true)).error, /画面（ブラウザ）で/);  // no mark: nothing is sent
  assert.deepEqual(d.names().filter((n) => n === "answer"), []);
  const asked = [];
  const api = fakeServer({ answer: async (...a) => { asked.push(a); if (a[1] === "old") throw Object.assign(new Error("x"), { status: 409 }); return { state: "written" }; } });
  api.view = async () => ({ name: "ルナ", state: "stopped", vad: {}, gaps_ms: {}, follow_seconds: 45, clips: {}, answers: true });
  const m = up(desk({ api }));
  await until(() => m.log.view?.answers === true);
  assert.deepEqual(await m.b.answer("e1", "a1", true), {});
  assert.deepEqual(await m.b.answer("e2", "a2", false), {});
  assert.match((await m.b.answer("e3", "old", true)).error, /もう答えてある/);
  assert.match((await m.b.answer("e4", null, true)).error, /答えられません/);  // a news of an older server has no ask_id
  assert.deepEqual(asked, [["e1", "a1", true], ["e2", "a2", false], ["e3", "old", true]]);
});
