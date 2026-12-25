import test from "node:test";
import assert from "node:assert/strict";
import { activity, askedLabel, files, flow, oldest, settled, sizeText } from "../src/core/chat.mjs";

const day = (t) => (t < 200000 ? "1 日目" : "2 日目");

test("the chat: lines in order, the errands where they were asked and where they ended", () => {
  const turns = [  // oldest first, as the view turns the server's newest-first list round
    { turn: 1, t: 100, user: "桜の見ごろ、調べておいて。", reply: "調べてくるね。", voice: true },
    { turn: 2, t: 500, user: "", hidden: true, reply: "そうだ、桜の見ごろ、終わったよ。" },
    { reset: 900 },
    { turn: 3, t: 250000, user: "今何時？", reply: "今は午後9時だよ。", fixed: true },
  ];
  const errands = [{ id: "a", text: "桜の見ごろを調べる", state: "done", label: "終わった", created: 101, updated: 400, finished: 400, summary: "来週が見ごろ。" },
    { id: "b", text: "切手を買う", state: "cancelled", label: "取りやめ", created: 600, updated: 700, finished: 700 },
    { id: "old", text: "前のこと", state: "done", created: 10, finished: 20 }];
  const got = flow(turns, errands, { day, since: 50 });
  assert.deepEqual(got.map((i) => i.kind), ["day", "me", "her", "asked", "result", "her", "asked", "reset", "day", "me", "her"]);
  assert.equal(got[3].errand.id, "a");
  assert.equal(got[5].news, true);
  assert.equal(got.at(-1).fixed, true);
  assert.ok(!got.some((i) => i.errand?.id === "old"), "older than the lines read: only in the list");
  assert.ok(!got.some((i) => i.kind === "result" && i.errand.id === "b"), "called off: no result in the chat");
});

test("a reply stopped while read is still shown; a line taken back is not there to show", () => {
  const got = flow([{ turn: 1, t: 1, user: "長い話して", reply: null, cut: true }], [], { day });
  assert.deepEqual(got.map((i) => i.kind), ["day", "me", "her"]);
  assert.equal(got[2].cut, true);
});

test("the activity: what waits for an answer first, then what is under way, then the newest finished", () => {
  const list = activity([{ id: "1", state: "done", updated: 5 }, { id: "2", state: "asking", updated: 1 }, { id: "3", state: "running", updated: 2 }, { id: "4", state: "done", updated: 9 }, { id: "5", state: "cancelled", updated: 10 }]);
  assert.deepEqual(list.map((e) => e.id), ["2", "3", "4", "1", "5"]);
  assert.equal(oldest([{ t: 5 }, { reset: 3 }, { t: 9 }]), 3);
  assert.equal(oldest([]), null);
});

test("what was shown as it was said is dropped once the record has it (shown twice, the second without a time)", () => {
  const turns = [{ turn: 9, t: 2, user: "そういえばルナちゃんはカレーって好き", reply: "カレー、わたしも大好きだよ。スパイスが効いたのもいいし。" }, { turn: 8, t: 1, user: "了解", reply: "うん、任せてね。" }];
  assert.equal(settled(turns, { heard: "そういえばルナちゃんはカレーって好き", said: "カレー、わたしも大好きだよ。スパイスが効いたのもいいし。" }), true);
  assert.equal(settled(turns, { heard: "そういえば ルナちゃんはカレーって好き", said: "カレー、わたしも大好きだよ。" }), true);  // spaces, the reply read in part
  assert.equal(settled([{ turn: 10, t: 3, user: "（頼みごとの知らせ: カレー屋さんを探す）", hidden: true, reply: "そうだ、頼まれてた「カレー屋さんを探す」、終わったよ。" }, ...turns],
    { heard: "", said: "そうだ、頼まれてた「カレー屋さんを探す」、終わったよ。" }), true);  // a news read out has no line
  assert.equal(settled(turns, { heard: "ルマちゃんはどんな味が好き", said: "" }), false);  // not written yet: still shown
  assert.equal(settled(turns, { heard: "了解", said: "ちがう返事" }), false);
  assert.equal(settled(turns, null), true);
});

