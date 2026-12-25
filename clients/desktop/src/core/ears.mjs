// Cutting what the microphone hears into utterances: the rules of a web page's hands-free talk
// (vad_client in server/hearthside/companion/defaults.py), without a page. push() takes 16 kHz pieces of 100 ms; speech found
// in the last second (Silero in a Worker, else the level against the noise floor) starts and ends an utterance; only that
// part is asked about. Nothing is stored but the last 30 s in memory, and clear() wipes that.
import { VOICED, voicedMs } from "./voiced.mjs";

export const RATE = 16000;
export const RULES = { threshold: 0.5, threshold_playing: 0.8, min_speech_ms: 100, end_silence_ms: 700, pad_ms: 300, max_speech_s: 20, barge_in_ms: 400, barge_in_db: 10,
  early_ms: 200, end_done_ms: 400, end_open_ms: 1200, end_call_ms: 500, peek_ms: 0, merge: false,
  min_voiced_ms: 40, barge_voiced_ms: 80, barge_r: 0.5 };  // a voice in it (voiced.mjs), not key strokes: to be asked about at all; to stop the reading
const EARLY_MAX_MS = 8000;  // while waiting for the call, a longer run of speech (television) is asked about once, not at each breath

export const median = (a) => { const b = [...a].sort((x, y) => x - y); return b.length ? b[b.length >> 1] : -120; };

export function wav(pcm, rate = RATE) {
  const out = new Uint8Array(44 + pcm.length * 2), h = new DataView(out.buffer);
  const w = (o, t) => [...t].forEach((ch, i) => h.setUint8(o + i, ch.charCodeAt(0)));
  w(0, "RIFF"); h.setUint32(4, 36 + pcm.length * 2, true); w(8, "WAVE"); w(12, "fmt "); h.setUint32(16, 16, true); h.setUint16(20, 1, true);
  h.setUint16(22, 1, true); h.setUint32(24, rate, true); h.setUint32(28, rate * 2, true); h.setUint16(32, 2, true); h.setUint16(34, 16, true);
  w(36, "data"); h.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) h.setInt16(44 + i * 2, pcm[i], true);
  return out;
}

export class Ears {
  // out: the player. ask(wav, { playing, early, peek, mode }, signal) -> what the server says of it. vad(samples, threshold) ->
  // Promise of regions in seconds, or null. like(samples, ago) -> how alike an utterance that ended `ago` ms ago and the PC's own sound
  // are (other.mjs), or null: goes with what is asked as `alike`. on: { mode(), unheard(), over(back), heard(result, about), speech(), idle(), bargeIn(), failed(e) }
  constructor({ out, ask, vad = null, like = null, on, now = () => performance.now(), rules = {} }) {
    Object.assign(this, { out, ask, vad, like, on, now, cfg: { ...RULES, ...rules } });
    this.ring = new Float32Array(RATE * 30);
    this.queue = Promise.resolve();
    this.life = 0;  // counts up at each stop: what was asked before is not answered after
    this.running = false;
    this.clear();
  }

  clear() {
    this.ring.fill(0);
    Object.assign(this, { n: 0, vadBusy: false, state: "idle", start: 0, last: 0, speech: 0, barged: false, bargeRun: 0, echo: [], noise: -60, db: -120,
      early: null, called: null, peek: 0, held: false, saidOver: false, playingAtStart: false, mode: null });
  }

  go() { if (!this.running) { this.clear(); this.running = true; } }

  stop() {
    if (!this.running) return;
    this.life++; this.running = false;
    this.dropEarly();
    const back = this.barged || this.held;
    this.clear();
    if (back) this.out.resume();
  }

  push(pcm, db) {
    if (!this.running) return;
    const R = this.ring, L = R.length;
    for (let i = 0; i < pcm.length; i++) R[(this.n + i) % L] = pcm[i];
    this.n += pcm.length; this.db = db;
    this.noise = db < this.noise ? this.noise * 0.7 + db * 0.3 : this.noise * 0.995 + db * 0.005;  // follows the quiet quickly, the loud slowly
    const playing = this.out.playing() && !this.out.paused;
    if (playing && this.state === "idle") { this.echo.push(db); if (this.echo.length > 50) this.echo.shift(); } else if (!playing && !this.out.paused) this.echo = [];
    if (this.vad) {
      if (this.vadBusy) return;  // behind: the next window covers this one
      this.vadBusy = true;
      const W = RATE, samples = new Float32Array(W), end = this.n, life = this.life;
      for (let i = 0; i < W; i++) samples[i] = R[((end - W + i) % L + L) % L];
      this.vad(samples, playing || this.out.reacting ? this.cfg.threshold_playing : this.cfg.threshold).then((regions) => {
        if (life !== this.life) return;
        this.vadBusy = false;
        const base = end - W, r = regions[regions.length - 1];
        const on = !!r && base + r.end * RATE >= end - 2400;  // speech up to the last 150 ms
        this.decide(end, on, r ? base + r.start * RATE : 0, r ? base + r.end * RATE : 0, this.db);
      }, () => { if (life === this.life) { this.vadBusy = false; this.vad = null; } });  // broken: the level does
    } else {
      const on = db > this.noise + 12 && db > -55;
      this.decide(this.n, on, on ? this.n - 1600 : 0, on ? this.n : 0, db);
    }
  }

