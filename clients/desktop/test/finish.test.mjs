import assert from "node:assert/strict";
import { test } from "node:test";
import { core, Finish, MAX, WORDS, wordOk, words } from "../src/core/finish.mjs";
import { about, desk, player, sleep, until } from "./fakes.mjs";

const f = new Finish(WORDS, ["ルナ", "るな", "ルーナ"]);

test("the whole line is the word", () => {
  for (const t of ["おやすみ。", "お休みなさい。", "またね！", "じゃあ、またね。", "ありがとう、またね。", "もういいよ。", "もう良いよ。", "終わり。", "おわり", "もう終わりにして。", "今日はもう終わりね。", "聞くのやめて。", "聞くの止めて。", "ばいばーい。", "じゃあね、おやすみ。",
    "ルナ、おやすみ。", "ルナちゃん、またね。", "ねえ、ルナ、聞くのやめて。", "おやすみ、るな。", "ルナ、もう寝るから、おやすみ。", "みんな、またね。", "まるな、聞くのやめて。"]) assert.ok(f.of(t), t);
  assert.equal(f.of("ルナ、お休み。"), "night"); assert.equal(f.of("またね。"), "bye");
});

test("in the middle of a talk it is nothing", () => {
  for (const t of ["", "。", "もう終わりにしようと思ってるんだけど、どう思う？", "終わり？", "もういいよって言われた。", "おやすみのキスって何？", "昨日はおやすみって言わずに寝ちゃった。", "またねって英語で何て言うの？", "お休みの日は何してる？", "明日は休み。", "夏休みももう終わりだね。", "映画の終わりが悲しかった。",
    "黙って。", "待って。", "ちょっと待って。", "止めて。", "やめて。", "もういい。", "聞くのやめてって言ったのに。", "じゃあ、次の話。", "ありがとう。", "うん。", "もう寝るね。", "もう寝るから、おやすみ、って言ったら怒られた。", "またねこの話？", "ルナ、今何時？", "ルナ。", "みんな、またねこ見た。", "みんなの話、終わり。"]) assert.equal(f.of(t), null, t);
});

test("the owner's own words; what cannot be one", () => {
  assert.equal(new Finish([], ["ルナ"]).of("おやすみ"), null);
  assert.equal(new Finish(["以上"], ["ルナ"]).of("以上です。"), "bye"); assert.ok(new Finish(["a.b(c"]).of("a.b(c"));
  assert.ok(wordOk("うん").error && wordOk("ルナ", [], "ルナ").error && wordOk("あ").error && wordOk("オヤスミ", WORDS).error && wordOk("あ".repeat(21)).error && wordOk("待って").error);
  assert.equal(wordOk(" 以上 ", WORDS).word, "以上");
  assert.deepEqual(words(undefined), WORDS); assert.deepEqual(words([]), []); assert.deepEqual(words(["以上", 3, "以上", "うん", null]), ["以上"]);
  assert.equal(words(Array.from({ length: 50 }, (_, i) => "言葉" + String.fromCharCode(0x3042 + i))).length, MAX.words);
  assert.equal(core("オヤスミ〜♪"), "おやすみ");
});

const up = (d) => { d.api.view = async () => ({ name: "ルナ", names: ["ルナ", "るな"], vad: {}, gaps_ms: {}, follow_seconds: 45, idle_minutes: 5, limits: { follow_seconds: [10, 300], idle_minutes: [1, 30] }, clips: { bye: [{ text: "はーい、またね。", url: "bye" }], night: [{ text: "はーい、おやすみ。", url: "night" }] } }); d.b.event({ type: "link", up: true }); d.b.event({ type: "state", state: "ready" }); return d; };
const send = (text, more = {}) => ({ action: "send", text, ending: "done", ...more });

