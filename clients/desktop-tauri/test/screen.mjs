// The window of the Tauri version: the same presses and checks as the Electron version's (clients/desktop/test/screen/flow.mjs), and what is this version's own.
//   node test/screen.mjs --fake            the staged page in Chromium, with a made-up Rust side: host/host.mjs alone (any OS; CHROMIUM=<exe>)
//   node test/screen.mjs --exe FILE        the exe built with --features test-hooks, through WebView2's debugging port (Windows)
//   node test/screen.mjs --exe FILE --hidden MINUTES [--never-shown]   how the hidden window keeps on: gaps of the microphone's pieces and of the timers
// 0 when all is well, 1 when something is not. Everything is tried before it ends.
import { execFileSync, spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { basename, dirname, extname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { bad, check, made, run, sleep, TOKEN, until as wait } from "../../desktop/test/screen/flow.mjs";

const HERE = dirname(dirname(fileURLToPath(import.meta.url))), { chromium } = createRequire(join(HERE, "../desktop/package.json"))("playwright-core");
const arg = (n) => { const i = process.argv.indexOf(n); return i < 0 ? null : process.argv[i + 1]; };
const FAKE = process.argv.includes("--fake"), EXE = arg("--exe"), MINUTES = Number(arg("--hidden") || 0), NEVER = process.argv.includes("--never-shown");
const { asked, lines } = made, URL_ = made.url, until = (f, ms = 10000) => wait("", f, ms);
const VERSION = /^version = "(.*)"/m.exec(readFileSync(join(HERE, "Cargo.toml"), "utf8"))[1];

const base = mkdtempSync(join(tmpdir(), "hearthside-tauri-")), DATA = join(base, "roaming", "hearthside-app");
mkdirSync(DATA, { recursive: true }); mkdirSync(join(base, "local"));
const kept = () => JSON.parse(readFileSync(join(DATA, "settings.json"), "utf8")), logText = () => (FAKE ? fake.notes.join("\n") : readFileSync(join(DATA, "hearthside.log"), "utf8"));
const env = { ...process.env, APPDATA: join(base, "roaming"), LOCALAPPDATA: join(base, "local"), HEARTHSIDE_TEST_ARGS: "--remote-debugging-port=9333 --use-fake-device-for-media-stream" };
let browser, page, child = null;

// ----- a made-up Rust side: src/*.rs as the page sees it. The rules themselves are tested in rules/ and on Windows -----
const fake = { notes: [], calls: [], live: null, trial: null, open: new Map(), saveTo: "", parts: [], near: [], seen: true };
const TYPES = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript", ".wasm": "application/wasm", ".png": "image/png" };
const file = (name) => { try { return JSON.parse(readFileSync(join(DATA, name), "utf8")); } catch { return {}; } };
async function fakeRust(cmd, a, head, bytes) {
  fake.calls.push([cmd, a]);
  if (cmd === "boot") { const { secret, ...settings } = file("settings.json"); return { settings, counts: file("counts.json"), ready: !!fake.live, why: "", locked: false, login: false, version: VERSION, house: { ...JSON.parse(readFileSync(join(HERE, "stage/house.json"), "utf8")), parts: fake.parts } }; }
  if (cmd === "note") { fake.notes.push(`${a.event} ${a.detail}`); return null; }
  if (cmd === "keep") { const own = a.name === "settings.json" && fake.live ? { url: fake.live.url, secret: "sealed" } : {}; writeFileSync(join(DATA, a.name), JSON.stringify({ ...a.value, ...own }, null, 1)); return null; }
  if (cmd === "trial") { fake.trial = a; return null; }
  if (cmd === "adopt") { fake.live = fake.trial; writeFileSync(join(DATA, "settings.json"), JSON.stringify({ ...file("settings.json"), url: fake.live.url, secret: "sealed" })); return null; }
  if (cmd === "http") {
    const c = new AbortController(), near = head["x-near"], at = head["x-trial"] ? fake.trial : fake.live;
    if (near) fake.near.push({ name: near, body: JSON.parse(Buffer.from(bytes).toString()) });
    const r = near ? new Response(JSON.stringify({ text: "聞こえた" }), { headers: { "Content-Type": "application/json" } })
      : await fetch(at.url + head["x-path"], { method: head["x-method"], signal: c.signal, headers: { Authorization: "Bearer " + at.token, ...(head["x-type"] ? { "Content-Type": head["x-type"] } : {}) }, body: bytes.length ? bytes : undefined });
    fake.open.set(head["x-id"], { c, reader: r.body.getReader() });
    return { status: r.status, type: r.headers.get("content-type") || "" };
  }
  if (cmd === "http_read") { const { value } = await fake.open.get(a.id).reader.read(); return { b64: Buffer.from(value || []).toString("base64") }; }
  if (cmd === "http_cancel") { fake.open.get(a.id)?.c.abort(); fake.open.delete(a.id); return null; }
  if (cmd === "pc_sound_open") { const piece = Buffer.from(Int16Array.from({ length: 960 }, (_, i) => 9000 * Math.sin(i / 3)).buffer).toString("base64"); clearInterval(fake.pc); fake.pc = setInterval(() => page.evaluate((x) => window.__hearthside({ pc: x }), { id: 7, piece }).catch(() => {}), 60); return 7; }
  if (cmd === "pc_sound_close") clearInterval(fake.pc);
  if (cmd === "save_file") { if (!fake.saveTo) return null; writeFileSync(fake.saveTo, bytes); return basename(fake.saveTo); }
  if (cmd === "hide" || cmd === "show") { fake.seen = cmd === "show"; page.evaluate((x) => window.__hearthside({ seen: x }), fake.seen).catch(() => {}); return null; }
  return null;
}
const site = FAKE && createServer(async (q, r) => {
  const p = new URL(q.url, "http://x").pathname, f = join(HERE, "stage/site", p);
  if (p.startsWith("/files/")) {
    if (!/^\/files\/errands\/[\w.-]+\/files\/\d{1,3}$/.test(p)) { r.writeHead(404); return r.end(); }
    const x = await fetch(`${fake.live.url}/api/v1/${p.slice(7)}`, { headers: { Authorization: "Bearer " + fake.live.token } }), type = x.headers.get("content-type");
    r.writeHead(/^image\//.test(type) ? x.status : 415, { "Content-Type": type }); return r.end(Buffer.from(await x.arrayBuffer()));
  }
  if (!existsSync(f)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { "Content-Type": TYPES[extname(f)] || "application/octet-stream" }); r.end(readFileSync(f));
});
if (site) await new Promise((ok) => site.listen(0, "127.0.0.1", ok));

async function start(...args) {
  if (FAKE) {
    browser = await chromium.launch({ executablePath: process.env.CHROMIUM || undefined, args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"] });
    page = await (await browser.newContext()).newPage();
    await page.exposeFunction("__rust", async (cmd, a, head, b64) => { try { return { ok: await fakeRust(cmd, a, head, Buffer.from(b64 || "", "base64")) }; } catch (e) { return { bad: String(e) }; } });
    await page.addInitScript(() => {
      const to = (b) => btoa(Array.from(b, (x) => String.fromCharCode(x)).join("")), back = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0)).buffer;
      window.__TAURI__ = { core: { invoke: async (cmd, a, o) => {
        const raw = a instanceof Uint8Array, r = await window.__rust(cmd, raw ? {} : a, o?.headers || {}, raw ? to(a) : "");
        if (r.bad) throw r.bad;
        return r.ok?.b64 !== undefined ? back(r.ok.b64) : r.ok;
      } } };
    });
    await page.goto(`http://127.0.0.1:${site.address().port}/ui/index.html`);
  } else {
    child = spawn(EXE, args, { env, stdio: "ignore" });
    let last = ""; if (!await until(async () => { try { browser = await chromium.connectOverCDP("http://127.0.0.1:9333"); page = browser.contexts()[0]?.pages().find((p) => /app\.localhost/.test(p.url())); last = browser.contexts().map((c) => c.pages().map((p) => p.url())).join(); return !!page; } catch (e) { last = e.message; throw e; } }, 40000)) throw new Error("no window to talk to: " + last);
  }
  return page;
}
const ended = (p) => new Promise((r) => { if (p.exitCode !== null) return r(p.exitCode); p.on("exit", r); setTimeout(() => r("まだ動いている"), 15000); });
async function stop() {
  if (FAKE) { await browser.close(); return; }
  await browser.close().catch(() => {});
  spawn(EXE, ["--test-quit"], { env, stdio: "ignore" });  // 「終わる」 of the tray, as the tests can press it
  check("「終わる」で、本体が正常に終わる", (await ended(child)) === 0);
  await sleep(1500);  // WebView2's own processes let go of the port and the folder
}
const ps = (script) => execFileSync("powershell", ["-NoProfile", "-EncodedCommand", Buffer.from("$ProgressPreference = 'SilentlyContinue'; " + script, "utf16le").toString("base64")], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
const WIN = `Add-Type -Namespace U -Name W -MemberDefinition '[DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr FindWindowW(string c, string t); [DllImport("user32.dll")] public static extern IntPtr SendMessageW(IntPtr h, uint m, IntPtr w, IntPtr l); [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h); [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n); [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);';`;
const visible = () => ps(`${WIN} [U.W]::IsWindowVisible([U.W]::FindWindowW('Tauri Window', 'hearthside'))`) === "True";
const power = (msg, w) => ps(`${WIN} [void][U.W]::SendMessageW([U.W]::FindWindowW('hearthside-power', [NullString]::Value), ${msg}, [IntPtr]${w}, [IntPtr]0)`);
const text = (sel) => page.evaluate((s) => document.querySelector(s).textContent, sel), shown = (sel) => page.evaluate((s) => !document.querySelector(s).hidden, sel), face = () => page.evaluate(() => document.body.dataset.face);

const app = {
  dir: DATA, login: true, ends: FAKE ? null : ["before-quit", "exit"], start, stop, logText,
  tray: () => page.evaluate(() => window.hearthsideHost.items().map((x) => ({ label: x.label, sub: (x.items || []).map((y) => [y.label, y.checked]) }))),
  fromTray: (what) => page.evaluate((w) => window.__hearthside({ menu: w }), what),
  visible: async () => (FAKE ? fake.seen : visible()),
  saveTo: async (path) => { fake.saveTo = path; if (!FAKE) writeFileSync(join(base, "roaming/test-save-to"), path); },
};

// what is this version's own: what host/host.mjs puts between the page and Rust
async function own() {
  const errors = []; page.on("pageerror", (e) => errors.push(String(e)));
  if (await shown("#settings")) await page.click("#back");
  check("マイクが開き、AudioWorklet から音が届く", await until(() => page.evaluate(() => window.app.sound.stream && window.app.sound.ctx.state === "running")), await text("#hint"));
  console.log("     マイクの設定:", JSON.stringify(await page.evaluate(() => { const s = window.app.sound.stream?.getAudioTracks()[0].getSettings(); return s && { echoCancellation: s.echoCancellation, noiseSuppression: s.noiseSuppression, autoGainControl: s.autoGainControl, sampleRate: s.sampleRate }; })), "許可:", await page.evaluate(async () => (await navigator.permissions.query({ name: "microphone" })).state));
  check("声の検出 (WebAssembly、Worker) が動く", await until(() => page.evaluate(() => window.app.vad === true)));
  if (FAKE) check("PC の再生音が、送った大きさのまま届く", await until(() => page.evaluate(() => { const r = window.app.other.ring; return window.app.other.n > 50 && Math.max(...r) > -30; })), await page.evaluate(() => `${window.app.other.n} ${Math.max(...window.app.other.ring)}`));
  await page.evaluate(() => { window.drawn = 0; const c = document.querySelector("#line").getContext("2d"), f = c.stroke.bind(c); c.stroke = () => { window.drawn++; f(); }; });
  const drawn = async () => { await page.evaluate(() => { window.drawn = 0; }); await sleep(1000); return page.evaluate(() => window.drawn); };
  check("ウィンドウが出ている間は線を描く", (await drawn()) > 5);
  await page.evaluate(() => window.hearthside.hide()); await sleep(300); check("隠している間は描かず、マイクは動く", (await drawn()) <= 1 && await page.evaluate(() => !!window.app.sound.stream));
  await page.evaluate(() => window.__TAURI__.core.invoke("show")); await sleep(300); check("出すと、また描く", (await drawn()) > 5);
  await page.evaluate(() => { const w = new Uint8Array(48000).map((_, i) => i % 251); return window.hearthside.call(9001, "wake", [w, {}]); });
  check("録音がそのままのバイト列でサーバーに届く", asked.some((a) => a.key === "POST /device/wake" && a.type === "audio/wav" && a.bytes.length === 48000 && a.bytes.every((b, i) => b === i % 251)));
  await page.click("#mute"); check("マイクを止めると、マイクが閉じる", await until(() => page.evaluate(() => !window.app.sound.stream)));
  await page.click("#mute"); await until(async () => (await face()) === "waiting");
  // refused, and spoken over the fixed line: the voice goes on (it stayed stopped, and the next replies had no voice)
  made.refuse = true;
  await page.evaluate(() => window.app.brain.heard({ action: "send", call: true, text: "", ending: "call" }, { mode: "wait", barged: false, playing: false, tStop: performance.now() }));
  check("GPU が使用中だと、定型の音声が鳴る", await until(() => page.evaluate(() => !!window.app.brain.out.cur)) && await page.evaluate(() => !!window.app.brain.blocked));
  await page.evaluate(() => { const b = window.app.brain; b.out.pause(); return b.heard({ action: "none" }, { mode: "wait", barged: true, playing: true, tStop: performance.now() }); });
  check("その音声に重ねて話しても、音声が止まったままにならない", await until(() => page.evaluate(() => !window.app.brain.out.paused && !window.app.brain.out.playing()), 6000));
  made.refuse = false; await page.evaluate(() => window.app.brain.unblock());
  check("トレイの最後の項目は「終わる」", await page.evaluate(() => window.hearthsideHost.items().at(-1).id) === "quit");
  await page.click("#mode");
  check("大きいウィンドウだけに、上の端をつかむ所がある", await until(() => page.evaluate(() => [...document.querySelectorAll("[data-edge]")].map((e) => e.offsetHeight).join() === "8,12,12")));
  await page.click("#mode");
  if (FAKE) {
    await page.evaluate(() => window.__hearthside({ power: "lock" })); check("ロックでマイクが閉じる", await until(async () => (await face()) === "locked" && await page.evaluate(() => !window.app.sound.stream)));
    await page.evaluate(() => window.__hearthside({ power: "unlock" })); check("ロックを解除すると戻る", await until(async () => (await face()) === "waiting"));
  }
  const n = asked.filter((a) => a.key === "GET /events").length;
  lines.forEach((r) => r.destroy());
  check("接続が切れたら、再接続する", await until(() => asked.filter((a) => a.key === "GET /events").length > n) && await until(async () => (await face()) === "waiting"));
  check("画面のエラーが出ていない (この版だけの確認)", errors.length === 0, errors.join("; "));
  if (!FAKE) await windows();
}

// the ears of this PC (house.json parts): the audio goes to them, by Rust, and only the text to the server
async function ears() {
  fake.parts = ["app-ears"];
  await start();
  await until(() => fake.notes.includes("near stt: app-ears"));  // told to the server, and taken
  const r = await page.evaluate(() => { const w = new Uint8Array(44 + 32000), v = new DataView(w.buffer); [..."RIFF"].forEach((c, i) => { w[i] = c.charCodeAt(0); }); [..."WAVEfmt "].forEach((c, i) => { w[8 + i] = c.charCodeAt(0); }); v.setUint32(16, 16, true); v.setUint32(24, 16000, true); [..."data"].forEach((c, i) => { w[36 + i] = c.charCodeAt(0); }); v.setUint32(40, 32000, true); for (let i = 44; i < w.length; i++) w[i] = i % 251; return window.hearthside.call(9002, "wake", [w, {}]); });
  const near = fake.near.find((x) => { const b = Buffer.from(x.body.pcm, "base64"); return b.length === 32000 && b.every((c, i) => c === (i + 44) % 251); });
  check("この PC の音声認識 (house.json の parts) が聞き、サーバーには文だけが届く", !!near && near.name === "app-ears" && asked.some((a) => a.key === "POST /device/heard" && a.body.text === "聞こえた" && a.body.seconds === 1) && r.value?.text === "聞こえた", JSON.stringify(r) + fake.notes.slice(-6).join(" / "));
}

async function windows() {
  const s = kept(), invoke = (cmd, body, headers) => page.evaluate(([c, b, h]) => window.__TAURI__.core.invoke(c, b ?? new Uint8Array(), h ? { headers: h } : undefined).then(() => "ok", (e) => String(e)), [cmd, body, headers]);
  check("トークンは平文では残らない (DPAPI)", /^dpapi:/.test(s.secret) && !JSON.stringify(s).includes(TOKEN) && s.url === URL_);
  check("画面からトークンを読み戻せない", !JSON.stringify(await page.evaluate(() => window.__TAURI__.core.invoke("boot"))).includes(TOKEN));
  const http = (method, path, type = "") => invoke("http", null, { "x-id": "t", "x-method": method, "x-path": path, "x-type": type });
  const n = asked.length, no = [await http("GET", "/other"), await http("GET", "/api/v1/jobs"), await http("DELETE", "/api/v1/device"), await http("GET", "/api/v1/device/../jobs"), await http("POST", "/api/v1/device/wake", "application/json")];
  check("画面が表 (core/calls.mjs) の外の API を呼ぶと、本体が拒否する", no.every((x) => /not a call/.test(x)) && !asked.slice(n).some((a) => /jobs|other|DELETE/.test(a.key)), no.join(" / "));
  check("画面から、Tauri の標準の機能は呼べない", (await Promise.all(["plugin:window|create", "plugin:webview|create_webview_window", "plugin:event|emit", "plugin:path|resolve_directory", "plugin:window|close"].map((c) => page.evaluate((x) => window.__TAURI__.core.invoke(x, {}).then(() => "ok", (e) => String(e)), c)))).every((x) => /not allowed|denied/.test(x)));
  check("外部のページは開けず、直接の通信もできない", await page.evaluate(async (u) => { const w = window.open("https://example.org/"); try { await fetch(u); return false; } catch { return !w && location.host === "app.localhost"; } }, URL_));
  power(0x2b1, 7);
  check("ロックの通知で「ロック中」になり、マイクが閉じる", await until(async () => (await face()) === "locked" && await page.evaluate(() => !window.app.sound.stream)));
  power(0x2b1, 8);
  check("ロックを解除すると戻る", await until(async () => (await face()) === "waiting"));
  const before = asked.filter((a) => a.key === "GET /events").length;
  power(0x218, 4); await until(() => lines.size === 0); check("スリープの通知で接続を閉じる", lines.size === 0);
  power(0x218, 18); check("復帰の通知で再接続する", await until(() => asked.filter((a) => a.key === "GET /events").length > before) && await until(async () => (await face()) === "waiting"));
  check("ロックとスリープが、Electron 版と同じ言葉で 1 回ずつログに残る", await until(() => ["lock-screen", "unlock-screen", "suspend", "resume"].every((w) => logText().split("\n").filter((l) => l.endsWith(" power " + w)).length === 1)));
  const value = () => { try { return ps(`(Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run').hearthside`); } catch { return ""; } };
  await page.evaluate(() => window.hearthside.tell("login", true)); check("Windows と一緒に始める: Run に入る", await until(() => /hearthside\.exe" --hidden$/.test(value())), value());
  await page.evaluate(() => window.hearthside.tell("login", false)); check("オフにすると消える", await until(() => value() === ""), value());
  check("手で起動するとウィンドウが出ている", visible());
  await page.click("#close"); check("「しまう」でウィンドウが隠れる", await until(() => !visible()));
  const twin = spawn(EXE, [], { env, stdio: "ignore" }), code = await ended(twin);
  check("2 つ目の起動は終わり、1 つ目のウィンドウが出る", code === 0 && await until(visible), String(code));
  await page.evaluate(() => window.hearthside.tell("notice", { title: "試し", body: "通知" })); await sleep(1500);
  check("通知でエラーが出ない", !/notice-failed/.test(logText()));
  const link = ps(`$l = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Programs') + '\\hearthside.lnk'); $l.TargetPath; (New-Object -ComObject Shell.Application).NameSpace('shell:AppsFolder').Items() | ? { $_.Name -eq 'hearthside' } | % { $_.Path }`);
  check("スタートメニューのショートカットが、この exe とアプリの ID を指す", /hearthside\.exe/i.test(link) && /^hearthside$/m.test(link.replaceAll("\r", "")) && !/ shortcut /.test(logText()), link);
  const mem = () => ps(`$all = Get-CimInstance Win32_Process; $ids = @(${child.pid}); do { $n = $ids.Count; $ids += $all | ? { $ids -contains $_.ParentProcessId -and $ids -notcontains $_.ProcessId } | % { $_.ProcessId } } while ($ids.Count -gt $n); $p = Get-Process -Id $ids -ErrorAction SilentlyContinue; '{0} processes, private {1:N0} MB' -f $p.Count, (($p | measure PrivateMemorySize64 -Sum).Sum / 1MB)`);
  console.log("     メモリ (待っています):", mem());
  const m = asked.filter((a) => a.key === "GET /events").length;
  try { await (await browser.contexts()[0].newCDPSession(page)).send("Page.crash"); } catch { /* it is gone */ }
  check("画面のプロセスが落ちても、1 秒おいて読み込み直し、再接続する", await until(() => asked.filter((a) => a.key === "GET /events").length > m, 30000) && /render-process-gone[^]*window-reload in 1 s/.test(logText()));
  check("ログにトークンがない", !logText().includes(TOKEN));
}

// how the page keeps on while the window is hidden, then minimised: the longest gap between the microphone's pieces, and the timers of 1 s
async function hidden(minutes) {
  if (NEVER) await page.evaluate(([u, t]) => { document.querySelector("#url").value = u; document.querySelector("#token").value = t; document.querySelector("#setup").requestSubmit(); }, [URL_, TOKEN]); else await setup();  // no pressing in a window that was never there
  check("呼びかけ待ちになり、マイクが開く", await until(async () => (await face()) === "waiting") && await until(() => page.evaluate(() => !!window.app.sound.stream)));
  await page.evaluate(() => {
    const m = window.measure = { reset() { Object.assign(m, { t0: performance.now(), pieces: 0, last: performance.now(), gap: 0, over: 0, ticks: 0, tickLast: performance.now(), tickGap: 0 }); } }; m.reset();
    const on = window.app.sound.onPiece; window.app.sound.onPiece = (...a) => { const t = performance.now(), g = t - m.last; m.pieces++; m.gap = Math.max(m.gap, g); if (g > 300) m.over++; m.last = t; on(...a); };
    setInterval(() => { const t = performance.now(); m.ticks++; m.tickGap = Math.max(m.tickGap, t - m.tickLast); m.tickLast = t; }, 1000);
  });
  const see = async (what, ms) => {
    await page.evaluate(() => window.measure.reset()); await sleep(ms);
    const r = await page.evaluate(() => { const m = window.measure, s = (performance.now() - m.t0) / 1000; return { 秒: Math.round(s), 音の数毎秒: +(m.pieces / s).toFixed(2), 音の最大の間ms: Math.round(m.gap), "300ms超え": m.over, 時計毎秒: +(m.ticks / s).toFixed(2), 時計の最大の間ms: Math.round(m.tickGap), 見え方: document.visibilityState }; });
    // a clip played while it is out of sight: how long two seconds of sound take
    const clip = await page.evaluate(async () => { const c = await window.app.sound.context(), b = c.createBuffer(1, 2 * c.sampleRate, c.sampleRate), t = performance.now(); await window.app.sound.start(b, 0).done; return Math.round(performance.now() - t); });
    console.log(`${what}:`, JSON.stringify(r), `2 秒の声の再生 ${clip} ms`);
    return check(`${what}: 聞き取りと時計と再生が止まらない`, r.音の数毎秒 > 9.5 && r.音の最大の間ms < 1000 && r.時計毎秒 > 0.9 && clip < 2500);
  };
  if (NEVER) { check("窓は一度も出ていない", !visible()); await see("一度も出さずに隠れたまま", minutes * 60000); return; }
  await see("窓が出ている", 15000);
  ps(`${WIN} [void][U.W]::ShowWindow([U.W]::FindWindowW('Tauri Window', 'hearthside'), 6)`); await see("最小化", 20000);
  await page.evaluate(() => window.hearthside.hide()); await sleep(500); check("隠れている", !visible());
  await see("隠している", minutes * 60000);
}

const setup = async () => { await page.evaluate(() => { document.querySelector("details").open = true; }); await page.fill("#url", URL_); await page.fill("#token", TOKEN); await page.click("#save"); };
try {
  if (MINUTES) { await start(...(NEVER ? ["--hidden"] : [])); await hidden(MINUTES); }
  else { await run(app, { more: own }); if (FAKE) { await stop(); await ears(); } }
} catch (e) { bad.push("exception"); console.log("NG   exception:", e?.stack || e); }
if (!FAKE) try { console.log("----- hearthside.log\n" + logText()); } catch { /* none */ }
await browser?.close().catch(() => {}); child?.kill(); made.close(); if (site) site.close();
console.log(bad.length ? `\n${bad.length} NG: ${bad.join(" / ")}` : "\nall ok");
process.exit(bad.length ? 1 : 0);
