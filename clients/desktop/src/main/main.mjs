// The resident app: the tray, one small window, and the line to the server. The token and the network are here; the window
// has neither (preload.cjs is all it can ask for). docs: clients/desktop/README.md
import { app, BrowserWindow, dialog, ipcMain, Menu, nativeImage, Notification, powerMonitor, protocol, safeStorage, screen, session, shell, Tray } from "electron";
import { existsSync, readFileSync, rmSync } from "node:fs";
import { writeFile } from "node:fs/promises";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fileOk, Server } from "../core/api.mjs";
import { Counts } from "../core/counts.mjs";
import { choice } from "../core/devices.mjs";
import { Near } from "../core/near.mjs";
import { words as finishWords } from "../core/finish.mjs";
import { png } from "./icons.mjs";
import { carryOver } from "./carry.mjs";
import { describe, Log, LinkNote } from "./log.mjs";
import { APP } from "./defaults.mjs";
import { readHouse, settle } from "./house.mjs";
import { callOk, houseUrl, IMAGES, keepTell, mayUse, mode as modeOk, MODES, moved, ORIGIN, own, page, presetItems, saveName, shownFile, theme as themeOk, token as tokenOk } from "./rules.mjs";
import { ARGS, loginPlan, placeOnMode, quiet, reloadAfter, shortcutPlan, showAtStart, showForSecond } from "./startup.mjs";
import { Store } from "./store.mjs";

const SRC = dirname(dirname(fileURLToPath(import.meta.url)));
const TEST = !app.isPackaged && process.env.COMPANION_TEST === "1";  // never in the built app
const WIN = process.platform === "win32" && app.isPackaged;
const ID = APP.id, NAME = APP.name;
// the house's values over the table (defaults.mjs): house.json beside package.json, put there by the build; none, or one that cannot be read: the table
const HOUSE = (() => { try { return settle(readHouse(join(dirname(SRC), "house.json"))); } catch (e) { console.error(e.message); return settle(); } })();
const ME = { ...APP, before: HOUSE.app.before };  // the app's names, with the ids and folders this house shipped before
const FACE = { setup: "つなぐ準備", offline: "つながっていません", locked: "ロック中", muted: "聞いていません", nomic: "マイクが使えません", waiting: "待っています", busy: "GPU が空くのを待っています", waking: "準備しています",
  listening: "聞いています", hearing: "聞いています", thinking: "考えています", speaking: "話しています" };

let carried = null;
app.setName(NAME);
if (process.env.COMPANION_DATA && TEST) app.setPath("userData", process.env.COMPANION_DATA);
else {
  app.setPath("userData", join(app.getPath("appData"), APP.dataDir));
  try { carried = carryOver(app.getPath("appData"), ME); } catch (e) { carried = { error: e.message }; console.error("the folder before:", e.message); }  // once, before anything is written to the new one
}
// ----- the log (log.mjs): why it started, what the line did, what Windows and Electron said, how it ended -----
const log = new Log(app.getPath("userData"));
const note = (event, detail) => log.write(event, detail);
note("start", `${APP.id} ${app.getVersion()} electron ${process.versions.electron} ${process.platform} ${process.arch} ${app.isPackaged ? "packaged" : "unpackaged"} ${quiet(process.argv) ? "--hidden" : "by hand"}${TEST ? " test" : ""}`);
note("previous", log.previous());
if (carried) note("carry-over", carried.error ? `failed: ${carried.error}` : `from ${carried.from.split(/[\\/]/).pop()}: ${carried.files.join(", ")}`);
// what Node would end the process for, or only warn of: the app stays (it is for staying), and says so here
process.on("uncaughtException", (e, origin) => note("uncaught-exception", `${origin}: ${describe(e)}`));
process.on("unhandledRejection", (e) => note("unhandled-rejection", describe(e)));
process.on("warning", (w) => note("warning", `${w.name}: ${w.message}`));
let second = false;  // a start that found another one running: its end is not the end of the run that is going on
process.on("exit", (code) => note(second ? "exit-second" : "exit", `code ${code}`));
for (const sig of ["SIGTERM", "SIGINT", "SIGHUP"]) process.on(sig, () => { note("signal", sig); app.quit(); });
app.on("child-process-gone", (_, d) => note("child-process-gone", `${d.type} ${d.name ?? d.serviceName ?? ""}: ${d.reason}, exit code ${d.exitCode}`));
app.on("render-process-gone", (_, c, d) => note("render-process-gone", `${d.reason}, exit code ${d.exitCode}`));
app.on("will-quit", () => note("will-quit"));
app.on("quit", (_, code) => note("quit", `code ${code}`));
app.on("window-all-closed", () => note("window-all-closed", "stays in the tray"));

