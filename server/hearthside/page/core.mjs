// The owner's page of hearthside serve (docs/serve.md 「オーナーの画面」): what it reads and how it asks, without the DOM (page.js
// draws). Times are epochs in seconds.

const ORDER = { asking: 0, running: 1, handed: 1, written: 2, done: 3, failed: 3, cancelled: 4 };
export const LIVE = new Set(["written", "running", "asking", "handed"]);
export const PICTURES = new Set(["image/png", "image/jpeg", "image/gif", "image/webp"]);

// the errands, those to answer first, then those under way, then the newest finished
export function order(errands = []) {
  return [...errands].sort((a, b) => (ORDER[a.state] ?? 5) - (ORDER[b.state] ?? 5) || (b.updated || b.created || 0) - (a.updated || a.created || 0));
}

// what may be done to an errand from this page: answer what it asks, end one under way, take a finished one off the list
export function actions(e) {
  return { answer: e.state === "asking" && !!e.ask?.id, cancel: LIVE.has(e.state) && e.state !== "asking", remove: !LIVE.has(e.state) };
}

// the turns of the record (newest first) as the page shows them, oldest first: [{ kind: "me" | "her" | "reset", text, t }]
export function lines(turns = []) {
  const out = [];
  for (const x of [...turns].reverse()) {
    if (x.reset != null) { out.push({ kind: "reset", t: x.reset }); continue; }
    if (x.hidden) continue;
    if (x.user) out.push({ kind: "me", text: x.user, t: x.t });
    if (x.reply) out.push({ kind: "her", text: x.reply, t: x.t, cut: !!x.cut });
  }
  return out;
}

export function oldest(turns = []) {
  const ts = turns.map((x) => x.t ?? x.reset).filter((t) => Number.isFinite(t));
  return ts.length ? Math.min(...ts) : null;
}

export function sizeText(n) {
  if (!Number.isFinite(n) || n < 0) return "";
  return n >= 1 << 20 ? `${(n / (1 << 20)).toFixed(1)} MB` : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`;
}

// the headers of a request: the token when the page was given one, else nothing (the front says who it is); a change carries the
// page's mark (hearthside.logins: a browser's change by the front's header needs it)
export function headers(token, method = "GET", json = false) {
  return { ...(token ? { Authorization: "Bearer " + token } : {}), ...(method !== "GET" ? { "X-Hearthside-Request": "1" } : {}), ...(json ? { "Content-Type": "application/json" } : {}) };
}

// the words of an error of the API for the screen
export function words(status, body) {
  if (status === 401) return "入れません。オーナーのトークンを入れてください。";
  if (status === 403) return body?.error?.message ? `このトークンではできません（${body.error.message}）` : "このトークンではできません。";
  if (status === 409 && body?.error?.code === "part_failed") return body.error.message;
  if (status === 409) return "もう変わっていました。読み直します。";
  return body?.error?.message || `サーバーが断りました（${status}）`;
}

// a voice of GET /voices in the list, and what is to be known of it when it is chosen (a light voice: the ways of speaking do nothing)
export const voiceLabel = (v) => v.label || v.name;
export const voiceNote = (v) => (v?.style === false ? `${v.label}: ${v.note || "話し方の指示と感情のタグは効きません"}。` : "");
