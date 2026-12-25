// 4 層（docs/testing.md）: 画面を起こして押す試験。本物の Electron（Linux、仮の画面 xvfb）で PC アプリを起こし、偽のサーバー（この
// ファイルの中、127.0.0.1 の空いた番号）につなぎ、設定の面の操作を 1 つずつ押す。橋（preload）と画面の間の抜け、押したことがサーバーと
// この PC の設定に届くか、を見る。GPU もモデルも使わない。Windows の実機でしか分からない物は見ない。
//
//   xvfb-run -a node test/screen/screen.mjs          ELECTRON=<electron の実行ファイル>（無ければ node_modules/electron の物）
//
// 通れば 0、外れがあれば 1。外れは全部数えてから終わる。
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url)), APP = join(HERE, "..", ".."), require = createRequire(import.meta.url);
const { _electron } = require("playwright-core");
const ELECTRON = process.env.ELECTRON || join(APP, "node_modules", "electron", "dist", "electron");
if (!existsSync(ELECTRON)) { console.error(`no Electron at ${ELECTRON} (ELECTRON=... or: node node_modules/electron/install.js)`); process.exit(2); }
const TOKEN = "screen-test-token-0123456789";  // made up
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const bad = [];
const check = (name, ok, more = "") => { if (!ok) bad.push(name); console.log(ok ? "ok  " : "NG  ", name, ok ? "" : more); };
const until = async (what, f, ms = 15000) => { const t = Date.now(); for (;;) { let v; try { v = await f(); } catch { /* not yet */ } if (v) return true; if (Date.now() - t > ms) { console.log("     (waited in vain: " + what + ")"); return false; } await sleep(50); } };

// ----- the server, made up: the routes the screen asks for (contract/hearthside-api-v1.json), and what was asked of it -----
// an errand done with two files (hearthside 0.4.9): a picture, drawn in the activity, and a text, only saved
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64"), TEXT = "作ったまとめ\n";  // a 1x1 picture (public-check: not-secret)
const ERRAND = { id: "e1.ab", text: "絵を描いて", state: "done", label: "できた", created: 1797340000, updated: 1797340100, summary: "描いたよ。", result: "",
  files: [{ n: 1, name: "絵.png", type: "image/png", size: PNG.length, url: "errands/e1.ab/files/1" }, { n: 2, name: "まとめ.txt", type: "text/plain", size: Buffer.byteLength(TEXT), url: "errands/e1.ab/files/2" }] };
// an errand that asks (T3): this PC's token has the mark (GET /device answers: true), so はい／中止 are in the activity
const ASKING = { id: "e2.cd", text: "メールを送って", state: "asking", label: "確かめ待ち", created: 1797340200, updated: 1797340300, summary: "", result: "下書き",
  ask: { id: "a1b2c3d4", text: "下書きのメールを送る", note: "はいを押したときだけ進む" }, files: [] };