protocol.registerSchemesAsPrivileged([{ scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true } }]);
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");  // the voice plays though nobody clicked
if (process.platform === "win32") app.setAppUserModelId(ID);

let win = null, tray = null, server = null, line = null, quitting = false, crashes = [];
let face = { face: "offline", muted: false, asks: 0 }, why = "";
const open = new Map();  // what the window asked and is not answered yet

if (!app.requestSingleInstanceLock()) { second = true; note("no-lock", "another one is running: this one ends"); app.quit(); }
else {
  app.on("second-instance", (_, argv) => { note("second-instance", quiet(argv) ? "--hidden" : "by hand"); if (showForSecond(argv)) show(); });
  app.on("window-all-closed", () => { /* stays in the tray */ });
  app.on("web-contents-created", (_, c) => {  // no outside page, no second window, whatever the page asks
    c.setWindowOpenHandler(() => ({ action: "deny" }));
    c.on("will-navigate", (e) => e.preventDefault());
    c.on("will-redirect", (e) => e.preventDefault());
    c.on("will-attach-webview", (e) => e.preventDefault());
  });
  app.whenReady().then(main);
}

async function main() {
  const store = new Store(app.getPath("userData")), settings = store.read("settings.json"), counts = new Counts(store.read("counts.json"));
  let saving = null;
  const keep = () => store.write("settings.json", settings);
  const count = () => { saving ||= setTimeout(() => { saving = null; store.write("counts.json", counts); }, 30000); };
  const url = () => houseUrl(settings.url, HOUSE.connect, TEST) || HOUSE.connect.url;
  const to = moved(settings.url, HOUSE.connect);  // the house moved (house.json connect.moved_from): set once to where it is now
  if (to) { note("moved", `${settings.url} -> ${to}`); settings.url = to; keep(); }

  // ----- the token: only as this Windows account can read it -----

  if (TEST && process.env.COMPANION_PLAIN === "1") safeStorage.setUsePlainTextEncryption(true);  // Linux has no keyring in the tests
  // secret: by the asynchronous API (0.2.0). token: 0.1.0's, which that API reads too; kept as it is, so that going back works
  const seal = async (t) => (await safeStorage.encryptStringAsync(t)).toString("base64");
  let secret;  // read once
  const readToken = async () => {
    if (secret !== undefined) return secret;
    const saved = settings.secret || settings.token;
    if (!saved) return (secret = null);
    try {
      const r = await safeStorage.decryptStringAsync(Buffer.from(saved, "base64"));
      secret = tokenOk(r.result);
      if (secret && (!settings.secret || r.shouldReEncrypt)) { settings.secret = await seal(secret); keep(); }
      why = "";
      return secret;
    } catch { why = "しまったトークンを読めませんでした。入れ直してください。"; return null; }
  };
  // the parts this PC runs itself (house.json parts): the token of each from its file on this PC; a file that cannot be read leaves that part out
  const near = new Near(HOUSE.parts.flatMap((p) => {
    if (!p.token_file) return [{ ...p, token: "" }];
    try { return [{ ...p, token: tokenOk(readFileSync(p.token_file.replace(/^~(?=$|[\\/])/, homedir()), "utf8").trim()) || "" }]; }
    catch (e) { note("near-token", `${p.name}: ${e.code || e.message}`); return []; }
  }), { note });
  const connect = async () => {
    const t = await readToken();
    line?.abort(); line = null;
    if (t) log.hide(t);
    server = t ? new Server({ url: url(), token: t }) : null;
    if (!server) { note("connect", "no token: nothing to connect"); return; }
    line = new AbortController();
    const links = new LinkNote(); note("connect", `to ${url()}`);
    readParts();
    near.declare(server);
    server.follow((e) => { if (e.type === "link") { const l = links.feed(e); if (l) note("link", l); if (e.up) near.declare(server); } send("event", e); }, line.signal)
      .then(() => note("link", "the line ended (aborted, or the app is ending)"), (e) => note("link-failed", describe(e)));
  };

  // ----- the window -----

  const ses = session.defaultSession;
  protocol.handle("app", async (q) => {
    const shown = shownFile(q.url);
    if (shown) {  // a picture with an errand's result (the activity): fetched with this PC's token, here; never kept on the disk
      if (q.method !== "GET" || !server) return new Response("", { status: 404 });
      try {
        const f = await server.file(shown);
        if (!IMAGES.includes(f.type)) return new Response("", { status: 415 });
        return new Response(f.bytes, { headers: { "Content-Type": f.type, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });
      } catch (e) { return new Response("", { status: e.status || 502 }); }
    }
    const f = page(q.url);
    if (!f || q.method !== "GET") return new Response("", { status: 404 });
    const p = join(SRC, f.path);
    if (!existsSync(p)) return new Response("", { status: 404 });
    return new Response(readFileSync(p), { headers: { "Content-Type": f.type, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" } });
  });
  ses.webRequest.onBeforeRequest((d, done) => done({ cancel: !d.url.startsWith(ORIGIN + "/") }));  // the window reaches its own files only
  ses.setPermissionRequestHandler((c, what, done, d) => done(mayUse(what, d.requestingUrl || c?.getURL(), d)));
  ses.setPermissionCheckHandler((c, what, origin, d) => mayUse(what, d.requestingUrl || c?.getURL(), d));
  // the PC's own sound (what the speakers play: a video), so that the ears can tell it from someone speaking (core/other.mjs): only Windows gives
  // it. A picture has to go with it: this window's own, which the window stops at once; never the screen.
  ses.setDisplayMediaRequestHandler((q, done) => done(own(q.frame?.url) && (process.platform === "win32" || TEST) ? { video: q.frame, audio: "loopback" } : null));
  ses.on("will-download", (e) => e.preventDefault());

  const look = () => modeOk(settings.mode);
  win = new BrowserWindow({ width: MODES.compact.width, height: MODES.compact.height, show: false, frame: false, resizable: false, maximizable: false, fullscreenable: false, skipTaskbar: true, title: NAME, backgroundColor: "#f4f6f5",
    webPreferences: { preload: join(SRC, "main", "preload.cjs"), contextIsolation: true, sandbox: true, nodeIntegration: false, webviewTag: false, backgroundThrottling: false, spellcheck: false, devTools: !app.isPackaged } });
  win.removeMenu();
  win.on("close", (e) => { if (!quitting) { e.preventDefault(); win.hide(); } });
  win.webContents.on("render-process-gone", (_, d) => {
    open.forEach((c) => c.abort()); open.clear(); line?.abort();
    if (!quitting) {
      const next = reloadAfter(crashes, Date.now()); crashes = next.times;  // never gives up (startup.mjs)
      note("window-reload", `after ${d.reason}: in ${next.delay / 1000} s, ${next.times.length} in 10 minutes`);
      setTimeout(() => win.loadURL(ORIGIN + "/ui/index.html").catch((e) => note("window-reload-failed", describe(e))), next.delay);
    }
    draw({ face: "offline", muted: !!settings.muted, asks: 0 });
  });
  win.webContents.on("unresponsive", () => note("window-unresponsive"));
  win.webContents.on("responsive", () => note("window-responsive"));
  win.on("session-end", () => { quitting = true; note("session-end", "Windows is ending the session"); clearTimeout(saving); try { store.write("counts.json", counts); } catch { /* the log says the rest */ } });

  // ----- what the window asks -----

  const asks = { save: (o) => dialog.showSaveDialog(win, o) };  // the screen test answers it (globalThis.test.saveTo)
  const from = (e) => e.senderFrame === win.webContents.mainFrame && own(e.senderFrame.url);
  const words = (e) => ({ message: e?.message || "うまくいきませんでした", code: e?.code, status: e?.status });
  ipcMain.handle("start", async (e) => from(e) ? { mode: look(), look: themeOk(settings.look), seen: settings.seen || [], muted: !!settings.muted, mic: choice(settings.mic), speaker: choice(settings.speaker), finish: finishWords(settings.finish), url: url(), pages: Object.keys(HOUSE.pages), setup: !(await readToken()), why, locked: isLocked(), version: app.getVersion(), login: login.get() } : null);
  ipcMain.handle("call", async (e, id, name, args) => {
    if (!from(e) || !callOk(name, args)) return { error: { message: "できない頼みです", code: "refused" } };
    if (!server) return { error: { message: "つなぐ準備がまだです", code: "setup" } };
    const c = new AbortController(); open.set(id, c);
    try {
      const value = name === "wake" || name === "listen" ? await near.hear(server, name, args[0], args[1], c.signal) : await server[name](...args);
      if (name === "parts" || name === "useParts") { parts = value; menu(); }  // the tray shows the same presets as the window
      if (name === "useParts" || name === "character") near.declare(server);  // the roles here may have moved; the ears' words are the character's
      return { value };
    }
    catch (err) { return { error: words(err) }; } finally { open.delete(id); }
  });
  ipcMain.on("stream", async (e, id, kind, body) => {
    if (!from(e)) return;
    if (!server) { send("stream", { id, error: { message: "つなぐ準備がまだです", code: "setup" } }); return; }
    const c = new AbortController(); open.set(id, c);
    try {
      for await (const event of server.stream(kind, body, c.signal)) send("stream", { id, event });
      send("stream", { id, end: true });
    } catch (err) { send("stream", c.signal.aborted ? { id, end: true } : { id, error: words(err) }); } finally { open.delete(id); }
  });
  ipcMain.on("cancel", (e, id) => { if (from(e)) { open.get(id)?.abort(); open.delete(id); } });
  ipcMain.on("hide", (e) => { if (from(e)) win.hide(); });
  // 「保存」 of a file with an errand's result: where it goes is the owner's choice (the dialog); nothing is written without it
  ipcMain.handle("keep-file", async (e, url, name) => {
    if (!from(e) || !fileOk(url)) return { error: { message: "できない頼みです", code: "refused" } };
    if (!server) return { error: { message: "つなぐ準備がまだです", code: "setup" } };
    const to = await asks.save({ title: "ファイルを保存", defaultPath: join(app.getPath("downloads"), saveName(name)) });
    if (to.canceled || !to.filePath) return { canceled: true };
    try { await writeFile(to.filePath, (await server.file(url)).bytes); return { saved: to.filePath.split(/[\\/]/).pop() }; }
    catch (err) { return { error: words(err) }; }
  });
  ipcMain.on("page", (e, where) => { const path = HOUSE.pages[where] ?? HOUSE.pages.talk; if (from(e) && path !== undefined && url()) shell.openExternal(url() + path); });
  // compact <-> full: the window's size and whether it may be resized; the full one's size is kept for next time
  ipcMain.handle("mode", (e, m) => {
    if (!from(e)) return null;
    settings.mode = modeOk(m); keep();
    shape(settings, placeOnMode(win.isVisible()));  // the window asks once at its start, shown or not: that is not to show it
    return settings.mode;
  });
  win.on("resized", () => { if (look() === "full") { const [w, h] = win.getSize(); settings.fullSize = [w, h]; keep(); } });
  shape(settings, false);
  ipcMain.handle("save", async (e, v) => {
    if (!from(e)) return null;
    const u = houseUrl(v?.url, HOUSE.connect, TEST), t = tokenOk(v?.token);
    if (!u) return { error: HOUSE.connect.hint };
    if (!t) return { error: "トークンの形が違います。前後の空白や改行がないか見てください。" };
    if (!(await safeStorage.isAsyncEncryptionAvailable())) return { error: "この PC では、トークンを守って置く場所が使えません。しまわずに止めました。" };
    try { await new Server({ url: u, token: t }).view(); } catch (err) { return { error: err.message }; }
    Object.assign(settings, { url: u, secret: await seal(t) }); delete settings.token; secret = t; why = ""; keep();
    await connect();
    return { ok: true };
  });
  ipcMain.on("tell", (e, kind, v) => {
    if (!from(e)) return;
    if (kind === "face") draw(v);
    else if (kind === "up") connect().catch((e) => note("connect-failed", describe(e)));
    else if (kind === "notice") notice(v);
    else if (kind === "count") { counts.add(v); count(); menu(); }
    else if (kind === "waited") { counts.waited(v); count(); menu(); }
    else if (keepTell(settings, kind, v)) keep();
    else if (kind === "pcsound") note("pc-sound", /^[\w ]{1,40}$/.test(v) ? v : "?");
    else if (kind === "login") login.set(!!v);
  });

  // ----- lock, sleep -----

  const pc = (what, more = {}) => send("event", { type: "pc", what, ...more });
  powerMonitor.on("lock-screen", () => { note("power", "lock-screen"); pc("lock"); });
  powerMonitor.on("unlock-screen", () => { note("power", "unlock-screen"); pc("unlock"); });
  powerMonitor.on("suspend", () => { note("power", "suspend"); pc("sleep"); line?.abort(); });
  powerMonitor.on("resume", () => { note("power", "resume"); send("event", { type: "link", up: false, error: "サーバーにつなぎ直しています" }); connect().catch((e) => note("connect-failed", describe(e))); pc("wake"); });
  powerMonitor.on("shutdown", () => note("power", "shutdown"));
  if (TEST) globalThis.test = { pc, powerMonitor, menuItems: () => items(), win, settings, notices: [], saveTo: (p) => { asks.save = async () => ({ canceled: !p, filePath: p }); } };

  // ----- the tray -----

  const picture = (f) => {
    const p = nativeImage.createEmpty();
    for (const s of [1, 1.25, 1.5, 2, 3]) p.addRepresentation({ scaleFactor: s, buffer: png(f.face, Math.round(16 * s), f.asks > 0) });
    return p;
  };
  let parts = null;  // the parts table (GET /api/v1/parts), for the tray's presets; null: an older server or not read yet
  function readParts() { server?.parts().then((p) => { parts = p; menu(); }, () => { parts = null; }); }
  async function usePreset(name) {
    try { parts = await server.useParts({ preset: name }); near.declare(server); notice({ title: "部品の組み合わせ", body: parts.note || "替えました" }); }
    catch (e) { notice({ title: "部品の組み合わせ", body: "替えられませんでした：" + (e.message || "") }); readParts(); }
    menu();
  }
  const items = () => {
    return [
      { label: FACE[face.face] || "", enabled: false },
      { label: "開く", click: () => show() },
      { label: "話す", enabled: ["waiting", "busy"].includes(face.face), click: () => pc("open") },
      { label: "マイクを止める", type: "checkbox", checked: face.muted, click: () => pc("mute", { on: !face.muted }) },
      { type: "separator" },
      { label: "設定（マイク、スピーカーなど）", click: () => { show(); pc("settings"); } },
      { label: "トークンを入れ直す", click: () => { show(); pc("setup"); } },
      ...presetItems(parts, usePreset),
      { type: "separator" },
      { label: counts.line(), enabled: false },
      { label: `${NAME} ${app.getVersion()}`, enabled: false },
      { label: "終わる", click: () => app.quit() },
    ];
  };
  const menu = () => tray?.setContextMenu(Menu.buildFromTemplate(items()));
  function draw(f) {
    const changed = f.face !== face.face || f.asks !== face.asks || f.muted !== face.muted;
    face = f;
    if (!tray || !changed) return;
    tray.setImage(picture(f)); tray.setToolTip(`${NAME} — ${FACE[f.face] || ""}${f.asks ? `（確かめてほしいこと ${f.asks} 件）` : ""}`); menu();
  }
  tray = new Tray(picture(face));
  tray.setToolTip(NAME); menu();
  tray.on("click", () => (win.isVisible() ? win.hide() : show()));

  const notices = new Set();  // kept, or the click is lost with the object
  function notice(n) {
    if (TEST) globalThis.test.notices.push(n);
    if (!Notification.isSupported()) return;
    const x = new Notification({ title: String(n.title).slice(0, 80), body: String(n.body).slice(0, 300), silent: n.kind === "timer" });
    notices.add(x);
    x.on("click", () => { notices.delete(x); show(); }); x.on("close", () => notices.delete(x));
    x.show();
  }

  if (WIN) { login.follow(); shortcuts(); }
  app.on("before-quit", () => { note("before-quit"); quitting = true; line?.abort(); clearTimeout(saving); store.write("counts.json", counts); });
  setInterval(() => note("alive", `rss ${Math.round(process.memoryUsage().rss / 1048576)} MB, window ${win.isDestroyed() ? "gone" : win.isVisible() ? "shown" : "hidden"}`), 10 * 60 * 1000).unref();
  win.webContents.on("did-finish-load", () => { if (showAtStart({ argv: process.argv })) show(); });
  await win.loadURL(ORIGIN + "/ui/index.html");
}

const isLocked = () => { try { return powerMonitor.getSystemIdleState(3600) === "locked"; } catch { return false; } };
function send(channel, m) { if (win && !win.isDestroyed() && !win.webContents.isDestroyed()) win.webContents.send(channel, m); }

// the window's size for its look (rules.mjs MODES), above the tray as before
function shape(settings, place = true) {
  const m = MODES[modeOk(settings.mode)], full = modeOk(settings.mode) === "full";
  const a = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  const [w, h] = full && Array.isArray(settings.fullSize) ? settings.fullSize.map(Number) : [m.width, m.height];
  const size = [Math.max(m.min?.[0] || m.width, Math.min(a.width - 24, w || m.width)), Math.max(m.min?.[1] || m.height, Math.min(a.height - 24, h || m.height))];
  win.setResizable(true);
  win.setMinimumSize(...(m.min || [m.width, m.height]));
  win.setSize(...size);
  win.setResizable(m.resizable);
  win.setSkipTaskbar(!full);  // the full view is a window one comes back to: in the task bar too
  if (place) show();
}

// above the tray, at the edge of the screen's work area
function show() {
  if (!win) return;
  const a = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea, [w, h] = win.getSize();
  win.setPosition(Math.round(a.x + a.width - w - 12), Math.round(a.y + a.height - h - 12));
  win.show(); win.focus();
}

// Started with Windows: one value in HKCU's Run, named by the app's id, so it is the same one wherever the app lies
const login = {
  items: () => app.getLoginItemSettings().launchItems || [],
  item: () => login.items().find((x) => x.name === ID && x.scope === "user"),
  get() { return WIN ? !!this.item()?.enabled : null; },
  set(on) { if (WIN) app.setLoginItemSettings({ openAtLogin: on, name: ID, path: process.execPath, args: ARGS }); },
  // the folder moved: the same value, pointing here. What was switched off in Windows' own list stays off. The value of the id the
  // app had before (APP.before) becomes the value of the id now (startup.mjs).
  follow() {
    for (const step of loginPlan(this.items(), ME, process.execPath)) {
      if (step.set) app.setLoginItemSettings({ openAtLogin: true, ...step.set });
      else app.setLoginItemSettings({ openAtLogin: false, ...step.remove });
    }
  },
};

// Windows shows notices only for an app with a shortcut in the start menu that carries its id. Electron makes that itself,
// named as the exe's product is, and points it at the exe that runs. Ours has the same name, so there is one; those of the names
// this app had (APP.namesBefore, and "Electron" of 0.1.0) go, once the one now is there. A shortcut with the id before
// (APP.before) is written again with the id now: the notices follow the id.
function shortcuts() {
  const dir = join(app.getPath("appData"), "Microsoft", "Windows", "Start Menu", "Programs"), p = join(dir, NAME + ".lnk");
  const read = (f) => { try { return shell.readShortcutLink(f); } catch { return null; } };
  if (shortcutPlan(read(p), null, ME, process.execPath).write) shell.writeShortcutLink(p, existsSync(p) ? "replace" : "create", { target: process.execPath, cwd: dirname(process.execPath), appUserModelId: ID, description: NAME, icon: process.execPath, iconIndex: 0 });
  for (const f of [...APP.namesBefore, "Electron"].map((n) => join(dir, n + ".lnk"))) if (shortcutPlan(read(p), read(f), ME, process.execPath).removeOld) rmSync(f, { force: true });
}
