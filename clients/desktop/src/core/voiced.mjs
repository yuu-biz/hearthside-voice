// Is there a voice in it? The vowels of any word repeat themselves 70 to 400 times a second; a key stroke, a click, a knock do not,
// though the VAD takes a run of them for speech now and then. The same rule is on the server (server/hearthside/voiced.py).
export const VOICED = { r: 0.6, range_db: 25, floor_db: -60, pre: 0.95 };

// 16 kHz samples (-1..1) -> for each 20 ms whether it is voiced
export function frames(x, { r = VOICED.r, range_db = VOICED.range_db, floor_db = VOICED.floor_db, pre = VOICED.pre } = {}) {
  const n = Math.floor(x.length / 4), y = new Float32Array(n), as = new Float32Array(n);  // 4 kHz is enough for the pitch
  for (let i = 0; i < n; i++) y[i] = (x[4 * i] + x[4 * i + 1] + x[4 * i + 2] + x[4 * i + 3]) / 4;
  as.set(y);
  if (pre) for (let i = 0, was = 0; i < n; i++) { const v = y[i]; y[i] = v - pre * was; was = v; }  // the thump of the desk is low and slow: without it
  const W = 160, HOP = 80, LO = 10, HI = 57, out = [];
  for (let s = 0; s + W + HI <= n; s += HOP) {
    let mean = 0;
    for (let i = s; i < s + W + HI; i++) mean += y[i];
    mean /= W + HI;
    let e0 = 0;
    for (let i = s; i < s + W; i++) e0 += (y[i] - mean) ** 2;
    let best = 0, el = 0;
    for (let i = s + LO; i < s + LO + W; i++) el += (y[i] - mean) ** 2;
    for (let l = LO; l <= HI; l++) {
      let c = 0;
      for (let i = s; i < s + W; i++) c += (y[i] - mean) * (y[i + l] - mean);
      best = Math.max(best, c / Math.sqrt(e0 * el + 1e-12));
      el += (y[s + l + W] - mean) ** 2 - (y[s + l] - mean) ** 2 || 0;
    }
    let loud = 0;
    for (let i = s; i < s + W; i++) loud += as[i] ** 2;
    out.push({ r: best, db: 10 * Math.log10(e0 / W + 1e-12), loud: 10 * Math.log10(loud / W + 1e-12) });
  }
  const top = out.reduce((m, f) => Math.max(m, f.db), -120);
  return out.map((f) => f.r >= r && f.loud >= floor_db && f.db >= top - range_db);
}

// the voiced milliseconds in it
export const voicedMs = (x, o) => frames(x, o).filter(Boolean).length * 20;
