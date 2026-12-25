// The microphone at the AudioContext's rate -> 16 kHz mono, posted in pieces of 100 ms with their level (RMS, dBFS).
// Nothing is stored here.
class Capture extends AudioWorkletProcessor {
  constructor() { super(); this.step = sampleRate / 16000; this.pos = 0; this.prev = 0; this.out = new Float32Array(1600); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    let p = this.pos;
    while (p < ch.length) {  // linear interpolation between the samples around p
      const i = Math.floor(p), f = p - i, a = i - 1 < 0 ? this.prev : ch[i - 1], b = ch[i];
      this.out[this.n++] = f ? a + (b - a) * f : b;
      if (this.n === this.out.length) {
        let sum = 0;
        for (let k = 0; k < this.n; k++) sum += this.out[k] * this.out[k];
        this.port.postMessage({ pcm: this.out, db: 10 * Math.log10(sum / this.n + 1e-12) }, [this.out.buffer]);
        this.out = new Float32Array(1600); this.n = 0;
      }
      p += this.step;
    }
    this.pos = p - ch.length; this.prev = ch[ch.length - 1];
    return true;
  }
}
registerProcessor("cp-capture", Capture);