  decide(end, on, rs, re, db) {
    const c = this.cfg, out = this.out, playing = out.playing() && !out.paused;
    if (on) this.last = Math.max(this.last, re);
    // by level a region is one piece long: what came before counts through `run`
    this.run = on ? (this.run || 0) + 100 : 0;
    if (this.state === "idle" && on && (re - rs >= this.least() * 16 || (!this.vad && this.run >= this.least()))) {
      if (!this.vad) rs = re - this.run * 16;
      const unheard = c.merge && this.on.unheard();  // the reply to the last line is not heard yet: they go on
      this.state = "speaking"; this.mode = this.on.mode(); this.speech = 0; this.bargeRun = 0; this.saidOver = false; this.called = null;
      this.playingAtStart = !unheard && (playing || out.paused); this.dropEarly(); this.peek = c.peek_ms;
      if (unheard && !this.held) { this.held = true; out.hold(); }
      this.start = Math.max(rs - c.pad_ms * 16, this.n - this.ring.length + 1600, 0);
      this.on.speech();
    }
    if (this.state !== "speaking") return;
    if (on) this.speech += 1600;
    const call = this.mode === "wait";
    if (playing && !this.barged) {  // someone speaking over the voice: louder than its echo, for barge_in_ms
      const louder = this.echo.length >= 8 && db >= median(this.echo) + c.barge_in_db;
      this.bargeRun = on && louder ? this.bargeRun + 100 : 0;
      if (this.bargeRun >= c.barge_in_ms && this.voiced(this.n - (this.bargeRun + 200) * 16, this.n, this.over_echo()) >= c.barge_voiced_ms) this.bargeIn();
    }
    // the words so far: 「いや」「待って」, or a line too long for an aizuchi, stop the reading at once
    if (this.playingAtStart && !this.saidOver && c.peek_ms && on && !this.early && this.mode === "talk" && this.speech / 16 >= this.peek && this.speech / 16 < 3000) {
      this.peek = this.speech / 16 + 200;
      const at = this.start, life = this.life;
      this.ask(this.cut(Math.max(at, this.n - 48000), this.n), { playing: true, peek: true, mode: this.mode }).then((j) => {
        if (life !== this.life || this.state !== "speaking" || this.start !== at || !(j.intent === "stop" || (j.intent === "talk" && j.chars >= 8))) return;
        this.bargeIn();
        if (this.barged) this.over();
      }, () => {});
    }
    if (on && this.early && this.last > this.early.at + 1600) this.dropEarly(call);  // spoken on: that was not the end (while waiting, the answer still tells whether it was the call)
    if (end - this.start >= c.max_speech_s * RATE) { this.dropEarly(); this.finish(); return; }
    if (on) return;
    if (c.early_ms && !this.early && end - this.last >= c.early_ms * 16 && this.speech / 16 >= this.least() && !(call && this.speech / 16 > EARLY_MAX_MS) && this.voiced(this.start, this.last) >= c.min_voiced_ms) this.askEarly();
    this.maybeEnd(end);
  }

  // by the level alone a knock is as long as a quick 「うん」
  least() { return this.vad ? this.cfg.min_speech_ms : Math.max(200, this.cfg.min_speech_ms); }

  // what a voice over the reading has to reach: above what is left of the app's own, which is a voice too
  over_echo() { return { r: this.cfg.barge_r, floor_db: this.echo.length >= 3 ? median(this.echo) + this.cfg.barge_in_db : VOICED.floor_db }; }

  // the voiced milliseconds between two places of the ring (o: voiced.mjs)
  voiced(s, e, o) {
    return voicedMs(this.piece(s, e), o);
  }

  piece(s, e) {
    const L = this.ring.length, from = Math.max(0, Math.floor(s), this.n - L), x = new Float32Array(Math.max(0, Math.floor(e) - from));
    for (let i = 0; i < x.length; i++) x[i] = this.ring[(from + i) % L];
    return x;
  }

