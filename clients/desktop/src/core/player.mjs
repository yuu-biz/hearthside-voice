// The clips of a reply, one after another, with the pauses between sentences; pause, go on, drop (the rules of a web
// page that talks). load(url) -> a buffer; start(buffer, offset) -> { done, stop() }: Web Audio in the
// window, a fake in the tests.
export const GAPS = { sentence: 450, comma: 200, paragraph: 700 };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

export class Player {
  constructor({ load, start, now = () => performance.now(), sleep = wait, gaps = GAPS }) {
    Object.assign(this, { load, begin: start, now, sleep, gaps: { ...GAPS, ...gaps } });
    Object.assign(this, { q: [], cur: null, curAt: 0, paused: false, pumping: false, last: null, after: [], reacting: null });
  }

  gap(text) {
    const t = (text || "").trim().replace(/[」』）)】"'”’\s]+$/, "");
    return /[。．！？!?…‥]$/.test(t) ? this.gaps.sentence : /[、，,：:；;]$/.test(t) ? this.gaps.comma : this.gaps.paragraph;
  }

  playing() { return !!(this.cur || this.q.length); }

  // text: the sentence; reply: clips of one reply get pauses between them
  play(url, { text = "", reply = null, onStart = null } = {}) {
    const buf = typeof url === "string" ? this.load(url) : url;  // or the sound itself, loaded before
    buf.catch(() => {});
    this.q.push({ buf, text, reply, onStart });
    this.pump();
  }

  // a sound of listening while the reply is being made: not part of the queue. late(): the reply is here already
  async react(url, late) {
    let b;
    try { b = await this.load(url); } catch { return "failed"; }
    if (this.paused) return "paused";
    if (late() || this.cur || this.reacting) return "late";
    const p = this.begin(b, 0);
    const r = this.reacting = { stop: p.stop, done: p.done.then(() => { if (this.reacting === r) this.reacting = null; }) };
    return null;
  }

  hush() {
    this.q = []; this.paused = false; this.last = null;
    if (this.cur) this.cur.stop();
    if (this.reacting) this.reacting.stop();
    this.drained();
  }

  hold() { this.paused = true; if (this.cur) this.stopCur(); }

  pause() {
    if (!this.playing() || this.paused) return false;
    this.hold();
    return true;
  }

  stopCur() { if (this.q[0]) this.q[0].at = (this.now() - this.curAt) / 1000; this.cur.cut = true; this.cur.stop(); }

  // "sentence": the clip again from its start; "here": from a little before where it stopped (after an aizuchi)
  resume(from = "sentence") {
    if (!this.paused) return;
    const it = this.q[0];
    if (it) it.offset = from === "here" && it.at ? Math.max(0, it.at - 0.3) : 0;
    this.paused = false;
    this.pump();
  }

  then(fn) { if (this.playing()) this.after.push(fn); else fn(); }
  drained() { if (this.cur || this.q.length) return; const f = this.after; this.after = []; f.forEach((x) => x()); }

  async pump() {
    if (this.pumping) return;
    this.pumping = true;
    try {
      while (this.q.length && !this.paused) {
        const it = this.q[0], mine = () => !this.paused && this.q[0] === it;
        let b;
        try { b = await it.buf; } catch (e) { if (this.q[0] === it) { this.q.shift(); this.onBad?.(e); } continue; }  // a clip that does not play is skipped; one dropped meanwhile (hush) is nobody's loss
        if (!mine()) continue;
        const prev = this.last;
        if (prev && it.reply && prev.reply === it.reply && it.offset == null) {
          const until = prev.end + this.gap(prev.text);
          while (this.now() < until && mine()) await this.sleep(Math.min(25, until - this.now()));
          if (!mine()) continue;
        }
        if (this.reacting) { await this.reacting.done; await this.sleep(80); if (!mine()) continue; }
        const off = it.offset || 0;
        try { this.cur = this.begin(b, off); } catch (e) { this.q.shift(); this.onBad?.(e); continue; }
        this.curAt = this.now() - off * 1000;
        if (it.onStart) it.onStart();
        const cur = this.cur;
        await cur.done;
        this.cur = null;
        if (mine() && !cur.cut) { this.q.shift(); this.last = { reply: it.reply, text: it.text, end: this.now() }; }
      }
    } finally { this.pumping = false; this.cur = null; }
    this.drained();
  }
}
