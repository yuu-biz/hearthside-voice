// window.hearthside for Tauri: the same calls as clients/desktop/src/main/preload.cjs. What Electron's main process decided in
// JavaScript is decided here by the same files (api, near, counts, rules, log); what needs Windows is asked of the Rust side (src/*.rs)
// by invoke(). The token is not here: Rust keeps it and puts it on each request, to the one server it is for.
import { fileOk, Server } from "../core/api.mjs";
import { Counts } from "../core/counts.mjs";
import { choice } from "../core/devices.mjs";
import { words as finishWords } from "../core/finish.mjs";
import { Near } from "../core/near.mjs";
import { describe, LinkNote } from "../main/log.mjs";
import { callOk, houseUrl, keepTell, mode as modeOk, MODES, presetItems, saveName, theme as themeOk, token as tokenOk } from "../main/rules.mjs";

const { invoke } = window.__TAURI__.core;
const NAME = "hearthside";
let HOUSE = null;  // house.json over the app's own values, settled by Rust (rules/src/lib.rs), from start() on
const FACE = { setup: "つなぐ準備", offline: "つながっていません", locked: "ロック中", muted: "聞いていません", nomic: "マイクが使えません", waiting: "待っています", busy: "GPU が空くのを待っています", waking: "準備しています",
  listening: "聞いています", hearing: "聞いています", thinking: "考えています", speaking: "話しています" };
const note = (event, detail = "") => { invoke("note", { event, detail: String(detail) }).catch(() => {}); };
addEventListener("error", (e) => note("uncaught-exception", describe(e.error ?? e.message)));
addEventListener("unhandledrejection", (e) => note("unhandled-rejection", describe(e.reason)));

// ----- fetch, through Rust: only the path goes over; the address and the token are Rust's -----

let n = 0;
const run = Math.random().toString(36).slice(2);  // a page loaded again does not meet the ids of the one before
const NEAR = "http://near.invalid/";  // a part of this PC, by its name: where it is, and its token, are Rust's
const viaRust = (trial) => async (url, { method = "GET", headers = {}, body, signal } = {}) => {
  const u = new URL(url), id = `${run}-${++n}`;
  signal?.throwIfAborted();
  const stop = () => { invoke("http_cancel", { id }).catch(() => {}); };
  const over = () => signal?.removeEventListener("abort", stop);
  signal?.addEventListener("abort", stop, { once: true });
  try {
    const r = await invoke("http", body == null ? new Uint8Array() : typeof body === "string" ? new TextEncoder().encode(body) : body,
      { headers: { "x-id": id, "x-method": method, "x-path": u.pathname + u.search, "x-type": headers["Content-Type"] || "", "x-trial": trial ? "1" : "", "x-near": url.startsWith(NEAR) ? u.pathname.split("/")[1] : "" } });
    const stream = new ReadableStream({
      async pull(c) {
        try {
          const b = new Uint8Array(await invoke("http_read", { id }));
          if (b.length) c.enqueue(b); else { over(); c.close(); }
        } catch (e) { over(); c.error(signal?.aborted ? signal.reason : new TypeError(String(e))); }
      },
      cancel() { over(); stop(); },
    }, { highWaterMark: 0 });
    return new Response([204, 205, 304].includes(r.status) ? null : stream, { status: r.status, headers: { "content-type": r.type } });
  } catch (e) { over(); throw signal?.aborted ? signal.reason : new TypeError(String(e)); }
};

// ----- the PC's own sound: WebView2 has no way to hand it over without asking, so Rust takes it (WASAPI) and it comes back as a stream -----

