// What the app allows, without Electron, so that it can be tested.
import { posix } from "node:path";
import { fileOk } from "../core/api.mjs";
import { CALLS } from "../core/calls.mjs";
import { choice } from "../core/devices.mjs";
import { words as finishWords } from "../core/finish.mjs";

export const ORIGIN = "app://panel";
export { CALLS };
// the two looks of the window: compact (the small panel above the tray) and full (the conversation and the errands side by side)
export const MODES = { compact: { width: 344, height: 430, resizable: false }, full: { width: 920, height: 640, resizable: true, min: [640, 420] } };
export const mode = (m) => (Object.hasOwn(MODES, m) ? m : "compact");
// how the window looks: light or dark as the web page has it (system, light, dark), and a set of soft colours
export const THEMES = ["system", "light", "dark"];
export const PALETTES = ["midori", "sakura", "sora", "fuji", "momo"];
export const theme = (v) => ({ theme: THEMES.includes(v?.theme) ? v.theme : "system", palette: PALETTES.includes(v?.palette) ? v.palette : "midori" });
const MAX_SOUND = 2 << 20;
const TYPES = { ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8", ".wasm": "application/wasm", ".gguf": "application/octet-stream" };

// where the house may be: `connect` is the rule of defaults.mjs (or the house's own): https for the hosts it names (a name that starts
// with a dot is a domain, "*" is any host), http for the hosts it names exactly; for tests, http on this machine too
export function houseUrl(text, connect, local = false) {
  let u;
  try { u = new URL(String(text)); } catch { return null; }
  if (u.username || u.password || u.search || u.hash || u.pathname !== "/") return null;
  const host = u.hostname;
  if (u.protocol === "https:" && connect.https.some((h) => h === "*" || (h.startsWith(".") ? host.endsWith(h) : host === h))) return u.origin;
  if (u.protocol === "http:" && (connect.http.includes(host) || (local && host === "127.0.0.1"))) return u.origin;
  return null;
}

// where an app set to `saved` is to be set now: the house's address when `saved` is one the house moved from (house.json
// connect.moved_from), else null (it stays as it is: the owner's own choice is not changed)
export function moved(saved, connect) {
  const origin = (x) => { try { return new URL(String(x)).origin; } catch { return null; } };
  const from = saved ? origin(saved) : null, to = houseUrl(connect.url, connect, true);
  return from && from !== "null" && to && to !== from && (connect.moved_from || []).map(origin).includes(from) ? to : null;
}

export const token = (t) => (typeof t === "string" && /^[\w.~+/=-]{16,200}$/.test(t) ? t : null);

// app://panel/ui/… and /core/… -> { path (below src/), type }, or null
export function page(url) {
  let u;
  try { u = new URL(url); } catch { return null; }
  if (u.protocol !== "app:" || u.host !== "panel") return null;
  const p = posix.normalize(decodeURIComponent(u.pathname)), type = TYPES[posix.extname(p)];
  return type && /^\/(ui|core)\/[\w./-]+$/.test(p) && !p.includes("..") ? { path: p.slice(1), type } : null;
}

// an errand's file as the window shows it: app://panel/files/errands/<id>/files/<n> -> the server's errands/<id>/files/<n>, or null. Only
// images are drawn so (main.mjs refuses the rest): what the server sent is shown as a picture, never as a page.
export const IMAGES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
export function shownFile(url) {
  let u;
  try { u = new URL(url); } catch { return null; }
  if (u.protocol !== "app:" || u.host !== "panel" || u.search || u.hash || !u.pathname.startsWith("/files/")) return null;
  const p = u.pathname.slice("/files/".length);
  return fileOk(p) ? p : null;
}

// the name to save a file under, on Windows too: the last part of what the server said, without the signs a file name may not have
export function saveName(name) {
  const last = String(name ?? "").split(/[\\/]/).pop().replace(/[<>:"|?*\u0000-\u001f]/g, "_").replace(/[. ]+$/, "").slice(0, 120);
  return /^(con|prn|aux|nul|com\d|lpt\d)(\.|$)/i.test(last) || !last ? "file" + (last ? "_" + last : "") : last;
}

export const own = (url) => typeof url === "string" && url.startsWith(ORIGIN + "/ui/");

export function mayUse(permission, url, details = {}) {
  if (!own(url)) return false;
  if (permission === "media") return details.mediaTypes ? details.mediaTypes.length > 0 && details.mediaTypes.every((t) => t === "audio") : details.mediaType === "audio";
  return permission === "speaker-selection" || permission === "display-capture";  // the PC's own sound (main.mjs hands over that and the window itself, never the screen)
}

export function callOk(name, args) {
  if (!Object.hasOwn(CALLS, name) || !Array.isArray(args) || args.length > CALLS[name]) return false;
  if (name === "wake" || name === "listen") return args[0] instanceof Uint8Array && args[0].length <= MAX_SOUND && (args[1] === undefined || typeof args[1] === "object");
  return JSON.stringify(args).length < 20000;
}

// the tells that only change what is kept (settings); true when it was one of them (the caller then saves)
export function keepTell(settings, kind, v) {
  if (kind === "seen") settings.seen = Array.isArray(v) ? v.filter((x) => typeof x === "string").slice(-200) : [];
  else if (kind === "muted") settings.muted = !!v;
  else if (kind === "mic" || kind === "speaker") settings[kind] = choice(v);
  else if (kind === "finish") settings.finish = finishWords(v);
  else if (kind === "look") settings.look = theme(v);
  else return false;
  return true;
}

// the tray's presets of the parts (GET /api/v1/parts): one item each, the one in use checked; [] when the house has none to choose
export function presetItems(parts, use) {
  const names = Object.keys(parts?.presets || {});
  if (names.length < 2) return [];
  const label = (n) => (n === "home" ? "いつもの" : n);
  return [{ label: "部品の組み合わせ", submenu: ["home", ...names.filter((n) => n !== "home").sort()].filter((n) => names.includes(n))
    .map((n) => ({ label: label(n), type: "radio", checked: parts.preset === n, click: () => use(n) })) }];
}
