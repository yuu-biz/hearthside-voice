// The PC's own sound as the Rust side hands it over (16 kHz mono, pieces of 60 ms or so) -> a stream. Nothing playing: silence.
class PcSound extends AudioWorkletProcessor {
  constructor() { super(); this.q = []; this.at = 0; this.held = 0; this.port.onmessage = ({ data }) => { this.q.push(data); this.held += data.length; while (this.held > 4800 && this.q.length > 1) { this.held -= this.q.shift().length; this.at = 0; } }; }
  process(_, [[out]]) {
    for (let i = 0; i < out.length; i++) {
      if (!this.q.length) break;
      out[i] = this.q[0][this.at++];
      if (this.at >= this.q[0].length) { this.held -= this.q.shift().length; this.at = 0; }
    }
    return true;
  }
}
registerProcessor("hs-pc", PcSound);
