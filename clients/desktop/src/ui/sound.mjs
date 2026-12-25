// The PC's sound: the microphone to 100 ms pieces, the VAD, the clips out. The voice plays through the same AudioContext
// family as the microphone's page, so that Chromium's echo canceller knows it.
import { apart, pick } from "../core/devices.mjs";

export class Sound {
  // onPc: what the PC plays, in the same pieces, while the microphone is open (where the PC gives it); onPcState: "on" or why not, when it changes
  // mic, speaker: what was chosen ({ id, label } or null). onDevices({ mics, speakers, mic, speaker }): what is there and what is missing
  constructor({ onPiece, onPc = null, onPcState = () => {}, onMic, onDevices, mic = null, speaker = null }) {
    Object.assign(this, { onPiece, onPc, onPcState, pc: null, pcSaid: "", onMic, onDevices, ctx: null, stream: null, want: false, heard: false, probing: false, chosen: { mic, speaker }, micId: "", outId: "", known: null });
  }

  // what is plugged in now, and which of it is used; called at the start, when Windows says it changed, and after a choice
  async look() {
    const all = await navigator.mediaDevices.enumerateDevices();
    const list = (kind) => all.filter((d) => d.kind === kind && d.deviceId && !["default", "communications"].includes(d.deviceId)).map((d) => ({ id: d.deviceId, label: d.label || "（名前なし）" }));
    const mics = list("audioinput"), speakers = list("audiooutput"), m = pick(this.chosen.mic, mics), s = pick(this.chosen.speaker, speakers);
    const usual = all.filter((d) => d.deviceId === "default").map((d) => d.kind + d.groupId).join();  // the usual one is another now
    if (s.id !== this.outId) { this.outId = s.id; await this.ctx?.setSinkId(s.id).catch(() => {}); }
    if (m.id !== this.micId || (!m.id && this.known != null && usual !== this.known)) { this.micId = m.id; if (this.want) { this.close(); await this.open(); } }
    this.known = usual;
    this.onDevices({ mics, speakers, mic: { chosen: this.chosen.mic, missing: m.missing }, speaker: { chosen: this.chosen.speaker, missing: s.missing }, apart: apart(all, this.micId, this.outId) });
  }

  choose(kind, c) { this.chosen[kind] = c; return this.look(); }

