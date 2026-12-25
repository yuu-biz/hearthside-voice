// The window: the sound, the brain, and what the panel shows. It has no network and no Node: everything outside goes
// through window.hearthside (src/main/preload.cjs).
import { Brain } from "../core/brain.mjs";
import { WORDS, wordOk } from "../core/finish.mjs";
import { Other } from "../core/other.mjs";
import { Player } from "../core/player.mjs";
import { height, thickness } from "../core/wave.mjs";
import { remote } from "../core/remote.mjs";
import { Sound, vad } from "./sound.mjs";
import { Full } from "./full.mjs";

const $ = (id) => document.getElementById(id), bridge = window.hearthside;
const FACES = { setup: "つなぐ準備", offline: "つながっていません", locked: "ロック中", muted: "聞いていません", nomic: "マイクが使えません", waiting: "待っています", busy: "GPU が空くのを待っています",
  waking: "準備しています", listening: "聞いています", hearing: "聞いています", thinking: "考えています", speaking: "話しています" };
const api = remote(bridge);
const start = await bridge.start();
const now = () => performance.now();

const other = new Other();  // what the PC itself plays, to tell a video from someone speaking
const sound = new Sound({ onPiece: (pcm, db) => { level = db; brain.ears.push(pcm, db); }, onPc: (pcm) => other.push(pcm, now()), onPcState: (w) => { other.clear(); bridge.tell("pcsound", w); }, onMic: (why) => { brain.broken(why); if (!why) sound.look(); }, onDevices: (d) => { devices = d; fill(); }, mic: start.mic, speaker: start.speaker });
const player = new Player({ now, load: async (url) => sound.decode(await api.clip(url)), start: (b, o) => sound.start(b, o) });
let asked = null;  // the question on the screen (「はい」 or 「やめる」): its answer(yes)
let level = -120, view = {}, devices = { mics: [], speakers: [], mic: {}, speaker: {} }, settings = false, look = start.mode === "full" ? "full" : "compact";
const pages = start.pages || [];  // the pages of the house the app may open in the browser (house.json): none, no button for them
const full = new Full({ api, page: (where) => bridge.page(where), pages, root: $("full"), keep: (url, name) => bridge.keepFile(url, name), answer: (id, askId, yes) => brain.answer(id, askId, yes) });

const brain = new Brain({ api, player, like: (pcm, ago) => other.judge(pcm, ago, now())?.alike ?? null, seen: start.seen, muted: start.muted, finish: start.finish, host: {
  changed: (v) => { view = v; draw(); full.follow(v); bridge.tell("face", { face: v.face, muted: v.muted, asks: v.news.filter((n) => n.state === "asking").length }); },
  mic: (on) => sound.listen(on),
  notice: (n) => bridge.tell("notice", n),
  count: (k) => bridge.tell("count", k),
  waited: (ms) => bridge.tell("waited", ms),
  seen: (ids) => bridge.tell("seen", ids),
  beep: () => sound.beep(),
} });
brain.setup = start.setup;

// ----- what the PC says -----

bridge.onEvent((e) => {
  if (e.type !== "pc") return brain.event(e);
  ({ lock: () => { turn(false); full.clear("ロック中は会話を出しません。"); return brain.lock(true); }, unlock: () => { brain.lock(false); full.load(false); }, sleep: () => brain.sleep(true), wake: () => brain.sleep(false), mute: () => setMute(e.on), open: () => brain.open(),
    settings: () => turn(true), setup: () => { turn(false); brain.setup = true; brain.quiet(); brain.sync(); $("token").focus(); } })[e.what]?.();
});

navigator.mediaDevices.addEventListener("devicechange", () => sound.look());

// ----- the panel -----

const put = (id, text) => { const e = $(id); e.hidden = !text; if (e.textContent !== text) e.textContent = text; };
const clock = new Intl.DateTimeFormat("ja-JP", { hour: "numeric", minute: "2-digit", second: "2-digit" });

function row(words, small, label, press) {
  const li = document.createElement("li"), d = document.createElement("div");
  d.append(words);
  if (small) { const s = document.createElement("small"); s.textContent = small; d.append(s); }
  li.append(d);
  if (label) { const b = document.createElement("button"); b.type = "button"; b.textContent = label; b.onclick = press; li.append(b); }
  return li;
}

