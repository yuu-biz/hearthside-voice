// The parts this PC runs itself (hearthside 0.4.23, docs/house-config.md 「アプリの手元の部品」): its own ears, a hearthside-part stt on this PC
// (127.0.0.1 only). The server is told which ones (POST /device/parts) and says which roles are here (at_client) and what the ears are given
// (ears: the character's name and words). With the ears here, an utterance is written down on this PC and only its text goes to the server
// (/device/heard, /conversation/heard), which judges it as it judges the audio. When the part cannot be reached, the server's ears hear that
// utterance (the audio goes as before) and the server is told this PC runs none, until the next connect. Runs in the main process.
import { ServerError } from "./api.mjs";

export const LOCAL = /^http:\/\/(?:127\.0\.0\.1|localhost|\[::1\]):\d{2,5}$/;  // a part of this PC, never another machine's
export const NAME = /^[\w.-]{1,64}$/;

// a WAV of this app (ears.mjs wav(): 16 kHz mono 16-bit) -> { pcm (the bytes of its data), seconds, levelDb (the loudest 50 ms, RMS dBFS) }
export function pcmOf(wav) {
  const v = new DataView(wav.buffer, wav.byteOffset, wav.byteLength);
  const tag = (o) => String.fromCharCode(wav[o], wav[o + 1], wav[o + 2], wav[o + 3]);
  if (wav.length < 12 || tag(0) !== "RIFF" || tag(8) !== "WAVE") throw new Error("not a WAV");
  let rate = 16000;
  for (let o = 12; o + 8 <= wav.length;) {
    const size = v.getUint32(o + 4, true);
    if (tag(o) === "fmt ") rate = v.getUint32(o + 12, true);
    if (tag(o) === "data") {
      const len = Math.min(size, wav.length - o - 8) & ~1;  // whole 16-bit samples
      const pcm = wav.subarray(o + 8, o + 8 + len);
      return { pcm, seconds: Math.round((pcm.length / 2 / rate) * 100) / 100, levelDb: loudest(pcm, rate) };
    }
    o += 8 + size + (size & 1);
  }
  throw new Error("a WAV without data");
}

export function loudest(pcm, rate = 16000) {
  const v = new DataView(pcm.buffer, pcm.byteOffset, pcm.byteLength), frame = Math.round(rate / 20), n = pcm.length >> 1;
  let best = 0;
  for (let i = 0; i < n; i += frame) {
    let sum = 0; const end = Math.min(n, i + frame);
    for (let k = i; k < end; k++) { const x = v.getInt16(k * 2, true); sum += x * x; }
    best = Math.max(best, sum / (end - i));
  }
  return best ? Math.round(20 * Math.log10(Math.sqrt(best) / 32768) * 10) / 10 : -120;
}

// btoa, not Buffer: the Tauri version runs this in the window
const base64 = (bytes) => {
  let s = "";
  for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
  return btoa(s);
};

export class Near {
  // parts: [{ name, kind, url, token }] (house.json parts, with the token read from its file); note(what, words): the app's log (no text)
  constructor(parts = [], { fetch = globalThis.fetch, note = () => {} } = {}) {
    Object.assign(this, { parts, fetch, note, at: {}, ears: null, off: false });
  }

  part(name) { return this.parts.find((p) => p.name === name) || null; }
  hearsHere() { return !this.off && !!this.at.stt && !!this.ears && !!this.part(this.at.stt); }

  // at each connect, and after choosing another character (the ears' words are hers) or moving parts. With no parts nothing is asked
  // (an older server has no /device/parts); a refusal leaves every role to the server.
  async declare(server) {
    this.off = false;
    if (!this.parts.length || !server) { this.at = {}; this.ears = null; return this.at; }
    try {
      const r = await server.declareParts(this.parts.map((p) => p.name));
      this.at = r.at_client || {}; this.ears = r.ears || null;
      this.note("near", Object.keys(this.at).length ? Object.entries(this.at).map(([r, n]) => `${r}: ${n}`).join(", ") : "every role at the server");
    } catch (e) { this.at = {}; this.ears = null; this.note("near-failed", `${e.status || ""} ${e.code || e.message}`); }
    return this.at;
  }

  // what /device/wake (name "wake") or /conversation/listen ("listen") would answer for this utterance
  async hear(server, name, wav, o = {}, signal) {
    if (!this.hearsHere() || o.peek) return server[name](wav, o, signal);  // peek: the server's word lists on its own ears' quick look
    const { pcm, seconds, levelDb } = pcmOf(wav);
    let r;
    try { r = await this.transcribe(pcm, !!o.early, signal); }
    catch (e) {
      if (signal?.aborted || e.code === "stt_replaced") throw e;
      this.note("near-ears-down", `${this.at.stt}: ${e.code || e.message}; the server's ears from now on`);
      this.off = true;
      server.declareParts([]).catch(() => {});
      return server[name](wav, o, signal);
    }
    if (name === "wake") return server.wakeText(r.text, seconds, { called: !!o.called });
    const j = await server.heardText(r.text, seconds, { playing: !!o.playing, otherSound: !!o.otherSound, alike: o.alike, levelDb });
    return { ...j, stt_s: r.stt_s, load_s: r.load_s ?? null };
  }

  async transcribe(pcm, early, signal) {
    const p = this.part(this.at.stt), t0 = Date.now();
    const body = { ...this.ears, pcm: base64(pcm), early };
    let res;
    try {
      res = await this.fetch(p.url + "/v1/stt/transcribe", { method: "POST", signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(60000)]) : AbortSignal.timeout(60000),
        headers: { "Content-Type": "application/json", ...(p.token ? { Authorization: "Bearer " + p.token } : {}) }, body: JSON.stringify(body) });
    } catch (e) { if (signal?.aborted) throw e; throw new ServerError(0, "near_unreachable", "この PC の音声認識につながりません"); }
    const j = await res.json().catch(() => null);
    if (res.status === 409 && /stt_replaced/.test(j?.error?.message || j?.error?.code || "")) throw new ServerError(409, "stt_replaced", "新しい入力があったため中断しました");
    if (!res.ok || typeof j?.text !== "string") throw new ServerError(res.status, "near_failed", "この PC の音声認識が応答しませんでした");
    return { text: j.text, stt_s: Math.round((Date.now() - t0) / 100) / 10, load_s: j.load_s ?? null };
  }
}