let pcSound = null;  // { id, piece(b64), end(why) }: the stream that is open
navigator.mediaDevices.getDisplayMedia = async () => {
  let id;
  try { id = await invoke("pc_sound_open"); } catch (e) { throw new DOMException(String(e), "NotFoundError"); }
  const ctx = new AudioContext({ sampleRate: 16000 });
  await ctx.audioWorklet.addModule("/host/pc-worklet.js");
  const node = new AudioWorkletNode(ctx, "hs-pc", { numberOfInputs: 0, outputChannelCount: [1] }), out = new MediaStreamAudioDestinationNode(ctx, { channelCount: 1 });
  node.connect(out);
  const [track] = out.stream.getAudioTracks(), stop = track.stop.bind(track);
  let going = true;
  track.stop = () => { if (going) { going = false; invoke("pc_sound_close").catch(() => {}); } stop(); ctx.close().catch(() => {}); };
  pcSound = { id,
    piece(b64) { if (!going) return; const s = atob(b64), x = new Float32Array(s.length >> 1); for (let i = 0; i < x.length; i++) x[i] = ((s.charCodeAt(2 * i) | s.charCodeAt(2 * i + 1) << 8) << 16 >> 16) / 32767; node.port.postMessage(x, [x.buffer]); },
    end(why) { if (going) { note("pc-sound-ended", why); track.stop(); track.dispatchEvent(new Event("ended")); } } };  // another speaker is in use now
  return out.stream;
};

// ----- the window out of sight: WebView2 goes on as if it were seen (the ears need that), so the drawing asks here -----

let seen = true;
Object.defineProperty(document, "hidden", { get: () => !seen });
const sight = (now) => { const back = now && !seen; seen = now; if (back) { const f = window.app?.full; if (f?.on) f.load(false); } };  // what came meanwhile

// ----- the edge to take hold of: Windows gives this frameless window 8 px at its sides, outside of what is seen, but 4 px at the top -----

const EDGES = [["n", { left: "0", right: "0", height: "8px", cursor: "ns-resize" }], ["nw", { left: "0", width: "12px", height: "12px", cursor: "nwse-resize" }], ["ne", { right: "0", width: "12px", height: "12px", cursor: "nesw-resize" }]].map(([edge, style]) => {
  const e = document.createElement("div");
  e.dataset.edge = edge; e.hidden = true; Object.assign(e.style, { position: "fixed", top: "0", zIndex: "9", ...style }); e.style.setProperty("-webkit-app-region", "no-drag");
  e.addEventListener("pointerdown", (ev) => { if (ev.button === 0) invoke("resize", { edge }).catch((x) => note("resize-failed", x)); });
  document.body.append(e);
  return e;
});

// ----- what main.mjs does, on this side -----

let settings = {}, counts = new Counts(), server = null, line = null, why = "", face = { face: "offline", muted: false, asks: 0 }, parts = null, info = {};
let toStream = () => {}, toEvent = () => {};
const open = new Map();
const keep = () => { invoke("keep", { name: "settings.json", value: settings }).catch((e) => note("keep-failed", e)); };
const keepCounts = () => { invoke("keep", { name: "counts.json", value: counts.toJSON() }).catch((e) => note("keep-failed", e)); menu(); };
const url = () => houseUrl(settings.url, HOUSE.connect) || HOUSE.connect.url;
let near = new Near([], { note });
const words = (e) => ({ message: e?.message || "うまくいきませんでした", code: e?.code, status: e?.status });
const refused = { error: { message: "できない頼みです", code: "refused" } }, notYet = { error: { message: "つなぐ準備がまだです", code: "setup" } };

function connect() {
  line?.abort(); line = null;
  server = info.ready ? new Server({ url: url(), token: "-", fetch: viaRust(false) }) : null;
  if (!server) { note("connect", "no token: nothing to connect"); return; }
  line = new AbortController();
  const links = new LinkNote(), s = server; note("connect", `to ${url()}`);
  readParts(); near.declare(s);
  s.follow((e) => { if (e.type === "link") { const l = links.feed(e); if (l) note("link", l); if (e.up) near.declare(s); } toEvent(e); }, line.signal)
    .then(() => note("link", "the line ended (aborted, or the app is ending)"), (e) => note("link-failed", describe(e)));
}