// what an errand asks, on a PC that may answer it: はい／中止 here (as the owner's page has them)
function askRow(n) {
  const li = row(n.ask || n.text, "実行してよいですか？"), note = li.querySelector("small");
  for (const [yes, label] of [[true, "はい"], [false, "中止"]]) {
    const b = document.createElement("button"); b.type = "button"; b.textContent = label;
    b.onclick = async () => {
      li.querySelectorAll("button").forEach((x) => { x.disabled = true; });
      const r = await brain.answer(n.id, n.ask_id, yes);
      if (r.error) { note.textContent = r.error; li.querySelectorAll("button").forEach((x) => { x.disabled = false; }); }
      else note.textContent = yes ? "はい、と答えました。" : "中止しました。";
    };
    li.append(b);
  }
  return li;
}

let drawn = "";
function draw() {
  const v = view, f = v.face;
  document.body.dataset.face = f;
  if ($("face").textContent !== FACES[f]) $("face").textContent = FACES[f];
  const big = look === "full" && f !== "setup" && !settings;
  document.body.dataset.look = big ? "full" : "compact";
  $("setup").hidden = f !== "setup"; $("settings").hidden = !settings || f === "setup"; $("talk").hidden = f === "setup" || settings;  // full: only its hint, note and timers (panel.css), above the chat
  $("settings-foot").hidden = !settings || f === "setup";
  $("foot").hidden = f === "setup" || settings; $("gear").hidden = $("mode").hidden = f === "setup" || settings;
  // the × at the top closes the settings while they are open (2026-12-17: only 「戻る」 at their very end did), else hides the window
  const x = settings ? "設定を閉じる" : "しまう（動いたまま）";
  if ($("close").title !== x) { $("close").title = x; $("close").setAttribute("aria-label", x); }
  $("full").hidden = !big;
  if (full.on !== big) full.show(big);
  const empty = !v.heard && !v.said.length && !v.note;
  put("hint", { waiting: empty && v.name ? `「ねえ、${v.name}」と呼ぶと起きます。` : "",
    busy: `${v.blocked || ""}\n空いたら知らせます。それまで、することはありません。知らせが来たら、もう一度呼んでください。`, listening: empty ? "そのまま話してください。" : "", hearing: empty ? "そのまま話してください。" : "", muted: "マイクは閉じています。" + (v.loaded ? "5 分ほどは、戻ってくるとすぐに話せます。" : ""), locked: "ロックを外すと、また聞きます。",
    offline: (v.link || "サーバーにつないでいます") + "。つながると、ひとりでに戻ります。", nomic: v.mic, waking: "8〜15 秒ほどかかります。話していてもかまいません。" }[f] || "");
  put("heard", v.heard ? `「${v.heard}」` : "");
  put("note", v.note);
  const key = JSON.stringify([v.said, v.timers, v.news, v.answers]);
  if (key !== drawn) {
    drawn = key;
    $("said").hidden = !v.said.length;
    $("said").replaceChildren(...v.said.map((t) => { const p = document.createElement("p"); p.textContent = t; return p; }));
    $("timers").hidden = !v.timers.length;
    $("timers").replaceChildren(...v.timers.map((t) => row(`${t.label}のタイマー`, `${clock.format(t.due)} に鳴ります`, "やめる", () => brain.cancelTimer(t.id))));
    $("news").hidden = !v.news.length;
    $("news").replaceChildren(...v.news.map((n) => n.state === "asking" && v.answers && n.ask_id ? askRow(n) : n.state === "asking" ? row(n.ask || n.text, "返事は画面で", pages.includes("talk") ? "画面を開く" : "", () => bridge.page()) : row(n.text, [n.asked_of && `${n.asked_of}に頼んだこと`, n.summary].filter(Boolean).join("・"))));
    $("talk").scrollTop = 0;
  }
  $("mute").textContent = v.muted ? "マイクを戻す" : "マイクを止める";
  $("mute").setAttribute("aria-pressed", String(v.muted));
  $("stop").hidden = !["speaking", "thinking"].includes(f);
  $("open").hidden = !["waiting", "busy"].includes(f); $("open").textContent = f === "busy" ? "もう一度試す" : "話す"; $("giveup").hidden = f !== "busy";
  $("wrong").hidden = !v.talking; $("missed").hidden = f !== "waiting";
  line();
}

