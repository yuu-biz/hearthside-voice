// The owner's page of hearthside serve: the errands (and the answer to what they ask), the record, the settings. It reads and asks
// the API v1 of the same server; the owner is told by the front (tailscale serve's login, hearthside.logins) or by a token given
// here (kept for this tab only). Nothing of the conversation is kept in the browser.
import { actions, headers, lines, oldest, order, PICTURES, sizeText, voiceLabel, voiceNote, words } from "./core.mjs";

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const fmt = new Intl.DateTimeFormat("ja-JP", { month: "numeric", day: "numeric", hour: "numeric", minute: "2-digit" });
const at = (t) => (t ? fmt.format(t * 1000) : "");
const KEY = "hearthside-owner-token";
let token = sessionStorage.getItem(KEY) || "";
let turns = [], more = false, busy = false;
const blobs = [];  // the files opened here: let go when the list is drawn again

class Failed extends Error { constructor(status, body) { super(words(status, body)); this.status = status; } }

async function call(method, path, body, raw = false) {
  const r = await fetch("/api/v1" + path, { method, headers: headers(token, method, body !== undefined), body: body !== undefined ? JSON.stringify(body) : undefined, credentials: "same-origin", cache: "no-store" });
  if (!r.ok) { let j = null; try { j = await r.json(); } catch { /* none */ } throw new Failed(r.status, j); }
  return raw ? r : r.json();
}

function note(text) { $("note").textContent = text || ""; }