const pc = (what, more = {}) => toEvent({ type: "pc", what, ...more });
const TRAY = { talk: () => pc("open"), mute: () => pc("mute", { on: !face.muted }), settings: () => { invoke("show"); pc("settings"); }, setup: () => { invoke("show"); pc("setup"); } };
// what Rust says: a piece of the PC's sound, the window shown or hidden, Windows locked or slept, the tray's menu
window.__hearthside = ({ power, menu: id, pc: x, seen: now }) => {
  if (x) { if (x.id === pcSound?.id) { if (x.piece) pcSound.piece(x.piece); else pcSound.end(x.end); } }
  else if (now != null) sight(now);
  else if (power === "lock" || power === "unlock") pc(power);
  else if (power === "suspend") { pc("sleep"); line?.abort(); }
  else if (power === "resume") { toEvent({ type: "link", up: false, error: "サーバーにつなぎ直しています" }); connect(); pc("wake"); }
  else if (id?.startsWith("preset:")) usePreset(id.slice(7));
  else if (id) TRAY[id]?.();
};

function readParts() { server?.parts().then((p) => { parts = p; menu(); }, () => { parts = null; }); }
async function usePreset(name) {
  try { parts = await server.useParts({ preset: name }); near.declare(server); notice({ title: "部品の組み合わせ", body: parts.note || "替えました" }); }
  catch (e) { notice({ title: "部品の組み合わせ", body: "替えられませんでした：" + (e.message || "") }); readParts(); }
  menu();
}
const items = () => [
  { id: "face", label: FACE[face.face] || "", enabled: false },
  { id: "open", label: "開く" },
  { id: "talk", label: "話す", enabled: ["waiting", "busy"].includes(face.face) },
  { id: "mute", label: "マイクを止める", checked: !!face.muted },
  {},
  { id: "settings", label: "設定（マイク、スピーカーなど）" },
  { id: "setup", label: "トークンを入れ直す" },
  ...presetItems(parts, () => {}).map((x) => ({ id: "presets", label: x.label, items: x.submenu.map((y, i) => ({ id: "preset:" + presetNames()[i], label: y.label, checked: y.checked })) })),
  {},
  { id: "counts", label: counts.line(), enabled: false },
  { id: "version", label: `${NAME} ${info.version}`, enabled: false },
  { id: "quit", label: "終わる" },
];
const presetNames = () => ["home", ...Object.keys(parts?.presets || {}).filter((x) => x !== "home").sort()].filter((x) => parts?.presets?.[x]);  // the order of presetItems
const tip = () => `${NAME} — ${FACE[face.face] || ""}${face.asks ? `（確かめてほしいこと ${face.asks} 件）` : ""}`;
const menu = () => { invoke("tray", { items: items(), face: face.face, mark: face.asks > 0, tip: tip() }).catch((e) => note("tray-failed", e)); };
const notice = (x) => { invoke("notice", { title: String(x.title).slice(0, 80), body: String(x.body).slice(0, 300), silent: x.kind === "timer" }).catch((e) => note("notice-failed", e)); };

async function shape() {
  const m = MODES[modeOk(settings.mode)], full = modeOk(settings.mode) === "full", [w, h] = full && Array.isArray(settings.fullSize) ? settings.fullSize.map(Number) : [m.width, m.height];
  for (const e of EDGES) e.hidden = !m.resizable;
  await invoke("shape", { width: w || m.width, height: h || m.height, min: m.min || [m.width, m.height], resizable: m.resizable, taskbar: full });
}
let sizing;
addEventListener("resize", () => { clearTimeout(sizing); sizing = setTimeout(() => { if (modeOk(settings.mode) === "full") { settings.fullSize = [innerWidth, innerHeight]; keep(); } }, 500); });

// the microphone's permission is set by Rust at the start (main.rs, open_window); the names of the devices are there from then on
async function allowed() {
  const p = await navigator.permissions.query({ name: "microphone" });
  if (p.state !== "granted" && !await Promise.race([new Promise((r) => { p.onchange = () => r(true); }), new Promise((r) => { setTimeout(r, 1500, false); })])) note("microphone", "not allowed yet: the devices have no names");
}