function setMute(on) { brain.mute(on); bridge.tell("muted", on); }
$("mute").onclick = () => setMute(!brain.muted);
$("stop").onclick = () => brain.stop();
$("open").onclick = () => brain.open();
$("wrong").onclick = () => brain.notCalled();
$("missed").onclick = () => brain.missed();
$("giveup").onclick = () => brain.unblock();
$("close").onclick = () => (settings ? turn(false) : bridge.hide());
// compact <-> full, kept on this PC (settings.json)
async function setLook(m) {
  look = (await bridge.mode(m)) || m;
  $("mode").setAttribute("aria-pressed", String(look === "full"));
  const label = look === "full" ? "小さくする（いつもの大きさ）" : "大きくする（会話とアクティビティ）";
  $("mode").setAttribute("aria-label", label); $("mode").title = label;
  draw();
}
$("mode").onclick = () => setLook(look === "full" ? "compact" : "full");
addEventListener("keydown", (e) => { if (e.key === "Escape") { if (settings) turn(false); else bridge.hide(); } });

$("url").value = start.url;
if (start.why) $("bad").textContent = start.why;
$("setup").onsubmit = async (ev) => {
  ev.preventDefault();
  $("save").disabled = true; $("bad").textContent = "";
  const r = await bridge.save({ url: $("url").value.trim(), token: $("token").value.trim() });
  $("save").disabled = false;
  if (r.error) { $("bad").textContent = r.error; return; }
  $("token").value = "";
  brain.setup = false; brain.sync();
};

// ----- the settings: what to hear with and speak through -----

function turn(on) {
  settings = on && !brain.setup;
  sound.probe(settings && !brain.locked);
  if (settings) { sound.look(); $("word-bad").textContent = ""; list(); times(); who(); records(""); presets(); }
  else answer(false);
  draw();
  if (settings) $("mic").focus();
}
function fill() {
  for (const [id, list, d] of [["mic", devices.mics, devices.mic], ["speaker", devices.speakers, devices.speaker]]) {
    const s = $(id), c = d.chosen, at = c && list.find((x) => x.id === c.id || x.label === c.label);
    s.replaceChildren(new Option("いつもの（Windows の既定）", ""), ...list.map((x) => new Option(x.label, x.id)), ...(d.missing ? [new Option(`${d.missing}（つながっていません）`, c.id)] : []));
    s.value = at ? at.id : c ? c.id : "";
  }
  const lost = [devices.mic.missing && `マイク「${devices.mic.missing}」`, devices.speaker.missing && `スピーカー「${devices.speaker.missing}」`].filter(Boolean).join("と、");
  put("apart", devices.apart && !lost ? "マイクとスピーカーが別々の機器です。{name}の声をマイクが拾って返事が途切れるときは、イヤホンか、両方が付いた機器にしてください。".replace("{name}", view.name || "読み上げ") : "");
  put("lost", lost ? `選んだ${lost}がつながっていないので、いつもので代わりをしています。差し直すと戻ります。` : "");
}
for (const id of ["mic", "speaker"]) {
  $(id).onchange = () => {
    const o = $(id).selectedOptions[0], c = o.value ? { id: o.value, label: o.text.replace(/（つながっていません）$/, "") } : null;
    bridge.tell(id, c); sound.choose(id, c);
  };
}
// the words that end the talk: kept on this PC
function list(words = brain.finish.list) {
  if (words !== brain.finish.list) { brain.finish.set(words); bridge.tell("finish", brain.finish.list); }
  $("words").replaceChildren(...words.map((w) => { const li = row(w, "", "消す", () => { list(words.filter((x) => x !== w)); $("word").focus(); }); li.querySelector("button").setAttribute("aria-label", `「${w}」を消す`); return li; }));
  $("first").hidden = words.join("\n") === WORDS.join("\n");
}
$("add").onsubmit = (ev) => {
  ev.preventDefault();
  const r = wordOk($("word").value, brain.finish.list, view.name);
  $("word-bad").textContent = r.error || "";
  if (r.word) { $("word").value = ""; list([...brain.finish.list, r.word]); }
};
$("first").onclick = () => list([...WORDS]);

