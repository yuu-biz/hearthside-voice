// The window's side of the narrow bridge (src/main/preload.cjs): the same calls as api.mjs, answered by the main process.
import { NAMES } from "./calls.mjs";
export { NAMES };
let n = 0;

export function remote(bridge) {
  const open = new Map();
  bridge.onStream(({ id, event, end, error }) => { const s = open.get(id); if (s) { s.push({ event, end, error }); } });
  const fail = (e) => Object.assign(new Error(e.message), { code: e.code, status: e.status });
  const api = {};
  for (const name of NAMES) {
    api[name] = async (...args) => {
      const signal = args.find((a) => a instanceof AbortSignal), id = ++n;
      const stop = () => bridge.cancel(id);
      if (signal) { if (signal.aborted) throw new DOMException("aborted", "AbortError"); signal.addEventListener("abort", stop, { once: true }); }
      try {
        const r = await bridge.call(id, name, args.filter((a) => a !== signal && a !== undefined));
        if (signal?.aborted) throw new DOMException("aborted", "AbortError");
        if (r.error) throw fail(r.error);
        return r.value;
      } finally { signal?.removeEventListener("abort", stop); }
    };
  }
  api.stream = async function* (kind, body, signal) {
    const id = ++n, q = [];
    let wake = () => {};
    open.set(id, { push: (x) => { q.push(x); wake(); } });
    const stop = () => { bridge.cancel(id); wake(); };
    signal.addEventListener("abort", stop, { once: true });
    try {
      bridge.stream(id, kind, body);
      for (;;) {
        while (!q.length) { if (signal.aborted) return; await new Promise((r) => { wake = r; }); }
        const x = q.shift();
        if (x.error) throw fail(x.error);
        if (x.end) return;
        yield x.event;
      }
    } finally { open.delete(id); signal.removeEventListener("abort", stop); bridge.cancel(id); }
  };
  return api;
}
