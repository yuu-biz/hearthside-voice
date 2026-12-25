// Is what the microphone heard the sound this PC is playing (a video, music), or a voice in the room? The PC's own output (its
// loopback, ui/sound.mjs) and the utterance are compared by how the energy of eight bands moves over time: a video heard back moves as
// the output did, whatever the room and the microphone made of it; a voice in the room does not. Only those energies are kept, the last
// 30 s of them, in memory; nothing of the PC's sound leaves this file but two numbers. Tested without a page: test/other.test.mjs
const RATE = 16000, HOP = 320, SIZE = 512;  // 20 ms steps
const EDGES = [150, 300, 500, 800, 1200, 1800, 2700, 4000, 6000].map((hz) => Math.round(hz * SIZE / RATE)), B = EDGES.length - 1;
const KEEP = 1500, FLOOR = -75;
export const OTHER = { floor_db: -55, share: 0.3, min_s: 1.0, before_ms: 300, after_ms: 500, part_s: 1.2, quiet: 0.1, someone: 0.6 };  // sounding: louder than this in this share of the utterance; how much of it at least; how far apart the two may lie; the parts looked at one by one, and what is so unlike that someone speaks there

const HANN = Float64Array.from({ length: SIZE }, (_, i) => 0.5 - 0.5 * Math.cos(2 * Math.PI * i / SIZE));
const COS = Float64Array.from({ length: SIZE / 2 }, (_, i) => Math.cos(2 * Math.PI * i / SIZE)), SIN = Float64Array.from({ length: SIZE / 2 }, (_, i) => -Math.sin(2 * Math.PI * i / SIZE));
const re = new Float64Array(SIZE), im = new Float64Array(SIZE);

function fft() {
  for (let i = 1, j = 0; i < SIZE; i++) {
    let bit = SIZE >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) { const t = re[i]; re[i] = re[j]; re[j] = t; }  // im is all 0 still
  }
  for (let len = 2; len <= SIZE; len <<= 1) for (let i = 0, step = SIZE / len; i < SIZE; i += len) for (let k = 0; k < len / 2; k++) {
    const a = i + k, b = a + len / 2, c = COS[k * step], s = SIN[k * step], x = re[b] * c - im[b] * s, y = re[b] * s + im[b] * c;
    re[b] = re[a] - x; im[b] = im[a] - y; re[a] += x; im[a] += y;
  }
}

// one step of 16 kHz sound (SIZE samples from `at`) -> its B band energies in dB into out[to...]
function step(pcm, at, out, to) {
  for (let i = 0; i < SIZE; i++) { re[i] = pcm[at + i] * HANN[i]; im[i] = 0; }
  fft();
  for (let b = 0; b < B; b++) {
    let e = 0;
    for (let k = EDGES[b]; k < EDGES[b + 1]; k++) e += re[k] * re[k] + im[k] * im[k];
    out[to + b] = Math.max(FLOOR, 10 * Math.log10(e / (SIZE * SIZE / 8) + 1e-12));
  }
}

export function bands(pcm) {
  const n = Math.max(0, Math.floor((pcm.length - SIZE) / HOP) + 1), out = new Float32Array(n * B);
  for (let i = 0; i < n; i++) step(pcm, i * HOP, out, i * B);
  return out;
}

export class Other {
  constructor(o = {}) { this.o = { ...OTHER, ...o }; this.clear(); }

  clear() { this.ring = new Float32Array(KEEP * B).fill(FLOOR); this.n = 0; this.tail = new Float32Array(0); this.at = -Infinity; }

  // what the PC played, in pieces of 16 kHz as the microphone's come; at: now, in ms
  push(pcm, at) {
    const x = new Float32Array(this.tail.length + pcm.length);
    x.set(this.tail); x.set(pcm, this.tail.length);
    let i = 0;
    for (; i + SIZE <= x.length; i += HOP) step(x, i, this.ring, (this.n++ % KEEP) * B);
    this.tail = x.slice(i); this.at = at;
  }

  // an utterance (16 kHz) that ended `ago` ms before now -> { sound: the PC was sounding meanwhile, alike: 0..1 or null (too short to
  // say, or no sound) }; null: the PC's sound is not known
  judge(pcm, ago, at) {
    if (at - this.at > 1000 || this.n < 50) return null;  // no loopback, or it stopped coming
    const mic = bands(pcm), m = mic.length / B, o = this.o, end = this.n - Math.round(ago / 20), from = end - m;
    if (m < 1) return null;
    const y = (i, b) => (i < 0 || i >= this.n || i < this.n - KEEP ? FLOOR : this.ring[(i % KEEP) * B + b]);
    let on = 0;
    for (let i = 0; i < m; i++) { let e = 0; for (let b = 0; b < B; b++) e += 10 ** (y(from + i, b) / 10); if (10 * Math.log10(e) > o.floor_db) on++; }
    if (on < m * o.share) return { sound: false, alike: null };
    if (m * 0.02 < o.min_s) return { sound: true, alike: null };
    // how alike the steps a..z of the utterance and what was played `lag` steps later are: the correlation of the bands' movement
    const like = (a, z, lag) => {
      let xx = 0, yy = 0, xy = 0; const n = z - a;
      for (let b = 0; b < B; b++) {
        let sx = 0, sy = 0, qx = 0, qy = 0, q = 0;
        for (let i = a; i < z; i++) { const u = mic[i * B + b], v = y(from + lag + i, b); sx += u; sy += v; qx += u * u; qy += v * v; q += u * v; }
        xx += qx - sx * sx / n; yy += qy - sy * sy / n; xy += q - sx * sy / n;
      }
      return xx > 0 && yy > 0 ? xy / Math.sqrt(xx * yy) : 0;
    };
    let best = 0, at0 = 0;
    for (let lag = -Math.round(o.after_ms / 20); lag <= Math.round(o.before_ms / 20); lag++) { const r = like(0, m, lag); if (r > best) { best = r; at0 = lag; } }
    // a video goes on and on, and someone speaks in the middle of it: the least alike part says so, however alike the whole is
    const w = Math.round(o.part_s * 50), power = (i) => { let e = 0; for (let b = 0; b < B; b++) e += 10 ** (mic[i * B + b] / 10); return e; };
    if (m > w * 1.5) {
      let all = 0; for (let i = 0; i < m; i++) all += power(i) / m;
      for (let a = 0; a + w <= m; a += w >> 2) {
        let e = 0; for (let i = a; i < a + w; i++) e += power(i) / w;
        if (e < all * o.quiet) continue;  // a pause: nobody speaks there
        const r = Math.max(like(a, a + w, at0), like(a, a + w, at0 - 1), like(a, a + w, at0 + 1));
        if (r < o.someone) best = Math.min(best, r);
      }
    }
    return { sound: true, alike: Math.max(0, Math.round(best * 100) / 100) };
  }
}