// who to talk with: kept on the server (the list comes with its view)
function who(note) {
  const list = brain.characters;
  $("who-box").hidden = list.length < 2;
  $("who").replaceChildren(...list.map((x) => new Option(x.name, x.profile)));
  $("who").value = brain.profile;
  if (note != null) $("who-note").textContent = note;
}
$("who").onchange = async () => {
  try { await brain.setCharacter($("who").value); who("変えました。次の返事から、その人になります。"); full.load(false); } catch (e) { who("変えられませんでした：" + e.message); }
};
brain.changedChoice = () => { who(); answer(false); if (settings) records(""); full.load(false); };  // the chat is the one talked with now's (the activity stays the same)

// the record of the conversation with the one talked with now: put aside after a yes (never deleted), and brought back
const when = new Intl.DateTimeFormat("ja-JP", { month: "numeric", day: "numeric", hour: "numeric", minute: "2-digit" });
function answer(yes) { const a = asked; asked = null; $("ask").hidden = true; a?.(yes); }
function ask(text, yes) {
  answer(false);
  $("ask-q").textContent = text; $("ask-yes").textContent = yes; $("ask").hidden = false; $("ask-no").focus();
  return new Promise((r) => { asked = r; });
}
$("ask-yes").onclick = () => answer(true);
$("ask-no").onclick = () => answer(false);
const keptText = (x) => `${Number.isFinite(x.t) ? when.format(x.t * 1000) : "前"}に保管した記録（${x.turns || 0} 往復）`;
async function records(note) {
  $("record-box").hidden = !brain.profile;  // an older server says nobody's name: it has no such paths
  if (note != null) $("record-note").textContent = note;
  if (!brain.profile) return;
  let kept = [];
  try { kept = (await api.kept()).kept || []; } catch { kept = []; }
  $("kept").replaceChildren(...kept.slice(0, 5).map((x) => {
    const li = document.createElement("li"), s = document.createElement("span"), b = document.createElement("button");
    s.textContent = keptText(x); b.type = "button"; b.textContent = "戻す";
    b.onclick = async () => {
      const name = view.name || "キャラクター";
      if (!await ask(`${name}との会話を、${keptText(x)}に戻しますか？ いまの記録は、代わりに保管されます。`, "はい、戻す")) return;
      try { await api.restore(x.id, brain.profile); records("戻しました。"); full.load(false); } catch (e) { records("戻せませんでした：" + e.message); }
    };
    li.append(s, b);
    return li;
  }));
}
$("clear").onclick = async () => {
  const name = view.name || "キャラクター";
  if (!await ask(`${name}との会話の記録をリセットしますか？ 画面の会話が消え、${name}は新しく話し始めます。キャラクターの設定と依頼は消えません。前の記録は保管され、あとで戻せます。`, "はい、リセットする")) return;
  try {
    const r = await api.clearRecord(brain.profile);
    records(r.kept ? "リセットしました。前の記録は保管しました。" : "記録はもともと空でした。");
    full.load(false);
  } catch (e) { records("リセットできませんでした：" + e.message); }
};