// An errand shows in the chat of who was asked and of who told of it (0.3.9: asked of Luna, the chat with Mio showed Luna's 「頼んだ」「終わった」)
test("after a change of who is talked with: an errand in the chat it was asked in, its news in the chat it was told in", () => {
  const errands = [
    { id: "L", text: "京都の宿を調べる", state: "done", label: "終わった", created: 101, finished: 400, told: true, told_at: 500, told_by: "mio", origin: { character: "luna" }, asked_of: "ルナ", told_name: "ミオ" },
    { id: "H", text: "川を調べる", state: "running", label: "進行中", created: 610, origin: { character: "mio" }, asked_of: "ミオ" },
    { id: "S", text: "海を調べる", state: "done", label: "終わった", created: 120, finished: 130, told: true, told_at: 140, told_by: "luna", origin: { character: "luna" }, asked_of: "ルナ" },
    { id: "?", text: "どこかで頼んだ", state: "done", label: "終わった", created: 150, finished: 160, told: true, told_at: 170, told_by: "luna", origin: { character: null } },
    { id: "W", text: "山を調べる", state: "written", label: "書き留めた", created: 700, origin: { character: "luna" }, asked_of: "ルナ" },
  ];
  const luna = [{ turn: 1, t: 100, user: "京都の宿、調べておいて。", reply: "調べてくるね。" }, { turn: 2, t: 650, user: "山も。", reply: "うん。" }];
  const mio = [{ turn: 1, t: 499, user: "", hidden: true, reply: "ルナに頼んでた「京都の宿を調べる」、終わったって。" }, { turn: 2, t: 600, user: "川も調べて。", reply: "まかせて！" }];
  const shown = (turns, me) => flow(turns, errands, { day, since: 0, me }).filter((i) => i.errand).map((i) => [i.kind, i.errand.id, i.from ?? ""]);
  // Luna's chat: what was asked of her, its state the newest; no news Mio told; what is not known to be anyone's is in the list only
  assert.deepEqual(shown(luna, "luna"), [["asked", "L", ""], ["asked", "S", ""], ["result", "S", ""], ["result", "?", ""], ["asked", "W", ""]]);
  // Mio's chat: none of Luna's 「頼んだ」; the news she told, with whose it was; her own
  assert.deepEqual(shown(mio, "mio"), [["result", "L", "ルナ"], ["asked", "H", ""]]);
  assert.equal(askedLabel(errands[0]), "終わった");  // Luna's 「頼んだ」 is 「終わった」 now
  assert.equal(askedLabel(errands[4]), "頼んだ");
  assert.equal(askedLabel(errands[1]), "進行中");
  // the activity is the same list whoever is talked with
  assert.deepEqual(activity(errands).map((e) => e.id), ["H", "W", "?", "S", "L"]);
  // an older server (no `character` in its record): one chat, as before
  assert.deepEqual(flow(luna, errands, { day, since: 0 }).filter((i) => i.errand).length, 8);
});

test("an errand's files: pictures for the images, a size in words, nothing broken shown", () => {
  const e = { files: [{ n: 1, name: "a.png", type: "image/png", size: 2048, url: "errands/e1/files/1" }, { n: 2, name: "b.pdf", type: "application/pdf", size: 3 << 20, url: "errands/e1/files/2" },
    { n: 3, name: "c.txt", type: "text/plain", size: 12 }, null, { name: "d", url: 5 }] };
  assert.deepEqual(files(e).map((f) => [f.name, f.picture, f.size]), [["a.png", true, "2 KB"], ["b.pdf", false, "3.0 MB"]]);
  assert.deepEqual(files({}), []);
  assert.deepEqual(files({ files: "x" }), []);
  assert.equal(sizeText(12), "12 B");
  assert.equal(sizeText(undefined), "");
});
