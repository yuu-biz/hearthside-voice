// the server's API with the token of this PC (contract/README.md). Runs in the main process: the window has neither the
// token nor the network. Errors carry words for the screen, never what was said.
export class ServerError extends Error {
  constructor(status, code, message) { super(message); this.name = "ServerError"; this.status = status; this.code = code; }
}

// text/event-stream -> the objects of its data: lines; comments come as null (the line is alive)
export async function* events(body) {
  const dec = new TextDecoder();
  let buf = "";
  for await (const piece of body) {
    buf += dec.decode(piece, { stream: true });
    let k;
    while ((k = buf.indexOf("\n\n")) >= 0) {
      const part = buf.slice(0, k); buf = buf.slice(k + 2);
      const data = part.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5)).join("\n");
      if (data) yield JSON.parse(data); else yield null;
    }
  }
}

// The paths are the ones of contract/hearthside-api-v1.json (0.3.12; before, the ones under /companion and /companion/desk, which the
// server still answers): test/contract.test.mjs holds this file to it.
export const STREAMS = { chat: "/conversation/chat", tell: "/errands/news/tell", speak: "/conversation/speak" };
// what a clip's address may be: the ones this app asks for (device/clips, timers/<id>/audio), and the ones the server hands over, which may still be
// in the form before 0.3.12 (companion/audio, companion/desk/clips ...: it answers on both)
const CLIP = /^(?:(?:conversation\/audio|device\/clips)\/[\w.-]+|timers\/[\w.-]+\/audio|companion\/(?:audio|desk\/clips|desk\/timers|timers)\/[\w.-]+(?:\/audio)?)(?:\?v=\d+)?$/;

// what a file put with an errand's result may be (hearthside 0.4.9): errands/<id>/files/<n>, as the record hands it over (or under
// companion/, as the server also answers). Only the main process fetches it (main.mjs): images for the activity, any of them to save.
const FILE = /^(?:companion\/)?errands\/[\w.-]+\/files\/\d{1,3}$/;
export const fileOk = (url) => typeof url === "string" && FILE.test(url) && !url.includes("..");

export class Server {
  constructor({ url, token, fetch: f = globalThis.fetch, timeout = 20000 }) {
    this.base = url.replace(/\/+$/, "") + "/api/v1";
    this.auth = { Authorization: "Bearer " + token };
    this.fetch = f; this.timeout = timeout;
  }

  async call(method, path, { json, body, type, signal, timeout = this.timeout } = {}) {
    const limit = timeout ? AbortSignal.timeout(timeout) : null;
    let r;
    try {
      r = await this.fetch(this.base + path, { method, redirect: "error", signal: signal && limit ? AbortSignal.any([signal, limit]) : signal || limit,
        headers: { ...this.auth, ...(json !== undefined ? { "Content-Type": "application/json" } : type ? { "Content-Type": type } : {}) },
        body: json !== undefined ? JSON.stringify(json) : body });
    } catch (e) {
      if (signal?.aborted) throw e;
      throw new ServerError(0, "offline", "サーバーにつながりません");
    }
    if (r.ok) return r;
    let j = null;
    try { j = await r.json(); } catch { /* no words */ }
    const words = { 401: "トークンが違います。入れ直してください。", 403: "このトークンでは使えません（範囲 companion が要ります）。" }[r.status];
    throw new ServerError(r.status, j?.error?.code || "http_" + r.status, words || j?.error?.message || `サーバーが断りました（${r.status}）`);
  }

  async get(path, o) { return (await this.call("GET", path, o)).json(); }
  async post(path, json, o) { return (await this.call("POST", path, { json, ...o })).json(); }
  async put(path, json, o) { return (await this.call("PUT", path, { json, ...o })).json(); }
  async sound(path, wav, signal) { return (await this.call("POST", path, { body: wav, type: "audio/wav", signal, timeout: 60000 })).json(); }

