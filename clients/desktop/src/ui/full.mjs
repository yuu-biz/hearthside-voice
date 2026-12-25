// The full view (the window made large with the button at its top): the conversation with the character talked with now as
// a chat on the left, with what was asked of the errands and what came of it in its place (in the chat of the one it was
// asked of, and of the one who told it), and the errands of the house as a list on the right (the activity). What is
// shown is read from the server (GET /api/v1/memory/record) while the view is open, and dropped when the PC locks; nothing
// of it is kept on this PC. The files with an errand's result: the pictures are drawn from app://panel/files/… (the main process
// fetches them with the token, main.mjs), every file can be saved where the owner says (keep: the dialog).
import { activity, askedLabel, files, flow, oldest, settled } from "../core/chat.mjs";

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const hm = new Intl.DateTimeFormat("ja-JP", { hour: "numeric", minute: "2-digit" });
const md = new Intl.DateTimeFormat("ja-JP", { month: "numeric", day: "numeric", weekday: "short" });
const at = (t) => (t ? hm.format(t * 1000) : "");
const GAP_S = 10 * 60;  // a time between two lines this far apart
const EVERY_MS = 20000;  // read again while the view is open (and after each exchange)
const going = (face) => ["thinking", "speaking", "hearing"].includes(face);  // an exchange is under way

function dayOf(t) {
  const d = new Date(t * 1000), today = new Date(), y = new Date(today - 864e5);
  return d.toDateString() === today.toDateString() ? "今日" : d.toDateString() === y.toDateString() ? "昨日" : md.format(d);
}

export class Full {
  // api: record({ before, limit }); page(where): opens the server's page in the browser; pages: the ones it may (talk, record);
  // keep(url, name): saves a file of an errand's result -> { saved } | { canceled } | { error }; answer(id, askId, yes): はい／中止 to
  // what an errand asks -> {} | { error } (only shown when this PC may: follow(v) brings `answers`)
  constructor({ api, page, pages = ["talk", "record"], root, keep = async () => ({ canceled: true }), answer = async () => ({ error: "答えられません" }) }) {
    Object.assign(this, { api, page, pages, root, keep, answer, answers: false, said: new Map(), on: false, turns: [], errands: [], more: false, name: "", me: null, busy: false, open: new Set(), live: null, settled: "", error: "" });
    this.pictures = new Map(); this.kept = new Map();  // url -> its <img> (drawn again every 20 s, fetched once), url -> what 「保存」 said
    this.chat = root.querySelector("#chat"); this.acts = root.querySelector("#acts"); this.older = root.querySelector("#older");
    this.older.onclick = () => this.load(true);
    root.querySelector("#to-record").onclick = () => this.page("record");
    root.querySelector("#to-record").hidden = !pages.includes("record");
    this.chat.addEventListener("scroll", () => { this.stuck = this.chat.scrollTop + this.chat.clientHeight >= this.chat.scrollHeight - 24; });
    this.stuck = true;
  }

  show(on) {
    this.on = on;
    clearInterval(this.tick);
    if (!on) return;
    this.load(false);
    this.tick = setInterval(() => { if (!document.hidden) this.load(false); }, EVERY_MS);
  }

  // the PC locked: nothing of the conversation stays on the screen
  clear(why = "") { this.turns = []; this.errands = []; this.more = false; this.live = null; this.error = why; this.pictures.clear(); this.kept.clear(); this.said.clear(); this.draw(); }

  async load(more) {
    if (this.busy || !this.on) return;
    this.busy = true;
    try {
      const before = more ? oldest(this.turns) : null;
      const d = await this.api.record(more && before != null ? { before, limit: 40 } : { limit: 40 });
      if (more && (d.character ?? null) !== this.me) { this.busy = false; return this.load(false); }  // another one is talked with now: from the top
      this.name = d.name || this.name; this.more = !!d.more; this.error = ""; this.me = d.character ?? null;
      if (more) this.turns = this.turns.concat(d.turns || []);
      else {
        this.turns = d.turns || []; this.errands = d.errands || this.errands;
        if (this.live && settled(this.turns, this.live)) { this.settled = this.live.key; this.live = null; }  // in the record now: shown once, from it
        else if (this.live && !going(this.live.face) && this.retried !== this.live.key) {  // over, not written yet: look once more a little later
          this.retried = this.live.key;
          clearTimeout(this.again); this.again = setTimeout(() => this.load(false), 4000);
        } else if (this.live && !going(this.live.face)) { this.settled = this.live.key; this.live = null; }  // still not found as it was shown: the record is what is shown
      }
    } catch (e) { this.error = e.status === 403 ? "このサーバーはまだ記録を渡せません（サーバーの側を新しくすると読めます）。" : e.message || "記録を読めませんでした。"; }
    this.busy = false;
    this.draw(more);
  }

