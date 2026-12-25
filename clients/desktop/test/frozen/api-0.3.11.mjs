// A frozen copy of the PC app's src/core/api.mjs of 0.3.11 (the app of before; test/contract.test.mjs holds the contract to the
// paths it calls). Only the words that named the house it was made for are replaced (in its comments and messages, and the names
// of its two classes, as 0.4.0 renamed them in the app: Server, ServerError): the paths, methods and bodies it sends are as they
// were. Never edited otherwise.
// the server's API with the token of this PC. Runs in the main process: the window has neither the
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

export const STREAMS = { chat: "/companion/chat", tell: "/companion/errands/news/tell", speak: "/companion/speak" };
const CLIP = /^companion\/(?:audio|desk\/clips|desk\/timers|timers)\/[\w.-]+(?:\/audio)?(?:\?v=\d+)?$/;  // what a clip's address may be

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

  view() { return this.get("/companion/desk"); }
  wake(wav, { early = false, called = false } = {}, signal) { return this.sound(`/companion/desk/wake?early=${!!early}${called ? "&called=true" : ""}`, wav, signal); }
  listen(wav, { playing = false, early = false, peek = false } = {}, signal) {
    return this.sound(`/companion/listen?playing=${!!playing}&early=${!!early}${peek ? "&peek=true" : ""}`, wav, signal);
  }
  summon(text) { return this.post("/companion/desk/summon", { text }); }
  rest(now = false) { return this.post("/companion/desk/rest", { now: !!now }); }
  times(v) { return this.put("/companion/desk/times", v); }
  character(profile) { return this.put("/companion/desk/character", { profile }); }  // who to talk with (from the next reply on)
  // the conversation and the errands to look back at (the full view): newest first, `limit` before `before` (an epoch, s)
  record({ before = null, limit = 40 } = {}) {
    const q = new URLSearchParams({ limit: String(Math.max(1, Math.min(200, limit | 0 || 40))) });
    if (Number.isFinite(before)) q.set("before", String(before));
    return this.get("/companion/desk/record?" + q);
  }
  over(spoken) { return this.post("/companion/over", { spoken }); }
  reacted(text, skipped) { return this.post("/companion/reacted", { text, ...(skipped ? { skipped } : {}) }); }
  timer(id, state) { return this.post(`/companion/desk/timers/${encodeURIComponent(id)}`, { state }); }

  async clip(url) {
    if (!CLIP.test(url) || url.includes("..")) throw new ServerError(0, "bad_clip", "声の場所がおかしいです");
    return new Uint8Array(await (await this.call("GET", "/" + url)).arrayBuffer());
  }

  async* stream(kind, body, signal) {
    if (!Object.hasOwn(STREAMS, kind)) throw new ServerError(0, "bad_stream", "知らない口です");
    const r = await this.call("POST", STREAMS[kind], { json: body, signal, timeout: 0 });
    for await (const e of events(r.body)) if (e) yield e;
  }

  // what the server tells, for ever: on({ type: "link", up, error }) and its events. Silence for `quiet` ms is a dead line.
  async follow(on, signal, { quiet = 40000, waits = [1000, 2000, 5000, 10000, 30000], sleep = (ms) => new Promise((r) => setTimeout(r, ms)) } = {}) {
    let k = 0;
    while (!signal.aborted) {
      const line = new AbortController(), stop = () => line.abort();
      signal.addEventListener("abort", stop, { once: true });
      let t, error = null;
      const alive = () => { clearTimeout(t); t = setTimeout(stop, quiet); };
      try {
        alive();
        const r = await this.call("GET", "/companion/desk/events", { signal: line.signal, timeout: 0 });
        k = 0;
        on({ type: "link", up: true });
        for await (const e of events(r.body)) { alive(); if (e) on(e); }
      } catch (e) { error = e instanceof ServerError ? e : null; } finally { clearTimeout(t); signal.removeEventListener("abort", stop); }
      if (signal.aborted) return;
      on({ type: "link", up: false, refused: [401, 403].includes(error?.status), error: error?.message || "サーバーにつながりません" });
      if ([401, 403].includes(error?.status)) return;  // asking again does not help: a new token is needed
      await sleep(waits[Math.min(k++, waits.length - 1)]);
    }
  }
}