function show(tab) {
  for (const s of document.querySelectorAll(".tab")) s.hidden = s.id !== tab;
  for (const a of document.querySelectorAll("nav a")) a.classList.toggle("on", a.dataset.tab === tab);
  ({ errands: loadErrands, record: () => loadRecord(false), settings: loadSettings })[tab]?.();
}
const tab = () => (["errands", "record", "settings"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "errands");

// ----- sign in: the front's word, else a token -----

async function start() {
  try { await call("GET", "/settings"); $("signin").hidden = true; $("signout").hidden = !token; show(tab()); }
  catch (e) {
    if (e.status === 401) { $("signin").hidden = false; for (const s of document.querySelectorAll(".tab")) s.hidden = true; note(token ? e.message : ""); }
    else note(e.message);
  }
}
$("signin-form").onsubmit = (ev) => { ev.preventDefault(); token = $("token").value.trim(); $("token").value = ""; sessionStorage.setItem(KEY, token); start(); };
$("signout").onclick = () => { sessionStorage.removeItem(KEY); token = ""; location.reload(); };
window.addEventListener("hashchange", () => show(tab()));

// ----- the errands -----

async function loadErrands() {
  if (busy) return;
  busy = true;
  try {
    const d = await call("GET", "/errands?worker=false");
    while (blobs.length) URL.revokeObjectURL(blobs.pop());
    const list = order(d.errands || []);
    $("errand-list").replaceChildren(...(list.length ? list.map(errand) : [el("li", "small", "まだ依頼はありません。")]));
    note("");
  } catch (e) { note(e.message); } finally { busy = false; }
}

function errand(e) {
  const li = el("li", "errand"), head = el("div", "head"), can = actions(e);
  head.append(el("span", `pill ${e.state}`, e.label || e.state), el("strong", "", e.text));
  li.append(head, el("div", "meta", [e.asked_of && `${e.asked_of}に頼んだ`, "作成 " + at(e.created), e.updated !== e.created && "更新 " + at(e.updated)].filter(Boolean).join("・")));
  if (e.summary) li.append(el("p", "", e.summary));
  if (can.answer) {
    const box = el("div", "ask"), row = el("div", "row");
    box.append(el("p", "", "実行してよいですか？ " + (e.ask.text || "")));
    if (e.ask.note) box.append(el("p", "small", e.ask.note));
    for (const [yes, label] of [[true, "はい"], [false, "中止"]]) row.append(button(label, () => call("POST", `/errands/${encodeURIComponent(e.id)}/answer`, { ask_id: e.ask.id, yes })));
    box.append(row);
    li.append(box);
  }
  if (e.result) { const d = el("details"); d.append(el("summary", "", "結果の全文"), el("pre", "", e.result)); li.append(d); }
  if (e.files?.length) li.append(files(e.files));
  const row = el("div", "row");
  if (can.cancel) row.append(button("取りやめる", () => call("POST", `/errands/${encodeURIComponent(e.id)}`, { state: "cancelled" })));
  if (can.remove) row.append(button("一覧から消す", () => call("DELETE", `/errands/${encodeURIComponent(e.id)}`)));
  if (row.childElementCount) li.append(row);
  return li;
}

function button(label, act) {
  const b = el("button", "", label);
  b.type = "button";
  b.onclick = async () => { b.disabled = true; try { await act(); } catch (e) { note(e.message); } await loadErrands(); };
  return b;
}

// a file of a result: fetched with the page's word for the owner, shown as a picture, or saved
function files(fs) {
  const box = el("div", "files");
  for (const f of fs) {
    const b = el("button", "", `${f.name}（${sizeText(f.size)}）`);
    b.type = "button";
    b.onclick = async () => {
      b.disabled = true;
      try {
        const blob = await (await call("GET", "/" + f.url, undefined, true)).blob(), url = URL.createObjectURL(blob);
        blobs.push(url);
        if (PICTURES.has(f.type)) { const img = el("img"); img.src = url; img.alt = f.name; b.replaceWith(img); return; }
        const a = el("a"); a.href = url; a.download = f.name; a.click();
      } catch (e) { note(e.message); }
      b.disabled = false;
    };
    box.append(b);
  }
  return box;
}

// ----- the record of the one talked with now -----

async function loadRecord(older) {
  try {
    const before = older ? oldest(turns) : null;
    const d = await call("GET", `/memory/record?limit=40${before != null ? "&before=" + before : ""}`);
    turns = older ? turns.concat(d.turns || []) : d.turns || [];
    more = !!d.more;
    $("record-title").textContent = d.name ? `${d.name}との記録` : "記録";
    $("older").hidden = !more;
    $("turns").replaceChildren(...lines(turns).map((x) => {
      const li = el("li", "turn");
      if (x.kind === "reset") li.append(el("div", "reset", `ここから新しい会話（${at(x.t)}）`));
      else li.append(el("div", x.kind, x.text), el("div", "meta" + (x.kind === "me" ? " right" : ""), at(x.t) + (x.cut ? "・読み上げの途中で止めた" : "")));
      return li;
    }));
    note("");
  } catch (e) { note(e.message); }
}
$("older").onclick = () => loadRecord(true);

// ----- the settings -----

async function loadSettings() {
  try {
    const [s, c] = await Promise.all([call("GET", "/settings"), call("GET", "/characters")]);
    await loadVoices(c.profile);
    const set = (id, v, [lo, hi]) => { const i = $(id); i.value = v; i.min = lo; i.max = hi; };
    set("follow", s.follow_seconds, s.limits.follow_seconds);
    set("idle", s.idle_minutes, s.limits.idle_minutes);
    $("reactions").checked = !!s.reactions;
    $("place-row").hidden = s.place === null || s.place === undefined;  // the owner's page only
    $("place").value = typeof s.place === "string" ? s.place : "";
    $("character").replaceChildren(...(c.characters || []).map((x) => { const o = el("option", "", x.name); o.value = x.profile; o.selected = x.profile === c.profile; return o; }));
    $("settings-form").dataset.place = $("place").value;
    note("");
  } catch (e) { note(e.message); }
}
// the voices of the one talked with now; another character's are read after it is chosen
async function loadVoices(profile) {
  const row = $("voice-row"), s = $("voice");
  try {
    const d = await call("GET", "/voices"), now = d.current.name;
    s.replaceChildren(...d.voices.map((v) => { const o = el("option", "", voiceLabel(v)); o.value = v.name; o.selected = v.name === now; o.dataset.note = voiceNote(v); return o; }));
    s.dataset.now = now; s.dataset.of = profile;
    row.hidden = d.voices.length < 2;
  } catch { row.hidden = true; }
  s.onchange();
}
$("voice").onchange = () => { const t = $("voice-row").hidden ? "" : $("voice").selectedOptions[0]?.dataset.note || ""; $("voice-note").textContent = t; $("voice-note").hidden = !t; };
$("settings-form").onsubmit = async (ev) => {
  ev.preventDefault();
  try {
    await call("PUT", "/settings", { follow_seconds: Number($("follow").value), idle_minutes: Number($("idle").value), reactions: $("reactions").checked });
    await call("PUT", "/character", { profile: $("character").value });
    if (!$("voice-row").hidden && $("voice").value !== $("voice").dataset.now && $("character").value === $("voice").dataset.of) await call("PUT", "/voice", { name: $("voice").value });
    if (!$("place-row").hidden && $("place").value !== $("settings-form").dataset.place) await call("PUT", "/settings/place", { place: $("place").value });
    note("保存しました。");
    await loadSettings();
    note("保存しました。");
  } catch (e) { note(e.message); }
};

setInterval(() => { if (!document.hidden && tab() === "errands" && $("signin").hidden) loadErrands(); }, 15000);
start();