  // what the compact panel shows (heard, said), as it is said: drawn after the record until the record has it
  follow(v) {
    if (this.answers !== (v.answers === true)) { this.answers = v.answers === true; this.drawActs(); }
    const key = JSON.stringify([v.heard, v.said]);
    const live = (v.heard || v.said.length) && key !== this.settled ? { key, heard: v.heard, said: v.said.join(""), face: v.face } : null;
    const was = this.live;
    this.live = live;
    if (JSON.stringify(was) !== JSON.stringify(live)) this.draw();
    // an exchange is over: read the record again a moment later (the reply is written when its last sound is made)
    if (was && going(was.face) && !going(v.face)) setTimeout(() => this.load(false), 1500);
  }

  draw(keep = false) {
    if (!this.on) return;
    const top = this.chat.scrollHeight - this.chat.scrollTop;
    const items = flow([...this.turns].reverse(), this.errands, { day: dayOf, since: this.more ? oldest(this.turns) : 0, me: this.me });
    const out = [];
    let prev = null;
    for (const i of items) {
      if (i.kind === "day") { out.push(el("p", "c-day", i.text)); prev = null; continue; }
      if (prev != null && i.t - prev > GAP_S) out.push(el("p", "c-time", at(i.t)));
      prev = i.t;
      out.push(this.item(i));
    }
    if (this.live) {
      if (this.live.heard) out.push(this.bubble("me", this.live.heard, "", true));
      if (this.live.said) out.push(this.bubble("her", this.live.said, "", true));
    }
    if (!out.length) out.push(el("p", "c-empty", this.error || "まだ会話がありません。"));
    else if (this.error) out.push(el("p", "c-empty", this.error));
    this.chat.replaceChildren(...out);
    this.older.hidden = !this.more;
    if (keep) this.chat.scrollTop = this.chat.scrollHeight - top;  // older lines above: stay where one was reading
    else if (this.stuck) this.chat.scrollTop = this.chat.scrollHeight;
    this.drawActs();
  }

  bubble(who, text, small = "", live = false) {
    const b = el("div", `c-b ${who}${live ? " live" : ""}`);
    b.append(el("p", "", text || "…"));
    if (small) b.append(el("small", "", small));
    return b;
  }

  item(i) {
    if (i.kind === "reset") return el("p", "c-day", "ここから新しい会話");
    if (i.kind === "me") return this.bubble("me", i.text, at(i.t));
    if (i.kind === "her") return this.bubble("her", i.text, [at(i.t), i.news && "依頼の通知", i.fixed && "決まった返事", i.cut && "読み上げの途中で止めた"].filter(Boolean).join("　"));
    const e = i.errand, c = el("div", `c-task ${i.kind}`);
    c.dataset.id = e.id;
    const head = el("div", "c-task-head");
    head.append(el("span", `pill ${e.state}`, i.kind === "asked" ? (this.me ? askedLabel(e) : "頼んだ") : e.label || e.state), el("span", "", e.text));
    c.append(head);
    if (i.from) c.append(el("p", "c-task-from", `${i.from}に頼んでた`));
    if (i.kind === "result" && e.summary) c.append(el("p", "", e.summary));
    if (i.kind === "result" && files(e).length) c.append(el("p", "c-task-files", `ファイル ${files(e).length} 件（右の一覧で開く）`));
    c.append(el("small", "", at(i.t)));
    c.onclick = () => this.pick(e.id);
    return c;
  }

  drawActs() {
    const list = activity(this.errands);
    this.acts.replaceChildren(...(list.length ? list.map((e) => this.act(e)) : [el("li", "c-empty", "まだ依頼はありません。")]));
  }