const state = { profile: "luna", follow_seconds: 45, idle_minutes: 5, reactions: true, kept: [], preset: "home" };
const PARTS = () => ({ parts: [], use: {}, chosen: { tts: state.preset === "game" ? "far-voice" : "voice" }, presets: { home: {}, game: { tts: ["far-voice"] } }, preset: state.preset, down: [], note: state.preset === "game" ? "部品を替えました: tts → far-voice" : "" });
const asked = [], unknown = [];
const server = createServer((q, r) => {
  const path = new URL(q.url, "http://x").pathname.replace(/^\/api\/v1/, ""), key = `${q.method} ${path}`;
  let body = "";
  q.on("data", (c) => { body += c; });
  q.on("end", () => {
    const isJson = /json/.test(q.headers["content-type"] || "");  // a recording (POST /device/wake) is audio, not JSON
    asked.push({ key, auth: q.headers.authorization, body: body && isJson ? JSON.parse(body) : null });
    const json = (v, status = 200) => { r.writeHead(status, { "Content-Type": "application/json" }); r.end(JSON.stringify(v)); };
    if (q.headers.authorization !== "Bearer " + TOKEN) return json({ error: { code: "unauthorized", message: "no" } }, 401);
    const names = { luna: "ルナ", hotaru: "ほたる" };
    if (key === "GET /device") return json({ name: names[state.profile], names: [names[state.profile]], state: "stopped", vad: {}, gaps_ms: {}, answers: true, follow_seconds: state.follow_seconds, idle_minutes: state.idle_minutes, reactions: state.reactions,
      limits: { follow_seconds: [10, 300], idle_minutes: [1, 30] }, profile: state.profile, characters: [{ name: "ルナ", profile: "luna" }, { name: "ほたる", profile: "hotaru" }], clips: {} });
    if (key === "GET /events") { r.writeHead(200, { "Content-Type": "text/event-stream" }); r.write('data: {"type":"state","state":"stopped"}\n\n'); const t = setInterval(() => r.write(":\n\n"), 5000); q.on("close", () => clearInterval(t)); return; }
    if (key === "PUT /settings") { Object.assign(state, JSON.parse(body)); return json({ follow_seconds: state.follow_seconds, idle_minutes: state.idle_minutes, reactions: state.reactions }); }
    if (key === "GET /parts") return json(PARTS());
    if (key === "PUT /parts/use") { state.preset = JSON.parse(body).preset; return json(PARTS()); }
    if (key === "PUT /character") { state.profile = JSON.parse(body).profile; return json({ ok: true, profile: state.profile }); }
    if (key === "POST /device/rest") return json({ ok: true });
    if (key === "POST /device/wake") return json({ wake: false, rest: "", ending: "" });  // the made-up microphone beeps now and then
    if (key === "POST /device/summon") return json({ state: "ready", say: [], answer: null, message: null });
    if (key === "GET /memory/record") return json({ turns: [], errands: [state.answered ? { ...ASKING, state: "written", label: "待ち" } : ASKING, ERRAND] });
    if (key === "POST /errands/e2.cd/answer") { state.answered = JSON.parse(body); return json({ id: ASKING.id, state: "written", text: ASKING.text }); }
    if (key === "GET /errands/e1.ab/files/1") { r.writeHead(200, { "Content-Type": "image/png", "X-Content-Type-Options": "nosniff" }); return r.end(PNG); }
    if (key === "GET /errands/e1.ab/files/2") { r.writeHead(200, { "Content-Type": "text/plain; charset=utf-8" }); return r.end(TEXT); }
    if (key === "GET /memory/kept") return json({ character: state.profile, profile: state.profile, name: names[state.profile], kept: state.kept });
    if (key === "POST /memory/record/clear") { const id = "20261220-23100" + state.kept.length; state.kept.unshift({ id, t: 1797340000, turns: 3, first: null, last: null, summary: false }); return json({ character: state.profile, profile: state.profile, kept: id }); }
    const back = key.match(/^POST \/memory\/kept\/([\w-]+)\/restore$/);
    if (back) { state.kept = state.kept.filter((x) => x.id !== back[1]); return json({ character: state.profile, profile: state.profile, restored: back[1], kept: null }); }
    unknown.push(key);
    return json({ error: { code: "not_found", message: key } }, 404);
  });
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
const URL_ = `http://127.0.0.1:${server.address().port}`;

// ----- the app -----
const data = mkdtempSync(join(tmpdir(), "hearthside-screen-"));
const { WAYLAND_DISPLAY: _, ...ENV } = process.env;  // the picture is xvfb's (X), whatever the desktop this is run from has
const launch = () => _electron.launch({ executablePath: ELECTRON, args: [APP, "--no-sandbox", "--disable-gpu", "--ozone-platform=x11", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  env: { ...ENV, ELECTRON_RUN_AS_NODE: "", DBUS_SESSION_BUS_ADDRESS: "unix:path=/nonexistent"  /* no keyring to ask: a CI machine has none */, COMPANION_TEST: "1", COMPANION_PLAIN: "1", COMPANION_DATA: data } });
const kept = () => JSON.parse(readFileSync(join(data, "settings.json"), "utf8"));
const logText = () => readFileSync(join(data, "hearthside.log"), "utf8");
let app, page;
try {
  app = await launch(); page = await app.firstWindow();
  const errors = []; page.on("pageerror", (e) => errors.push(String(e)));
  const face = () => page.evaluate(() => document.body.dataset.face);
  const shows = (f, ms) => until("face " + f, async () => (await face()) === f, ms);
  const shown = (sel) => page.evaluate((s) => !document.querySelector(s).hidden, sel);
  const text = (sel) => page.evaluate((s) => document.querySelector(s).textContent, sel);
  const value = (sel) => page.evaluate((s) => document.querySelector(s).value, sel);
  const noDialog = () => errors.length === 0;

  // ----- the first start: the setup -----
  check("はじめは「つなぐ準備」", await shows("setup"));
  check("橋が窓に出ている（preload）", await page.evaluate(() => Object.keys(window.hearthside || {}).sort().join()) === "call,cancel,hide,keepFile,mode,onEvent,onStream,page,save,start,stream,tell");
  check("窓に Node が出ていない（require も process も無い）", await page.evaluate(() => typeof require === "undefined" && typeof process === "undefined"));
  await page.evaluate(() => { document.querySelector("details").open = true; });
  await page.fill("#url", "http://192.168.0.5:8190"); await page.fill("#token", TOKEN); await page.click("#save");
  check("外部の URL は断る", await until("bad", async () => /tailnet|https|URL/.test(await text("#bad"))) && (await face()) === "setup", await text("#bad"));
  await page.fill("#url", URL_); await page.fill("#token", "short"); await page.click("#save");
  check("トークンの形が違えば断る", await until("bad", async () => /形/.test(await text("#bad"))));
  await page.fill("#token", "wrong-token-0123456789"); await page.click("#save"); 
  check("違うトークンは断られる（サーバーの 401）", await until("bad", async () => /トークンが違います/.test(await text("#bad")), 60000), await text("#bad"));
  await page.fill("#token", TOKEN); await page.click("#save");
  check("正しいトークンでつながる", await until("left setup", async () => (await face()) !== "setup"));
  check("つながったあと、トークンの欄は空", (await value("#token")) === "");
  console.log("     (face:", await face(), ")");
  check("つながって、見張りの線（events）が張られた", await until("events", () => asked.some((a) => a.key === "GET /events" && a.auth === "Bearer " + TOKEN)));
  await until("name", async () => /ルナ/.test(await text("#hint")) || (await face()) !== "offline", 5000);
  const sealed = kept();
  check("トークンは平文では settings.json に入らない", !JSON.stringify(sealed).includes(TOKEN) && !!sealed.secret && sealed.url === URL_, JSON.stringify(Object.keys(sealed)));

  // ----- the PC's own sound, to tell a video from someone speaking (here from the sound server, where the machine has one; Windows gives it itself) -----
  check("PC の再生音の口が開くか、開けないわけが記録に残る", await until("pc-sound", () => /pc-sound/.test(logText())));
  const pcOn = await page.evaluate(() => window.app.sound.pcSaid) === "on";
  if (pcOn) check("PC の再生音が届き、マイクの声と比べられる", await until("pieces", () => page.evaluate(() => window.app.other.n > 100)));
  else console.log("     (no sound of the PC here:", await page.evaluate(() => window.app.sound.pcSaid), ")");
  check("PC の再生音のために窓の映像を撮り続けない", await page.evaluate(() => !window.app.sound.pc || window.app.sound.pc.track.kind === "audio"));

  // ----- the settings: one control at a time -----
  await page.click("#gear");
  check("歯車で設定の面が開く", await until("settings", () => shown("#settings")));
  check("設定の間、話す面は隠れる", !(await shown("#talk")));
  check("バージョンが出る", /hearthside 0\.\d+\.\d+/.test(await text("#version")), await text("#version"));
  check("Windows の自動起動の行は Windows 以外では出ない", !(await shown("#login-row")));
  await until("devices", async () => (await page.evaluate(() => document.querySelectorAll("#mic option").length)) > 0, 8000);
  const mics = await page.evaluate(() => [...document.querySelectorAll("#mic option")].map((o) => o.value));
  check("マイクの選び（いつもの＋機器）", mics.length >= 1 && mics[0] === "", JSON.stringify(mics));
  if (mics.length > 1) {
    await page.selectOption("#mic", mics[1]);
    check("マイクを選ぶと、この PC に残る", await until("mic kept", () => kept().mic?.id === mics[1]), JSON.stringify(kept().mic));
    await page.selectOption("#mic", "");
    check("「いつもの」に戻すと残りが消える", await until("mic unset", () => !kept().mic));
  } else check("マイクの選び（機器が無い仮の画面では「いつもの」だけ）", true);
  const outs = await page.evaluate(() => [...document.querySelectorAll("#speaker option")].map((o) => o.value));
  if (outs.length > 1) { await page.selectOption("#speaker", outs[1]); check("スピーカーを選ぶと、この PC に残る", await until("speaker kept", () => kept().speaker?.id === outs[1])); await page.selectOption("#speaker", ""); }
  else check("スピーカーの選び（仮の画面では「いつもの」だけ）", outs[0] === "");
  await page.click("#try"); await sleep(300);
  check("「鳴らす」を押しても画面が壊れない", noDialog() && (await shown("#settings")), errors.join("; "));
  check("話し相手の選びが出る（2 人）", await shown("#who-box") && (await page.evaluate(() => document.querySelectorAll("#who option").length)) === 2);
  await page.selectOption("#who", "hotaru");
  check("話し相手を替えると、サーバーに PUT /character が届く", await until("character", () => asked.some((a) => a.key === "PUT /character" && a.body.profile === "hotaru")));
  check("替えたあと、見え方の知らせが出る", await until("who note", async () => /変えました/.test(await text("#who-note"))));
  check("替えたあと、サーバーの答え（ほたる）で読み直す", await until("reload", () => asked.filter((a) => a.key === "GET /device").length >= 2));
  // the record of the conversation: put aside only after a yes, and brought back
  check("会話の記録の欄が出る", await shown("#record-box") && !(await shown("#ask")));
  await page.click("#clear");
  check("リセットを押すと、確かめ（話し相手の名前つき）が出て、まだ何も送らない", await until("ask", () => shown("#ask")) && /ほたる/.test(await text("#ask-q")) && !asked.some((a) => a.key === "POST /memory/record/clear"));
  await page.click("#ask-no");
  check("「やめる」で確かめが閉じ、何も送らない", await until("ask closed", async () => !(await shown("#ask"))) && !asked.some((a) => a.key === "POST /memory/record/clear"));
  await page.click("#clear"); await page.click("#ask-yes");
  check("「はい」で、今の話し相手（hotaru）の記録のリセットが届く", await until("clear", () => asked.some((a) => a.key === "POST /memory/record/clear" && a.body.profile === "hotaru")));
  check("リセットのあと、知らせと控えの一覧（戻す）が出る", await until("kept", async () => /リセットしました/.test(await text("#record-note")) && (await page.evaluate(() => document.querySelectorAll("#kept li button").length)) === 1));
  await page.click("#kept li button");
  check("「戻す」も確かめを出す", await until("ask restore", () => shown("#ask")) && /戻しますか/.test(await text("#ask-q")) && !asked.some((a) => /\/restore$/.test(a.key)));
  await page.click("#ask-yes");
  check("「はい」で、控えを戻す頼みが届く", await until("restore", () => asked.some((a) => a.key === "POST /memory/kept/20261220-231000/restore" && a.body.profile === "hotaru")));
  check("戻したあと、一覧から消える", await until("restored", async () => /戻しました/.test(await text("#record-note")) && (await page.evaluate(() => document.querySelectorAll("#kept li").length)) === 0));
  await page.selectOption("#follow", "60");
  check("待ち受けに戻るまで: PUT /settings に follow_seconds 60 が届く", await until("follow", () => asked.some((a) => a.key === "PUT /settings" && a.body.follow_seconds === 60)));
  await page.selectOption("#idle", "10");
  check("GPU を空けるまで: PUT /settings に idle_minutes 10 が届く", await until("idle", () => asked.some((a) => a.key === "PUT /settings" && a.body.idle_minutes === 10)));
  check("選んだ値が画面に残る", (await value("#follow")) === "60" && (await value("#idle")) === "10");
  await page.uncheck("#react");
  check("相づちを切ると、PUT /settings に reactions false が届く", await until("react", () => asked.some((a) => a.key === "PUT /settings" && a.body.reactions === false)));
  check("相づちの切り替えが画面に残る", !(await page.isChecked("#react")));
  check("部品の組み合わせ: サーバーにプリセットがあれば、設定に「いつもの」とその名前が出る", await until("presets", async () => (await shown("#parts-row"))
    && (await page.evaluate(() => [...document.querySelectorAll("#preset option")].map((o) => o.textContent).join(","))) === "いつもの,game"));
  await page.selectOption("#preset", "game");
  check("プリセットを選ぶと、PUT /parts/use にその名前が届き、替わったことが出る", await until("preset", async () => asked.some((a) => a.key === "PUT /parts/use" && a.body.preset === "game")
    && /far-voice/.test(await text("#parts-note"))));
  check("トレイにも「部品の組み合わせ」が出て、使っているものに印が付く", await until("tray presets", async () => {
    const items = await app.evaluate(() => globalThis.test.menuItems().map((x) => ({ label: x.label, sub: (x.submenu || []).map((y) => [y.label, y.checked]) })));
    return JSON.stringify(items.find((x) => x.label === "部品の組み合わせ")?.sub) === JSON.stringify([["いつもの", false], ["game", true]]);
  }));
  // the words that end the talk
  const before = await page.evaluate(() => document.querySelectorAll("#words li").length);
  await page.fill("#word", "うん"); await page.click("#add button");
  check("ふつうの言葉は足せない", /足せません/.test(await text("#word-bad")));
  await page.fill("#word", "ごきげんよう"); await page.click("#add button");
  check("終わりの言葉を足せる（この PC に残る）", await until("word", () => kept().finish?.includes("ごきげんよう")) && (await page.evaluate(() => document.querySelectorAll("#words li").length)) === before + 1);
  check("足したあと、「既定の言葉に戻す」が出る", await shown("#first"));
  await page.click('#words li:has-text("ごきげんよう") button');
  check("終わりの言葉を消せる", await until("word gone", async () => !(kept().finish || []).includes("ごきげんよう")) && (await page.evaluate(() => document.querySelectorAll("#words li").length)) === before);
  await page.fill("#word", "ごきげんよう"); await page.click("#add button");
  await page.click("#first");
  check("「既定の言葉に戻す」で元に戻る", await until("first", async () => !(kept().finish || []).includes("ごきげんよう")) && !(await shown("#first")));
  await page.selectOption("#theme", "dark"); await page.selectOption("#palette", "sakura");
  check("見た目（明るさと色）が画面に出て、この PC に残る", await until("look", () => kept().look?.theme === "dark" && kept().look?.palette === "sakura") && (await page.evaluate(() => document.documentElement.dataset.theme + "/" + document.documentElement.dataset.palette)) === "dark/sakura");
  await page.click("#back");
  check("「戻る」で設定を閉じる", await until("closed", async () => !(await shown("#settings"))) && (await shown("#talk")));
  await page.click("#gear"); await page.keyboard.press("Escape");
  check("Esc で設定を閉じる（窓はしまわない）", await until("closed", async () => !(await shown("#settings"))) && (await app.evaluate(() => globalThis.test.win.isVisible())));

  // ----- the footer, the window's size, the tray's menu -----
  await page.click("#mute");
  check("「マイクを止める」: 画面とこの PC の設定に出る", await until("muted", () => kept().muted === true) && (await page.getAttribute("#mute", "aria-pressed")) === "true");
  await page.click("#mute");
  check("もう一度押すと戻る", await until("unmuted", () => kept().muted === false));
  check("もう一度押したあと、待ち受けに戻る", await shows("waiting", 20000), await face());
  check("待っている間は「呼んだのに起きなかった」だけが出て、「今のは呼んでない」は話している間だけ", (await shown("#missed")) && !(await shown("#wrong")));
  await page.click("#missed");  // it asks the server to listen at once (POST /device/summon): the face changes
  check("「呼んだのに起きなかった」が数えられ、トレイに出る", await until("counts", () => app.evaluate(() => globalThis.test.menuItems().some((i) => /起きなかった 1/.test(i.label)))));
  await page.click("#mode");
  check("窓の大きさを替える（大きい窓）で、会話の面が出る", await until("full", () => shown("#full")) && await until("mode kept", () => kept().mode === "full"));
  check("大きい窓: サーバーの記録（GET /memory/record）を読む", await until("record", () => asked.some((a) => a.key === "GET /memory/record")));
  check("家のページの指定が無ければ、「Web の記録」の按は出ない", !(await shown("#to-record")));
  // the files with an errand's result: a picture through app://panel/files/ (fetched by the main process with the token), 「保存」 for each
  // what an errand asks, answered in the app (T3): only on a PC whose token has the mark (the device says answers)
  const E2 = '#acts li[data-id="e2.cd"]', E1 = '#acts li[data-id="e1.ab"]';
  check("確かめ: 印のある PC では、アクティビティに「実行してよいですか？」と中身、「はい」「中止」が出る", await until("ask box", async () => /実行してよいですか？ 下書きのメールを送る/.test(await text(E2 + " .act-answer")))
    && (await page.evaluate((s) => [...document.querySelectorAll(s + " .act-answer button")].map((b) => b.textContent).join(), E2)) === "はい,中止");
  check("確かめ: 押すまでは、何も送らない", !asked.some((a) => a.key === "POST /errands/e2.cd/answer"));
  await page.click(E2 + " .act-yes");
  check("「はい」で、見た確かめ（ask_id）への「はい」が、この PC のトークンで届く", await until("answered", () => asked.some((a) => a.key === "POST /errands/e2.cd/answer" && a.auth === "Bearer " + TOKEN && a.body.ask_id === "a1b2c3d4" && a.body.yes === true)));
  check("答えたあと、記録を読み直し、確かめの欄が消える", await until("ask gone", () => page.evaluate((s) => !document.querySelector(s + " .act-answer"), E2)));
  check("アクティビティ: ファイルのある件に「ファイル 2」と出る", await until("files meta", async () => /ファイル 2/.test(await text(E1 + " .act-meta"))));
  await page.click(E1 + " .act-main");
  check("開くと、画像は小さく出る（本体が token を付けて読む）、文は名前と「保存」だけ", await until("picture", () => page.evaluate(() => { const i = document.querySelectorAll("#acts .act-img"); return i.length === 1 && i[0].complete && i[0].naturalWidth === 1; }))
    && asked.some((a) => a.key === "GET /errands/e1.ab/files/1" && a.auth === "Bearer " + TOKEN) && (await page.evaluate(() => document.querySelectorAll("#acts .act-save").length)) === 2);
  const status = (u) => page.evaluate(async (x) => { try { return (await fetch(x)).status; } catch { return 0; } }, u);
  check("画面から app://panel/files/ で読めるのは、頼みごとのファイルの画像だけ（文は 415、ほかの道は 404）", (await status("app://panel/files/errands/e1.ab/files/2")) === 415
    && (await status("app://panel/files/settings")) === 404 && (await status("app://panel/files/errands/e1.ab/files/1")) === 200);
  const saved = join(data, "saved.txt");
  await app.evaluate((_, p) => globalThis.test.saveTo(p), saved);
  await page.click("#acts .act-file:nth-child(2) .act-save");
  check("「保存」: 選んだ所に、そのファイルが書かれる", await until("saved", () => existsSync(saved) && readFileSync(saved, "utf8") === TEXT) && await until("saved note", async () => /保存しました（saved\.txt）/.test(await text("#acts .act-file:nth-child(2) .act-file-note"))));
  await app.evaluate(() => globalThis.test.saveTo(""));
  await page.click("#acts .act-file:nth-child(1) .act-save");
  await sleep(300);
  check("保存の窓でやめたら、何も書かない", !existsSync(join(data, "絵.png")) && (await text("#acts .act-file:nth-child(1) .act-file-note")) === "");
  await page.click("#mode");
  check("小さい窓に戻る", await until("compact", async () => !(await shown("#full"))) && kept().mode === "compact");
  await page.click("#close");
  check("「しまう」で窓が隠れる（アプリは動いたまま）", await until("hidden", async () => !(await app.evaluate(() => globalThis.test.win.isVisible()))));
  await app.evaluate(() => globalThis.test.pc("settings"));
  check("トレイから設定を開ける（pc の知らせが橋を通って画面に届く）", await until("tray settings", () => shown("#settings")));
  check("画面のエラーが 1 つも出ていない", noDialog(), errors.join("; "));
  check("サーバーに出した頼みは、この偽のサーバーが知っている道だけ", unknown.length === 0, unknown.join(", "));

  // ----- the end: the log, and a second start finds the settings -----
  const lines = logText();
  check("ログ: 起動、つなぎ先、つながった、が残る", /\d start hearthside 0\.\d+\.\d+ /.test(lines) && /\d connect to http:\/\/127\.0\.0\.1/.test(lines) && / link up$/m.test(lines), lines);
  check("ログに、トークンは入っていない", !lines.includes(TOKEN));
  await app.close(); app = null;
  check("終わるときのログ（before-quit、will-quit、quit、exit）", ["before-quit", "will-quit", "quit", "exit"].every((e) => new RegExp(` ${e}(?: |$)`, "m").test(logText())), logText());
  check("終わったあとの counts.json に数が入る", /"missed": 1/.test(readFileSync(join(data, "counts.json"), "utf8")));
  app = await launch(); page = await app.firstWindow();
  check("入れ直した起動は、設定とトークンを読んで、つなぎ直す", await until("waiting again", async () => !["setup", "offline"].includes(await page.evaluate(() => document.body.dataset.face)), 20000));
  check("見た目も覚えている", await page.evaluate(() => document.documentElement.dataset.theme + "/" + document.documentElement.dataset.palette) === "dark/sakura");
  check("ログ: 前の回は exit で終わった、と書く", / previous ended with exit$/m.test(logText()), logText());
} catch (e) {
  bad.push("exception"); console.log("NG   exception:", e?.stack || e);
} finally {
  try { await app?.close(); } catch { /* gone */ }
  server.close(); server.closeAllConnections?.();
  rmSync(data, { recursive: true, force: true });
}
console.log(bad.length ? `\n${bad.length} NG: ${bad.join(" / ")}` : "\nall ok");
process.exit(bad.length ? 1 : 0);
