// The full view's two columns, from the server's record (GET /api/v1/memory/record): the conversation as a chat, with the
// errands where they happened (asked, then told), and the errands as a list of what goes on (the activity). No DOM.
// turns: newest first, each { turn, t, user, reply, hidden, fixed, cut, voice } or a mark { reset }; errands: { id, text,
// state, label, created, updated, finished, summary, result, ask, told, told_at, told_by, origin: { character }, asked_of,
// told_name, files: [{ n, name, type, size, url }] }. Times are epochs in seconds.
//
// The errands are the house's and the talk is the character's: the activity is the
// same whoever is talked with; in the chat, an errand is shown where it was asked (the character it was asked of, its
// state always the newest) and where its news was told (the character that told it). me: the id of the character whose
// chat it is (the record's `character`); without it (an older server) every errand is shown as before.

export const DONE = new Set(["done", "failed", "cancelled"]);
const ORDER = { asking: 0, running: 1, handed: 1, written: 2, done: 3, failed: 3, cancelled: 4 };

// what the errand's card in the chat says: "頼んだ" while only written down, then how it stands now
export function askedLabel(e) {
  return e.state === "written" ? "頼んだ" : e.label || e.state;
}

// [{ kind: "day", text } | { kind: "me" | "her", text, t, note } | { kind: "asked", t, errand } | { kind: "result", t, errand, from }
//  | { kind: "reset", t }], oldest first. from: the name of the one it was asked of, when another one told it.
export function flow(turns = [], errands = [], { day = (t) => new Date(t * 1000).toDateString(), since = null, me = null } = {}) {
  const items = [];
  for (const x of turns) {
    if (x.reset != null) { items.push({ kind: "reset", t: x.reset }); continue; }
    if (x.turn == null) continue;
    if (!x.hidden && x.user) items.push({ kind: "me", t: x.t, text: x.user, voice: x.voice === true });
    if (x.reply != null || x.cut) items.push({ kind: "her", t: x.t + 0.001, text: x.reply ?? "", news: !!x.hidden, fixed: !!x.fixed, cut: !!x.cut });
  }
  // errands only as far back as the turns go (older ones are in the activity), so that the chat is not padded with them
  const from = since ?? Math.min(...items.map((i) => i.t), Infinity);
  for (const e of errands) {
    if (!me) {  // an older server: one chat for everyone, as before
      if (!(e.created >= from)) continue;
      items.push({ kind: "asked", t: e.created + 0.002, errand: e });
      if (DONE.has(e.state) && e.state !== "cancelled" && e.finished) items.push({ kind: "result", t: e.finished, errand: e });
      continue;
    }
    const origin = e.origin?.character || null;
    if (origin === me && e.created >= from) items.push({ kind: "asked", t: e.created + 0.002, errand: e });  // after the line that asked for it
    const told = e.told_at ?? e.finished;  // after the news read out (in the chat of the one who read it)
    if (DONE.has(e.state) && e.state !== "cancelled" && e.told && e.told_by === me && told >= from)
      items.push({ kind: "result", t: told + 0.002, errand: e, from: origin && origin !== me ? e.asked_of || "" : "" });
  }
  items.sort((a, b) => a.t - b.t);
  const out = [];
  let last = "";
  for (const i of items) {
    const d = day(i.t);
    if (d !== last) { out.push({ kind: "day", text: d, t: i.t }); last = d; }
    out.push(i);
  }
  return out;
}

// the errands, those to answer first, then those under way, then the newest finished
export function activity(errands = []) {
  return [...errands].sort((a, b) => (ORDER[a.state] ?? 5) - (ORDER[b.state] ?? 5) || (b.updated || b.created || 0) - (a.updated || a.created || 0));
}

// the files put with an errand's result (hearthside 0.4.9), as the activity shows them: images as pictures, the rest by name
const PICTURES = new Set(["image/png", "image/jpeg", "image/gif", "image/webp"]);
export function files(e) {
  return (Array.isArray(e?.files) ? e.files : []).filter((f) => f && typeof f.url === "string" && typeof f.name === "string")
    .map((f) => ({ ...f, picture: PICTURES.has(f.type), size: sizeText(f.size) }));
}
export function sizeText(n) {
  if (!Number.isFinite(n) || n < 0) return "";
  return n >= 1 << 20 ? `${(n / (1 << 20)).toFixed(1)} MB` : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`;
}

// the oldest time of the turns read so far: where "older" goes on from
export function oldest(turns = []) {
  const ts = turns.map((x) => x.t ?? x.reset).filter((t) => Number.isFinite(t));
  return ts.length ? Math.min(...ts) : null;
}

// Is what was shown as it was said (live: { heard, said }) in the record now? Then it is drawn from the record only (2026-12-17:
// the last line and its reply were shown twice, the second time without a time, until the panel changed again). Looked for
// among the newest turns: the line as heard, the reply as said (a reply read only in part, or a news read out, has no line).
const squash = (t) => String(t ?? "").replace(/\s+/g, "");
export function settled(turns = [], live = null) {
  if (!live || (!live.heard && !live.said)) return true;
  const heard = squash(live.heard), said = squash(live.said);
  return turns.slice(0, 4).some((x) => x.turn != null
    && (!heard || squash(x.user) === heard)
    && (!said || (squash(x.reply) && (squash(x.reply).includes(said) || said.includes(squash(x.reply))))));
}