  act(e) {
    const li = el("li", "act" + (this.open.has(e.id) ? " open" : ""));
    li.dataset.id = e.id;
    const b = el("button", "act-main");
    b.type = "button";
    b.setAttribute("aria-expanded", String(this.open.has(e.id)));
    const fs = files(e);
    b.append(el("span", "act-title", e.text), el("span", "act-meta", [e.asked_of, e.label || e.state, at(e.finished || e.updated || e.created), fs.length && `ファイル ${fs.length}`].filter(Boolean).join("・")));
    if (e.summary) b.append(el("span", "act-sum", e.summary));
    b.onclick = () => { if (this.open.has(e.id)) this.open.delete(e.id); else this.open.add(e.id); this.drawActs(); };
    li.append(el("span", `dot ${e.state}`), b);
    if (e.state === "asking" && this.answers && e.ask?.id) li.append(this.askBox(e));
    else if (e.state === "asking" && this.pages.includes("talk")) { const a = el("button", "act-ask", "画面で答える"); a.type = "button"; a.onclick = () => this.page("talk"); li.append(a); }
    if (this.open.has(e.id)) {
      const more = el("div", "act-more");
      const ask = typeof e.ask === "string" ? e.ask : e.ask?.text;
      if (ask) more.append(el("p", "", "確認したいこと: " + ask));
      if (e.result) more.append(el("pre", "", e.result));
      if (fs.length) more.append(this.fileList(fs));
      more.append(el("small", "", (e.asked_of ? `${e.asked_of}に頼んだ ` : "頼んだ ") + at(e.created) + (e.finished ? `　${e.state === "cancelled" ? "取りやめ" : "終わった"} ${at(e.finished)}` : "")
        + (e.told ? (e.told_name ? `　${e.told_name}が声で知らせた` : "　声で知らせた") : "")));
      li.append(more);
    }
    return li;
  }

  // what an errand asks, answered here (this PC's token has the mark): only a press does it, never the voice
  askBox(e) {
    const box = el("div", "act-answer");
    box.append(el("p", "", "実行してよいですか？ " + (e.ask.text || e.text)));
    if (e.ask.note) box.append(el("small", "", e.ask.note));
    const said = el("small", "act-answer-note", this.said.get(e.ask.id) || "");
    const row = el("div", "act-answer-row");
    for (const [yes, label] of [[true, "はい"], [false, "中止"]]) {
      const b = el("button", yes ? "act-yes" : "act-no", label); b.type = "button";
      b.onclick = async () => {
        row.querySelectorAll("button").forEach((x) => { x.disabled = true; });
        const r = await this.answer(e.id, e.ask.id, yes).catch((err) => ({ error: err?.message || "答えを送れませんでした。" }));
        this.said.set(e.ask.id, r.error || (yes ? "はい、と答えました。" : "中止しました。"));
        said.textContent = this.said.get(e.ask.id);
        if (r.error) row.querySelectorAll("button").forEach((x) => { x.disabled = false; });
        else this.load(false);  // it is written (はい) or cancelled (中止) now
      };
      row.append(b);
    }
    box.append(row, said);
    return box;
  }

  // the files of an opened errand: a picture for each image (click: larger), and 「保存」 for each
  fileList(fs) {
    const ul = el("ul", "act-files");
    for (const f of fs) {
      const li = el("li", "act-file");
      if (f.picture) {
        let img = this.pictures.get(f.url);
        if (!img) {
          img = el("img", "act-img"); img.alt = f.name; img.src = "app://panel/files/" + f.url; img.title = "押すと大きく／小さく";
          img.onclick = () => img.classList.toggle("big");
          this.pictures.set(f.url, img);
        }
        li.append(img);
      }
      const row = el("div", "act-file-row");
      const save = el("button", "act-save", "保存"); save.type = "button";
      const said = el("small", "act-file-note", this.kept.get(f.url) || "");
      save.onclick = async () => {
        save.disabled = true;
        const r = await this.keep(f.url, f.name).catch((err) => ({ error: err }));
        this.kept.set(f.url, r.saved ? `保存しました（${r.saved}）` : r.error ? r.error.message || "保存できませんでした" : "");
        said.textContent = this.kept.get(f.url); save.disabled = false;
      };
      row.append(el("span", "act-file-name", f.name), el("span", "act-meta", f.size), save);
      li.append(row, said);
      ul.append(li);
    }
    return ul;
  }

  // a task in the chat was clicked: open it in the list and show it there
  pick(id) {
    this.open.add(id); this.drawActs();
    this.acts.querySelector(`[data-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "nearest" });
  }
}