  async context() {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      await this.ctx.audioWorklet.addModule("capture-worklet.js");
      if (this.outId) await this.ctx.setSinkId(this.outId).catch(() => {});
    }
    if (this.ctx.state !== "running") await this.ctx.resume();
    return this.ctx;
  }


  // on: the microphone is open; off: its tracks are stopped (Windows shows it as not in use)
  listen(on) { this.heard = on; return this.need(); }
  probe(on) { this.probing = on; return this.need(); }  // for the meter alone: what comes goes nowhere else
  async need() {
    const on = this.heard || this.probing;
    if (on === this.want) return;
    this.want = on;
    if (on) await this.open(); else this.close();
  }

  async open() {
    const turn = this.turn = {};
    const ask = (id) => navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1, ...(id ? { deviceId: { exact: id } } : {}) } });
    let s;
    try {
      try { s = await ask(this.micId); } catch (e) { if (!this.micId || !["OverconstrainedError", "NotFoundError"].includes(e.name)) throw e; s = await ask(""); }  // the chosen one is unplugged: the usual one
      const ctx = await this.context();
      if (turn !== this.turn || !this.want) { s.getTracks().forEach((t) => t.stop()); return; }
      this.stream = s;
      this.src = ctx.createMediaStreamSource(s); this.node = new AudioWorkletNode(ctx, "cp-capture"); this.sink = ctx.createGain(); this.sink.gain.value = 0;
      this.node.port.onmessage = ({ data }) => { if (this.want) this.onPiece(data.pcm, data.db); };
      this.src.connect(this.node); this.node.connect(this.sink); this.sink.connect(ctx.destination);
      s.getTracks()[0].onended = () => { if (this.stream === s) { this.close(); this.onMic("マイクが外れました"); this.retry(); } };
      this.onMic(null);
      this.openPc(turn);
    } catch (e) {
      s?.getTracks().forEach((t) => t.stop());
      if (turn !== this.turn) return;
      this.onMic(e.name === "NotAllowedError" ? "Windows の設定で、マイクが許可されていません" : "マイクが見つかりません");
      this.retry();
    }
  }

  // The PC's own sound (a video, music; Windows' loopback): without it the ears do as before, so nothing here may trouble the microphone.
  // It is only measured (core/other.mjs): not kept, not sent, not played.
  async openPc(turn) {
    if (!this.onPc) return;
    const say = (w) => { if (w !== this.pcSaid) { this.pcSaid = w; this.onPcState(w); } };
    let s;
    try {
      s = await navigator.mediaDevices.getDisplayMedia({ video: { width: 16, height: 16, frameRate: 1 }, audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
      s.getVideoTracks().forEach((t) => t.stop());
      const track = s.getAudioTracks()[0], ctx = await this.context();
      if (!track) throw new DOMException("no sound came with it", "NotFoundError");
      if (turn !== this.turn || !this.want) { track.stop(); return; }
      const src = ctx.createMediaStreamSource(new MediaStream([track])), node = new AudioWorkletNode(ctx, "cp-capture", { channelCount: 1, channelCountMode: "explicit" }), sink = ctx.createGain();
      sink.gain.value = 0;
      node.port.onmessage = ({ data }) => { if (this.want) this.onPc(data.pcm); };
      src.connect(node); node.connect(sink); sink.connect(ctx.destination);
      this.pc = { track, nodes: [src, node, sink] };
      track.onended = () => { if (this.pc?.track === track) { this.closePc(); say("ended"); this.pcAgain = setTimeout(() => { if (turn === this.turn && this.want) this.openPc(turn); }, 5000); } };  // another speaker is in use now
      say("on");
    } catch (e) { s?.getTracks().forEach((t) => t.stop()); say(e.name || "failed"); }
  }

  closePc() {
    clearTimeout(this.pcAgain);
    for (const n of this.pc?.nodes || []) try { n.disconnect(); } catch { /* gone */ }
    if (this.pc) { this.pc.track.onended = null; this.pc.track.stop(); this.pc = null; }
  }

  retry() { clearTimeout(this.again); this.again = setTimeout(() => { if (this.want && !this.stream) this.open(); }, 5000); }

  close() {
    this.turn = null; clearTimeout(this.again); this.closePc();
    for (const n of [this.src, this.node, this.sink]) try { n?.disconnect(); } catch { /* gone */ }
    this.stream?.getTracks().forEach((t) => { t.onended = null; t.stop(); });
    this.stream = this.src = this.node = this.sink = null;
  }

  async decode(bytes) { return (await this.context()).decodeAudioData(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)); }

  // a clip through a gain of its own: starting or stopping in the middle is a short fade (8 ms), not a click
  start(buffer, offset) {
    const c = this.ctx, s = c.createBufferSource(), g = c.createGain();
    s.buffer = buffer; s.connect(g); g.connect(c.destination);
    if (offset) { g.gain.setValueAtTime(0, c.currentTime); g.gain.linearRampToValueAtTime(1, c.currentTime + 0.008); }
    const done = new Promise((r) => { s.onended = r; });
    s.start(0, offset);
    return { done, stop: () => { const t = c.currentTime; try { g.gain.cancelScheduledValues(t); g.gain.setValueAtTime(1, t); g.gain.linearRampToValueAtTime(0, t + 0.008); s.stop(t + 0.01); } catch { /* ended */ } } };
  }

  // to try the speaker: two soft notes
  async chime() {
    const c = await this.context(), t = c.currentTime + 0.02;
    [660, 880].forEach((f, i) => {
      const o = c.createOscillator(), g = c.createGain(), at = t + i * 0.28;
      o.frequency.value = f; g.gain.setValueAtTime(0, at); g.gain.linearRampToValueAtTime(0.22, at + 0.02); g.gain.exponentialRampToValueAtTime(0.001, at + 0.6);
      o.connect(g); g.connect(c.destination); o.start(at); o.stop(at + 0.62);
    });
  }

  // two times three short notes
  async beep() {
    const c = await this.context(), t = c.currentTime + 0.02;
    for (let i = 0; i < 6; i++) {
      const o = c.createOscillator(), g = c.createGain(), at = t + i * 0.22 + (i > 2 ? 0.4 : 0);
      o.frequency.value = 880; g.gain.setValueAtTime(0, at); g.gain.linearRampToValueAtTime(0.2, at + 0.01); g.gain.setValueAtTime(0.2, at + 0.12); g.gain.linearRampToValueAtTime(0, at + 0.15);
      o.connect(g); g.connect(c.destination); o.start(at); o.stop(at + 0.16);
    }
    await new Promise((r) => setTimeout(r, 1950));
  }
}

// the Worker as a function; null when it cannot run here (the ears then go by the level)
export function vad() {
  return new Promise((ok) => {
    const w = new Worker("vad-worker.mjs", { type: "module" }), open = new Map();
    let n = 0;
    const give = (f) => { clearTimeout(t); ok(f); };
    const t = setTimeout(() => give(null), 15000);
    w.onerror = () => give(null);
    w.onmessage = ({ data }) => {
      if (data.ready) give((samples, threshold) => new Promise((yes, no) => { open.set(++n, { yes, no }); w.postMessage({ id: n, samples, threshold }, [samples.buffer]); }));
      else if (data.id == null) give(null);
      else { const p = open.get(data.id); open.delete(data.id); if (data.broken) p?.no(new Error(data.broken)); else p?.yes(data.regions); }
    };
  });
}