test("a word that ends the talk: a short answer, waiting again, the microphone open, the GPU as after a mute", async () => {
  const d = up(desk()); await sleep(5);
  await d.b.heard({ action: "send", call: true, text: "", ending: "call" }, about("wait")); assert.equal(d.b.mode, "talk");
  await d.b.heard(send("うん、またね。"), about("talk"));
  await until(() => d.out.heard.includes("bye"));
  assert.equal(d.b.mode, "wait"); assert.equal(d.log.mic, true); assert.ok(!d.names().includes("chat")); assert.deepEqual(d.api.did.at(-1), ["rest", false]); assert.ok(d.log.counts.includes("finished"));
  await until(() => d.b.face() === "waiting");
  await d.b.heard({ action: "send", call: true, text: "元気？", ending: "done" }, about("wait")); assert.ok(d.names().includes("chat"));  // the call wakes her again
});

test("over the reading, also when it was not loud: it stops, and the server hears how far it came", async () => {
  const d = up(desk({ out: player(300) })); await sleep(5); d.b.mode = "talk";
  d.b.say("何か話して", { body: {}, tStop: 0 }); await until(() => d.b.face() === "speaking");
  await d.b.heard(send("ルナ、おやすみ。", { intent: "talk" }), about("talk", { playing: true, clear: false }));
  assert.equal(d.b.mode, "wait"); assert.deepEqual(d.api.did.find((x) => x[0] === "over"), ["over", ["うん。"]]); assert.deepEqual(d.out.heard, ["a0", "night"]);
});

test("「黙って」 and a line with the word in it stay what they were", async () => {
  const d = up(desk()); await sleep(5); d.b.mode = "talk";
  await d.b.heard(send("黙って。", { intent: "stop" }), about("talk")); assert.equal(d.b.mode, "talk"); assert.deepEqual(d.api.did.at(-1)[0], "chat");
});

test("she said 「おやすみ」 herself just before; but not when it is our own clip", async () => {
  const d = up(desk()); await sleep(5); d.b.mode = "talk";
  await d.b.heard({ action: "drop", reason: "echo", text: "おやすみ。" }, about("talk", { playing: true })); assert.equal(d.b.mode, "talk");
  await d.b.heard({ action: "drop", reason: "echo", text: "おやすみ。" }, about("talk")); assert.equal(d.b.mode, "wait");
});

test("after the call while nothing is under way: answered, nothing woken", async () => {
  const d = up(desk()); await sleep(5);
  await d.b.heard({ action: "send", call: true, text: "おやすみ。", ending: "done" }, about("wait"));
  await until(() => d.out.heard.includes("night")); assert.ok(!d.names().includes("summon")); assert.equal(d.b.mode, "wait");
});

test("while the server gets ready; and no clip made yet: the voice itself says it", async () => {
  const d = up(desk()); await sleep(5); d.api.view = async () => ({ name: "ルナ", vad: {}, clips: {} }); d.b.lines = {};
  d.api.summons = { state: "starting", say: [] }; d.b.server = "starting";
  await d.b.heard({ action: "send", call: true, text: "", ending: "call" }, about("wait")); assert.equal(d.b.face(), "waking");
  await d.b.heard(send("またね。"), about("talk")); assert.equal(d.b.face(), "waiting"); d.b.event({ type: "state", state: "ready" }); assert.ok(!d.names().includes("chat")); assert.deepEqual(d.log.view.said, ["はーい、またね。"]);
  d.b.mode = "talk"; await d.b.heard(send("またね。"), about("talk"));
  assert.deepEqual(d.api.did.find((x) => x[0] === "speak"), ["speak", { text: "はーい、またね。" }]); assert.equal(d.api.did.at(-1)[0], "rest");
});

test("the two times: what the server answers holds; an older server has none", async () => {
  const d = up(desk()); await sleep(5); assert.equal(d.b.times.idle_minutes, 5);
  d.api.times = async (v) => ({ follow_seconds: 45, idle_minutes: 5, ...v });
  await d.b.setTimes({ follow_seconds: 30 }); assert.equal(d.b.follow, 30); assert.equal(d.b.times.idle_minutes, 5); assert.deepEqual(d.b.times.limits.idle_minutes, [1, 30]);
  const o = desk(); o.b.event({ type: "link", up: true }); await sleep(5); assert.equal(o.b.times, null);
});