// the two times: kept on the server
const CHOICES = { follow_seconds: [15, 30, 45, 60, 120, 180, 300], idle_minutes: [1, 3, 5, 10, 15, 30] };
const said = { follow_seconds: (s) => s % 60 ? `${s} 秒` : `${s / 60} 分`, idle_minutes: (m) => `${m} 分` };
function times(note = "5 分より長くしても、終わりの言葉と「マイクを止める」のあとは、長くて 5 分で空けます。") {
  const t = brain.times;
  $("times").hidden = !t;
  if (!t) return;
  $("react-row").hidden = $("react-note").hidden = typeof t.reactions !== "boolean";  // an older server has no switch
  $("react").checked = !!t.reactions;
  $("times-note").textContent = note;
  for (const s of document.querySelectorAll("[data-time]")) {
    const k = s.dataset.time, [lo, hi] = t.limits[k];
    s.replaceChildren(...[...new Set([...CHOICES[k], t[k]])].filter((x) => x >= lo && x <= hi).sort((a, b) => a - b).map((x) => new Option(said[k](x), x)));
    s.value = t[k];
  }
}
// the presets of the parts (GET /api/v1/parts): shown when the house has some to choose; an older server has none
async function presets(note = "") {
  let p = null;
  try { p = await api.parts(); } catch { p = null; }
  const names = Object.keys(p?.presets || {});
  $("parts-row").hidden = names.length < 2;
  if (names.length < 2) return;
  const order = ["home", ...names.filter((n) => n !== "home").sort()].filter((n) => names.includes(n));
  $("preset").replaceChildren(...[...(p.preset ? [] : [new Option("（役ごとに替えたもの）", "")]), ...order.map((n) => new Option(n === "home" ? "いつもの" : n, n))]);
  $("preset").value = p.preset || "";
  $("parts-note").textContent = note || p.note || "";
}
$("preset").onchange = async () => {
  if (!$("preset").value) return;
  try { const p = await api.useParts({ preset: $("preset").value }); presets(p.note || "切り替えました（音声合成と LLM は次の返事から、音声認識は次に話したときから）"); }
  catch (e) { presets("替えられませんでした：" + e.message); }
};
for (const s of document.querySelectorAll("[data-time]")) {
  s.onchange = async () => {
    try { await brain.setTimes({ [s.dataset.time]: +s.value }); times(); } catch (e) { times("変えられませんでした：" + e.message); }
  };
}
$("react").onchange = async () => {
  try { await brain.setTimes({ reactions: $("react").checked }); times(); } catch (e) { times("変えられませんでした：" + e.message); }
};
$("try").onclick = () => sound.chime();
$("gear").onclick = () => turn(true);
$("back").onclick = () => turn(false);
$("login").checked = !!start.login; $("login-row").hidden = start.login == null;
$("login").onchange = () => bridge.tell("login", $("login").checked);
$("version").textContent = `hearthside ${start.version}`;
// light or dark and the colours: kept on this PC (settings.json), shown at once
function setTheme(v) {
  const d = document.documentElement;
  d.dataset.theme = v.theme; d.dataset.palette = v.palette;
  $("theme").value = v.theme; $("palette").value = v.palette;
}
setTheme(start.look || { theme: "system", palette: "midori" });
for (const id of ["theme", "palette"]) {
  $(id).onchange = () => { const v = { theme: $("theme").value, palette: $("palette").value }; setTheme(v); bridge.tell("look", v); };
}

// ----- the line: flat while waiting, moving with the voice -----

const cv = $("line"), g = cv.getContext("2d"), wave = new Array(48).fill(0);
let weight = 1.5;
const still = matchMedia("(prefers-reduced-motion: reduce)");
function line() {
  if (document.hidden) return;
  const w = cv.clientWidth, h = cv.clientHeight, r = devicePixelRatio;
  if (cv.width !== Math.round(w * r)) { cv.width = Math.round(w * r); cv.height = Math.round(h * r); }
  g.setTransform(r, 0, 0, r, 0, 0); g.clearRect(0, 0, w, h);
  const inner = w - 36, mid = h / 2, step = inner / (wave.length - 1), f = view.face;
  g.strokeStyle = getComputedStyle(cv).color; g.lineWidth = weight; g.lineCap = "round";
  if (["muted", "offline", "nomic", "busy"].includes(f)) g.setLineDash([1, 5]); else g.setLineDash([]);
  g.beginPath();
  wave.forEach((a, i) => { const x = 18 + i * step, y = mid + (i % 2 ? 1 : -1) * a * (h / 2 - 3); if (i) g.lineTo(x, y); else g.moveTo(x, y); });
  g.stroke();
}
setInterval(() => {
  if (document.hidden) return;
  if (settings) { $("level").style.transform = `scaleX(${sound.stream ? Math.max(0, Math.min(1, (level + 60) / 60)).toFixed(3) : 0})`; $("level").dataset.low = level < -50; }
  const a = height(view.face, level, now());
  if (still.matches) { wave.fill(0); weight = thickness(view.face, level); } else { wave.push(a); wave.shift(); weight = 1.5; }
  line();
}, 80);
setInterval(() => brain.tick(), 1000);

window.app = { brain, sound, player, full, other };  // for the tests and the console
setLook(look);
sound.look();
brain.sync();
if (start.locked) brain.lock(true);
bridge.tell("up");
vad().then((f) => { brain.ears.vad = f; window.app.vad = !!f; });