  view() { return this.get("/device"); }
  wake(wav, { early = false, called = false } = {}, signal) { return this.sound(`/device/wake?early=${!!early}${called ? "&called=true" : ""}`, wav, signal); }
  listen(wav, { playing = false, early = false, peek = false, alike = null } = {}, signal) {
    return this.sound(`/conversation/listen?playing=${!!playing}&early=${!!early}${peek ? "&peek=true" : ""}${Number.isFinite(alike) ? "&alike=" + alike : ""}`, wav, signal);
  }
  summon(text) { return this.post("/device/summon", { text }); }
  rest(now = false) { return this.post("/device/rest", { now: !!now }); }
  times(v) { return this.put("/settings", v); }  // the settings kept on the server, for every client (follow_seconds, idle_minutes, reactions)
  character(profile) { return this.put("/character", { profile }); }  // who to talk with (from the next reply on)
  // the conversation and the errands to look back at (the full view): newest first, `limit` before `before` (an epoch, s)
  record({ before = null, limit = 40 } = {}) {
    const q = new URLSearchParams({ limit: String(Math.max(1, Math.min(200, limit | 0 || 40))) });
    if (Number.isFinite(before)) q.set("before", String(before));
    return this.get("/memory/record?" + q);
  }
  // 「会話の記録をリセット」: the one talked with now (profile, as the screen shows it) starts empty; the record is put aside, not deleted
  clearRecord(profile) { return this.post("/memory/record/clear", { profile }); }
  kept() { return this.get("/memory/kept"); }  // the records put aside, newest first (when and how many, nothing of what was said)
  restore(id, profile) { return this.post(`/memory/kept/${encodeURIComponent(id)}/restore`, { profile }); }
  over(spoken) { return this.post("/conversation/over", { spoken }); }
  reacted(text, skipped) { return this.post("/conversation/reacted", { text, ...(skipped ? { skipped } : {}) }); }
  timer(id, state) { return this.post(`/timers/${encodeURIComponent(id)}`, { state }); }
  // はい／中止 to what an errand asks (only with a token that has the mark answers; GET /device says `answers`)
  answer(id, askId, yes) { return this.post(`/errands/${encodeURIComponent(id)}/answer`, { ask_id: String(askId), yes: !!yes }); }
  // the parts table (which part does each role) and moving roles to other parts: a preset's name, or { role: [names] }
  parts() { return this.get("/parts"); }
  useParts({ preset, use } = {}) { return this.put("/parts/use", { ...(preset ? { preset } : {}), ...(use ? { use } : {}) }); }
  // the parts at the client this app runs (all of them, at every connect): -> { parts, at_client: { role: name } }, the roles it does itself
  declareParts(names) { return this.post("/device/parts", { parts: [...names] }); }
  // with its own ears (at_client.stt): the text of an utterance instead of the audio, judged as /device/wake and /conversation/listen judge it
  wakeText(text, seconds, { called = false } = {}) { return this.post("/device/heard", { text: String(text), seconds: +seconds, ...(called ? { called: true } : {}) }); }
  heardText(text, seconds, { playing = false, otherSound = false, alike = null, levelDb = null, speechS = null } = {}) {
    return this.post("/conversation/heard", { text: String(text), seconds: +seconds, playing: !!playing, other_sound: !!otherSound,
      ...(Number.isFinite(alike) ? { alike } : {}), ...(Number.isFinite(levelDb) ? { level_db: levelDb } : {}), ...(Number.isFinite(speechS) ? { speech_s: speechS } : {}) });
  }

  async clip(url) {
    if (!CLIP.test(url) || url.includes("..")) throw new ServerError(0, "bad_clip", "声の場所がおかしいです");
    return new Uint8Array(await (await this.call("GET", "/" + url)).arrayBuffer());
  }

  // a file of an errand's result -> { type, bytes }
  async file(url) {
    if (!fileOk(url)) throw new ServerError(0, "bad_file", "ファイルの場所がおかしいです");
    const r = await this.call("GET", "/" + url, { timeout: 60000 });
    return { type: (r.headers.get("content-type") || "application/octet-stream").split(";")[0].trim().toLowerCase(), bytes: new Uint8Array(await r.arrayBuffer()) };
  }

  async* stream(kind, body, signal) {
    if (!Object.hasOwn(STREAMS, kind)) throw new ServerError(0, "bad_stream", "対応していないイベントの種類です");
    const r = await this.call("POST", STREAMS[kind], { json: body, signal, timeout: 0 });
    for await (const e of events(r.body)) if (e) yield e;
  }

  // what the server tells, for ever: on({ type: "link", up, error }) and its events. Silence for `quiet` ms is a dead line.
  async follow(on, signal, { quiet = 40000, waits = [1000, 2000, 5000, 10000, 30000], refusedWait = 60000, sleep = (ms) => new Promise((r) => setTimeout(r, ms)) } = {}) {
    let k = 0;
    while (!signal.aborted) {
      const line = new AbortController(), stop = () => line.abort();
      signal.addEventListener("abort", stop, { once: true });
      let t, error = null;
      const alive = () => { clearTimeout(t); t = setTimeout(stop, quiet); };
      try {
        alive();
        const r = await this.call("GET", "/events", { signal: line.signal, timeout: 0 });
        k = 0;
        on({ type: "link", up: true });
        for await (const e of events(r.body)) { alive(); if (e) on(e); }
      } catch (e) { error = e instanceof ServerError ? e : null; } finally { clearTimeout(t); signal.removeEventListener("abort", stop); }
      if (signal.aborted) return;
      on({ type: "link", up: false, refused: [401, 403].includes(error?.status), error: error?.message || "サーバーにつながりません" });
      // a refusal: asking again at once does not help, but it does not end the line either (before 0.4.0 it did): a server that has just
      // started may refuse for a moment, and the line must be there when it does not. A minute between tries.
      await sleep([401, 403].includes(error?.status) ? refusedWait : waits[Math.min(k++, waits.length - 1)]);
    }
  }
}