let shaped = false;
window.hearthside = {
  async start() {
    info = await invoke("boot");
    seen = info.seen !== false;
    HOUSE = info.house; near = new Near(HOUSE.parts.map((name) => ({ name, kind: "stt", url: NEAR + name, token: "" })), { note, fetch: viaRust(false) });
    await allowed();
    settings = info.settings; counts = new Counts(info.counts); why = info.why;
    menu();
    return { mode: modeOk(settings.mode), look: themeOk(settings.look), seen: settings.seen || [], muted: !!settings.muted, mic: choice(settings.mic), speaker: choice(settings.speaker), finish: finishWords(settings.finish), url: url(),
      pages: Object.keys(HOUSE.pages), setup: !info.ready, why, locked: info.locked, version: info.version, login: info.login };
  },
  async call(id, name, args) {
    if (!callOk(name, args)) return refused;
    if (!server) return notYet;
    const c = new AbortController(); open.set(id, c);
    try {
      const value = name === "wake" || name === "listen" ? await near.hear(server, name, args[0], args[1], c.signal) : await server[name](...args);
      if (name === "parts" || name === "useParts") { parts = value; menu(); }
      if (name === "useParts" || name === "character") near.declare(server);
      return { value };
    } catch (e) { return { error: words(e) }; } finally { open.delete(id); }
  },
  async stream(id, kind, body) {
    if (!server) { toStream({ id, ...notYet }); return; }
    const c = new AbortController(); open.set(id, c);
    try { for await (const event of server.stream(kind, body, c.signal)) toStream({ id, event }); toStream({ id, end: true }); }
    catch (e) { toStream(c.signal.aborted ? { id, end: true } : { id, error: words(e) }); } finally { open.delete(id); }
  },
  cancel(id) { open.get(id)?.abort(); open.delete(id); },
  onStream(f) { toStream = f; },
  onEvent(f) { toEvent = f; },
  tell(kind, v) {
    if (kind === "face") { const same = v.face === face.face && v.asks === face.asks && v.muted === face.muted; face = v; if (!same) menu(); }
    else if (kind === "up") connect();
    else if (kind === "notice") notice(v);
    else if (kind === "count") { counts.add(v); keepCounts(); }
    else if (kind === "waited") { counts.waited(v); keepCounts(); }
    else if (keepTell(settings, kind, v)) keep();
    else if (kind === "pcsound") note("pc-sound", /^[\w ]{1,40}$/.test(v) ? v : "?");
    else if (kind === "login") invoke("login", { on: !!v }).catch((e) => note("login-failed", e));
  },
  async save(v) {
    const u = houseUrl(v?.url, HOUSE.connect), t = tokenOk(v?.token);
    if (!u) return { error: HOUSE.connect.hint };
    if (!t) return { error: "トークンの形が違います。前後の空白や改行がないか見てください。" };
    try { await invoke("trial", { url: u, token: t }); await new Server({ url: u, token: "-", fetch: viaRust(true) }).view(); } catch (e) { return { error: e.message || String(e) }; }
    try { await invoke("adopt"); } catch { return { error: "この PC では、トークンを守って置く場所が使えません。しまわずに止めました。" }; }
    settings.url = u; info.ready = true; why = ""; connect();
    return { ok: true };
  },
  hide() { invoke("hide"); },
  page(where) { invoke("page", { name: String(where ?? "") }).catch((e) => note("page-failed", e)); },  // of the house (house.json pages), in the browser
  async mode(m) { settings.mode = modeOk(m); if (shaped) keep(); shaped = true; await shape(); return settings.mode; },
  async keepFile(path, name) {
    if (!fileOk(path)) return refused;
    if (!server) return notYet;
    try {
      const { bytes } = await server.file(path), saved = await invoke("save_file", bytes, { headers: { "x-name": encodeURIComponent(saveName(name)) } });
      return saved ? { saved } : { canceled: true };
    } catch (e) { return { error: words(e) }; }
  },
};
window.hearthsideHost = { items, tip };  // for the test