  // the PC's own sound (a video), or not known (null, and nothing is said of it); not over the reading: then that sound has her voice in it too
  alike(s, e, mode, playing) {
    if (!this.like || mode !== "talk" || playing || this.out.playing()) return {};
    const v = this.like(this.piece(s, e), (this.n - e) / 16);
    return Number.isFinite(v) ? { alike: v } : {};
  }

  bargeIn() { if (!this.barged && this.out.pause()) { this.barged = true; this.on.bargeIn(); } }

  // is the silence long enough to take the turn? By how the text ends, once the early text is here
  maybeEnd(end) {
    const c = this.cfg, e = this.early;
    let need = c.end_silence_ms;
    if (e && e.res && (e.res.action === "send" || e.res.action === "continue")) need = { done: c.end_done_ms, open: c.end_open_ms, call: c.end_call_ms }[e.res.ending] || c.end_silence_ms;
    else if (e && !e.res && !e.failed) need = c.end_silence_ms + 3000;  // its text is on the way: better than asking anew
    if (end - this.last >= need * 16) this.finish();
  }

  // the reading gave way to what is being said (back: it goes on after all)
  over(back) {
    if (back ? !this.saidOver : this.saidOver) return;
    this.saidOver = !back;
    this.on.over(!!back);
  }

  dropEarly(keep) { if (this.early) { if (!keep) this.early.ctrl.abort(); this.early = null; } }

  // once the call is heard in a part, it is heard: what follows is asked about from there, without the call
  from() { return this.called != null ? Math.max(this.start, this.called - 1600) : this.start; }

  askEarly() {
    const e = this.early = { at: this.last, ctrl: new AbortController(), res: null, failed: false }, start = this.start, life = this.life, s = this.from(), z = Math.min(this.n, this.last + this.cfg.pad_ms * 16);
    this.ask(this.cut(s, z), { playing: this.playingAtStart, early: true, mode: this.mode, called: this.called != null, ...this.alike(s, z, this.mode, this.playingAtStart) }, e.ctrl.signal)
      .then((j) => {
        if (life !== this.life) return;
        e.res = j;
        if (j.call && this.called == null && this.state === "speaking" && this.start === start && !(j.text || "").trim()) { this.called = e.at; this.on.speech(); } if (this.barged && j.action === "send" && this.early === e) this.over();
      }, () => { e.failed = true; })
      .then(() => { if (this.early === e && this.state === "speaking") this.maybeEnd(this.n); });
  }

  cut(s, e) {
    const L = this.ring.length, n = Math.max(0, Math.floor(e - s)), pcm = new Int16Array(n);
    for (let i = 0; i < n; i++) pcm[i] = Math.max(-32768, Math.min(32767, this.ring[((Math.floor(s) + i) % L + L) % L] * 32768));
    return wav(pcm);
  }

  finish() {
    const c = this.cfg, s = this.start, e = Math.min(this.n, this.last + c.pad_ms * 16), life = this.life;
    const about = { barged: this.barged || this.held, playing: this.playingAtStart, mode: this.mode, tStop: this.now() - (this.n - this.last) / 16 };
    const from = this.from(), only = this.called != null && this.last <= this.called + 1600;  // the call and nothing after it
    const early = only ? { action: "send", call: true, text: "", ending: "call" } : this.early && this.early.res, called = this.called != null, voiced = this.voiced(s, e), long = e - s >= 4000 && this.speech / 16 >= this.least() && (called || !!early || voiced >= c.min_voiced_ms);
    about.clear = this.barged || (about.playing ? this.voiced(s, e, this.over_echo()) : voiced) >= c.barge_voiced_ms;
    this.early = null; this.called = null; this.held = this.barged = false; this.bargeRun = 0; this.state = "idle"; this.run = 0;
    if (!long) {  // a click, a short knock, key strokes
      if (about.barged) this.out.resume();
      this.on.idle(); return;
    }
    const sound = early ? null : this.cut(from, e), alike = early || !long ? {} : this.alike(from, e, about.mode, about.playing);
    this.queue = this.queue.then(async () => {
      let j = early;
      if (life !== this.life) return;
      if (!j) try { j = await this.ask(sound, { playing: about.playing, mode: about.mode, called, ...alike }); } catch (err) {
        if (life !== this.life) return;
        if (about.barged) this.out.resume();
        this.on.failed(err); this.on.idle(); return;
      }
      if (life === this.life) await this.on.heard(j, about);
    }).catch((err) => this.on.failed(err));
  }
}
