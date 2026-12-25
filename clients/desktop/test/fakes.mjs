import { Brain } from "../src/core/brain.mjs";
import { Player } from "../src/core/player.mjs";

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const until = async (f, ms = 3000) => { const t = Date.now(); while (!f()) { if (Date.now() - t > ms) throw new Error("waited in vain: " + f); await sleep(5); } };

// clips last `length` ms; what was played is kept in .heard
export function player(length = 60) {
  const heard = [];
  const p = new Player({ gaps: { sentence: 10, comma: 5, paragraph: 15 }, load: async (url) => url, start: (url, offset) => {
    heard.push(offset ? `${url}@${offset.toFixed(2)}` : url);
    let end; const done = new Promise((r) => { end = r; });
    const t = setTimeout(end, Math.max(0, length - offset * 1000));
    return { done, stop: () => { clearTimeout(t); end(); } };
  } });
  p.heard = heard;
  return p;
}

// the server, made up: api.replies gives what listen and wake say in turn; api.did is what was asked of it
export function fakeServer(over = {}) {
  const api = { did: [], replies: [], summons: { state: "ready", say: [{ text: "はーい。", url: "ack" }], answer: null, message: null },
    chat: [{ type: "sentence", i: 0, text: "うん。" }, { type: "audio", i: 0, url: "a0" }, { type: "sentence", i: 1, text: "そうだね。" }, { type: "audio", i: 1, url: "a1" }, { type: "done" }], slow: 0 };
  const said = (name) => async (...a) => { api.did.push([name, ...a.filter((x) => !(x instanceof Uint8Array) && !(x instanceof AbortSignal))]); return {}; };
  for (const n of ["rest", "over", "reacted", "timer"]) api[n] = said(n);
  api.view = async () => ({ name: "ルナ", state: "stopped", vad: {}, gaps_ms: {}, follow_seconds: 45, clips: { failed: [{ text: "ごめんね。", url: "failed" }] } });
  api.summon = async (t) => { api.did.push(["summon", t]); return api.summons; };
  api.listen = async (w, o) => { api.did.push(["listen", o]); return api.replies.shift() || { action: "drop" }; };
  api.wake = async (w, o) => { api.did.push(["wake", o]); return api.replies.shift() || { wake: false }; };
  api.stream = async function* (kind, body, signal) {
    api.did.push([kind, body]);
    if (api.fails?.length) throw Object.assign(new Error("x"), { code: api.fails.shift() });
    for (const e of api.chat) { if (api.slow) await sleep(api.slow); if (signal.aborted) return; yield e; }
  };
  return Object.assign(api, over);
}

export function desk({ api = fakeServer(), out = player(), ...more } = {}) {
  const log = { notices: [], counts: [], waits: [], faces: [], beeps: 0, seen: null, mic: null, view: null };
  const host = { changed: (v) => { log.view = v; if (log.faces.at(-1) !== v.face) log.faces.push(v.face); }, mic: (on) => { log.mic = on; }, notice: (n) => log.notices.push(n),
    count: (k) => log.counts.push(k), waited: (ms) => log.waits.push(ms), beep: async () => { log.beeps++; }, seen: (x) => { log.seen = x; } };
  const b = new Brain({ api, player: out, host, ...more });
  return { b, api, out, log, names: () => api.did.map((x) => x[0]) };
}

export const about = (mode, more = {}) => ({ mode, barged: false, playing: false, tStop: performance.now(), ...more });
// 100 ms pieces: loud (a voice) or quiet
export const piece = (db) => { const a = new Float32Array(1600), v = 10 ** (db / 20); for (let i = 0; i < 1600; i++) a[i] = v * Math.SQRT2 * Math.sin(i * 0.3); return a; };
