// Numbers only, by day: how often it woke, was told "not called", was spoken over, and how long the answers took. No
// sound, no words, no times of day.
export const KINDS = ["woke", "not_called", "missed", "barge_in", "turn", "busy", "failed", "finished"];
const KEEP_DAYS = 60, WAITS = 300;
export const dayOf = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export class Counts {
  constructor(saved = {}, today = dayOf) {
    this.today = today; this.days = {};
    for (const [d, v] of Object.entries(saved && typeof saved === "object" ? saved : {})) {
      if (!/^\d{4}-\d\d-\d\d$/.test(d) || !v) continue;
      this.days[d] = Object.fromEntries(KINDS.map((k) => [k, Math.max(0, Math.floor(+v[k] || 0))]));
      this.days[d].wait_ms = (Array.isArray(v.wait_ms) ? v.wait_ms : []).filter(Number.isFinite).slice(-WAITS);
    }
  }
  day() { return this.days[this.today()] ||= { ...Object.fromEntries(KINDS.map((k) => [k, 0])), wait_ms: [] }; }
  add(kind) { if (KINDS.includes(kind)) this.day()[kind]++; }
  waited(ms) { if (Number.isFinite(ms) && ms >= 0) { const w = this.day().wait_ms; w.push(Math.round(ms)); if (w.length > WAITS) w.shift(); } }
  toJSON() { return Object.fromEntries(Object.entries(this.days).sort().slice(-KEEP_DAYS)); }
  // one line for the tray's menu
  line() {
    const d = this.day(), w = [...d.wait_ms].sort((a, b) => a - b);
    return `今日: 起きた ${d.woke}・呼んでない ${d.not_called}・起きなかった ${d.missed}・割り込み ${d.barge_in}` + (w.length ? `・返事まで ${(w[w.length >> 1] / 1000).toFixed(1)} 秒` : "");
  }
}
