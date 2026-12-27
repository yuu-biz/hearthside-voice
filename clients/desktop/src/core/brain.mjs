// What the resident companion is doing, and what follows what: waiting for the call (the name is the server's to say), waking the server up, talking, back
// to waiting. No DOM, no Electron, no network of its own: api (remote.mjs or a fake), the player, and host for what the
// PC does (tray, notices, counts).
import { Ears } from "./ears.mjs";
import { Finish } from "./finish.mjs";

export const CROWDED = "サーバーが混んでいて";
export const FOLLOW_S = 45;  // goes on listening without a call for this long (the server's value wins)
const ECHO_MS = 5000;        // our own short clip heard back within this is not the owner
const NEWS_AFTER_MS = 3000;  // news is told after this much quiet: one at a time, the next after this one has been read to its end
const SAY_AFTER_MS = 600;    // what the server says again about an errand just taken on (state "say", its second bubble) follows the reply sooner
// a sound that did not play, and why; what was stopped on purpose never comes here (player.mjs)
export const badSound = (e) => e?.code === "offline" ? "サーバーにつながらず、声を受け取れませんでした" : e?.code === "not_found" ? "声がサーバーにもう残っていなかったので、鳴らせませんでした"
  : e?.status >= 400 ? `サーバーが声を渡せませんでした（${e.status}）` : e?.name === "EncodingError" ? "届いた声が壊れていて、鳴らせませんでした" : "スピーカーで声を鳴らせませんでした。設定で、選んだスピーカーを確かめてください";
const plain = (t) => (t || "").replace(/[\s、。，．,.!?！？…ー〜~]/g, "");

// face: setup | offline | asleep | locked | muted | nomic | waiting | waking | listening | hearing | thinking | speaking
export class Brain {
  // host: { changed(view), mic(on), notice({ kind, id, title, body }), count(kind), waited(ms), beep(), seen(ids) }
  constructor({ api, player, host, vad = null, like = null, now = () => performance.now(), clock = () => Date.now(), timer = { set: (f, ms) => setTimeout(f, ms), clear: (t) => clearTimeout(t) }, seen = [], muted = false, finish = undefined }) {
    Object.assign(this, { api, out: player, host, now, clock, timer, muted, locked: false, asleep: false, micBroken: null, setup: false });
    this.link = false; this.linkError = null;
    this.mode = "wait";        // wait: only the call counts; talk: everything said is for her
    this.server = "stopped";     // the companion's state on the server
    this.pending = null;       // said while the server gets ready: { texts, tStop }
    this.ctrl = null; this.turning = null;
    this.mine = null;          // the line just said, until its reply is heard: { text, ending, sound }
    this.spoken = null;        // the sentences of this reply read aloud so far
    this.active = 0; this.clips = []; this.gen = 0;
    this.follow = FOLLOW_S; this.name = ""; this.lines = {}; this.times = null; this.profile = ""; this.characters = []; this.answers = false;
    this.finish = new Finish(finish);  // the words that end the talk
    this.byes = 0;
    this.seen = new Set(seen); this.news = []; this.held = [];
    this.newsAt = 0;           // the server said a reading is not over yet (another window's): no news before this
    this.blocked = null;       // why the server could not be woken (the GPU at work), until it is free or no longer waited for
    this.timers = new Map();   // id -> { t, label, text, due, audio, handle, rang }
    this.unposted = new Map();  // timers that rang while the line was down
    this.page = { heard: "", said: [], note: "" };
    player.onBad = (e) => this.note(badSound(e));
    this.ears = new Ears({ out: player, vad, like, now, ask: (wav, o, signal) => this.ask(wav, o, signal), on: {
      mode: () => this.mode,
      unheard: () => !!(this.mine && !this.mine.sound),
      over: (back) => { if (back || this.spoken) this.api.over(back ? null : [...this.spoken]).catch(() => {}); },
      heard: (j, about) => this.heard(j, about),
      speech: () => { this.active = this.now(); this.show(); },
      idle: () => this.show(),
      bargeIn: () => this.host.count("barge_in"),
      failed: (e) => { if (this.mode === "talk") this.note(e.code === "offline" ? "サーバーにつながりません" : "聞き取れませんでした"); },
    } });
  }

  // ----- what it looks like -----

  face() {
    if (this.setup) return "setup";
    if (this.locked) return "locked";
    if (this.asleep || !this.link) return "offline";
    if (this.out.playing() && !this.out.paused) return "speaking";
    if (this.muted) return "muted";
    if (this.micBroken) return "nomic";
    if (this.pending) return "waking";
    if (this.turning) return "thinking";
    if (this.ears.called != null) return "hearing";
    if (this.mode === "talk") return this.ears.state === "speaking" ? "hearing" : "listening";
    return this.blocked ? "busy" : "waiting";
  }

  show() {
    this.host.changed({ face: this.face(), name: this.name, ...this.page, said: [...this.page.said], link: this.linkError, mic: this.micBroken, talking: this.mode === "talk", blocked: this.blocked, loaded: this.server === "ready",
      muted: this.muted, answers: this.answers, news: this.locked ? [] : this.news, timers: this.locked ? [] : [...this.timers.values()].filter((x) => !x.rang).map(({ id, label, due }) => ({ id, label, due })) });
  }

  note(text) { this.page.note = text; this.show(); }
  wipe() { this.page = { heard: "", said: [], note: "" }; }

  // ----- may it listen? -----

  listening() { return this.link && !this.setup && !this.locked && !this.asleep && !this.muted; }

  sync() {
    if (this.listening()) this.ears.go(); else { this.ears.stop(); }
    this.host.mic(this.listening());
    this.show();
  }

  // everything under way ends here: the reading, the answer being made, what waits for the server
  async quiet() {
    this.gen++;
    this.mode = "wait"; this.pending = null; this.mine = null; this.spoken = null;
    if (this.ctrl) this.ctrl.abort();
    this.out.hush();
    this.show();
    if (this.turning) await this.turning;
  }

  // 「マイクを止める」: not a sound goes out from here on. the server stays loaded for some minutes (its rest), so that whoever
  // comes back talks at once; a reply under way is still read to its end.
  mute(on) {
    if (this.muted === on) return;
    this.muted = on;
    if (on) { if (this.pending) { this.pending = null; this.gen++; } this.mode = "wait"; }
    this.sync();
    if (on) this.rest();
  }

  rest(now = false) { this.api.rest(now).catch(() => {}); }  // nothing when the server has nothing loaded for this PC
  broken(why) { this.micBroken = why; this.show(); }

  async lock(on) {
    if (this.locked === on) return;
    this.locked = on;
    if (on) {
      const q = this.quiet(); this.wipe(); this.sync();
      await q;
      this.rest();  // as with 「マイクを止める」: many are back within minutes, and whoever needs the GPU gets it at once anyway
    } else {
      this.sync();
      const held = this.held; this.held = [];
      held.forEach((n) => this.host.notice(n));
    }
  }

  async sleep(on) {
    this.asleep = on;
    if (on) { const q = this.quiet(); this.sync(); this.rest(true); await q; } else  // nobody is back soon, and no line to the server meanwhile
      { this.setTimers(); this.sync(); }
  }

  // ----- what the server tells -----

  event(e) {
    if (e.type === "link") return this.linked(e);
    if (e.type === "state") {
      this.server = e.state;
      if (e.state === "ready") this.ready();
      else if (this.pending && (e.state === "error" || e.state === "stopped")) { if (e.code === "gpu_busy") this.block(e.error); else this.lost(e.error); }
      else if (this.mode === "talk" && !this.pending && e.state === "stopped") { this.mode = "wait"; this.note(""); }
    } else if (e.type === "character") { this.greet().then(() => this.changedChoice?.()); }  // another window (or the page) chose who to talk with: the name, the call words and the fixed lines are hers
    else if (e.type === "gpu") this.gpu(e);
    else if (e.type === "news") this.gotNews(e.items);
    else if (e.type === "timers") {
      const skew = e.now * 1000 - this.clock(), had = this.timers;
      this.timers = new Map();
      for (const x of e.timers) {
        const old = had.get(x.id);
        if (this.unposted.has(x.id)) { this.timerDone(x.id, "rung"); continue; }
        if (x.state === "missed") { this.notice({ kind: "timer", id: x.id, title: "終わっていたタイマー", body: `${x.label}のタイマーは、つながっていない間に終わっていました。` }); this.timerDone(x.id, "rung"); continue; }
        this.timers.set(x.id, { id: x.id, label: x.label, text: x.text, due: x.due * 1000 - skew, audio: x.audio, rang: !!old?.rang });
      }
      had.forEach((x) => this.timer.clear(x.handle));
      this.setTimers();
    }
    this.show();
  }

  linked(e) {
    const was = this.link;
    this.link = e.up; this.linkError = e.up ? null : e.error;
    if (e.refused) this.setup = this.refused = true;
    else if (e.up && this.refused) this.setup = this.refused = false;  // the line is there again (a refusal of a server that had just started went by): no need to ask for a token
    if (e.up && !was) this.greet();
    if (!e.up && was) this.quiet();
    this.sync();
  }

  async greet() {
    try {
      const v = await this.api.view();
      this.name = v.name; this.follow = v.follow_seconds || FOLLOW_S; this.lines = v.clips || {};
      this.profile = v.profile || ""; this.characters = v.characters || [];  // an older server has none: no choice is shown
      this.answers = v.answers === true;  // this PC's token has the mark: what an errand asks is answered here (an older server: no)
      this.times = v.limits ? { follow_seconds: v.follow_seconds, idle_minutes: v.idle_minutes, limits: v.limits, ...(typeof v.reactions === "boolean" ? { reactions: v.reactions } : {}) } : null;  // an older server cannot change them
      this.finish.set(this.finish.list, v.names || [v.name]);
      const { min_speech_ms, ...vad } = v.vad || {};  // that one is for the page, which cannot tell key strokes from a voice: here 「うん」 may be shorter
      Object.assign(this.ears.cfg, vad); Object.assign(this.out.gaps, v.gaps_ms || {});
      this.show();
    } catch { /* the line says it */ }
  }

  // ----- the call -----

  async ask(wav, o, signal) {
    if (o.mode !== "wait") return this.api.listen(wav, o, signal);
    const j = await this.api.wake(wav, o, signal);
    return j.wake ? { action: "send", call: true, text: j.rest, ending: j.ending } : { action: "none" };
  }

  async heard(j, about) {
    const gen = this.gen;
    if (j.busy) this.note(`${CROWDED}、文字にするのに ${Math.round(j.stt_s || 0)} 秒かかりました。`);  // the server's CPU is full: slow is not broken
    else if (this.page.note?.startsWith(CROWDED)) this.note("");
    if (about.mode === "wait") {
      if (about.barged) { if (j.call && this.mode === "wait") this.out.hush(); else this.out.resume("here"); }  // spoken over a fixed line (「ごめんね」): left stopped, the next replies would have no voice
      const end = j.call && this.mode === "wait" && this.finish.of(j.text, true);
      if (end) { await this.bye(end); return; }  // 「ソラ、おやすみ」 while nothing is under way: nothing is woken for it
      if (j.call && this.mode === "wait") { this.host.count("woke"); await this.summon(j.text, about.tStop); } else this.show();
      return;
    }
    if (this.mode !== "talk" || !this.listening()) { if (about.barged) this.out.resume("here"); return; }
    const end = !this.ownVoice(j.text) && (j.action === "send" || (j.reason === "echo" && !about.playing)) && this.finish.of(j.text);  // echo: she had just said 「おやすみ」 too
    if (end) { await this.bye(end, about.playing); return; }
    if (j.action === "send" && this.ownVoice(j.text)) j = { ...j, action: "drop" };
    if (j.action === "send" && about.playing && !about.clear && j.intent !== "stop") j = { ...j, action: "drop" };  // over the reading, only a clear voice (or 「止めて」) ends it: not key strokes heard as a word
    if (j.action === "drop" || j.action === "none" || (j.action === "ask" && this.pending)) {  // not a person, or our own voice
      if (about.barged) { this.out.resume("sentence"); this.ears.over(true); }
      this.show(); return;
    }
    if (j.action === "continue") {  // an aizuchi: go on from where it stopped
      if (about.barged) { this.out.resume("here"); this.ears.over(true); }
      this.show(); return;
    }
    if (this.pending) {  // the server is getting ready: kept, and sent as one line
      this.pending.texts.push(j.text); this.pending.tStop = about.tStop; this.page.heard = this.joined(this.pending.texts); this.show(); return;
    }
    const over = about.playing && this.spoken ? [...this.spoken] : null;
    const before = this.ears.cfg.merge && !about.playing && j.action === "send" && this.mine && !this.mine.sound ? this.mine : null;
    if (this.ctrl) this.ctrl.abort();
    this.out.hush();
    if (this.turning) await this.turning;
    if (gen !== this.gen) return;
    if (j.action === "ask") { this.turn({ kind: "speak", body: { text: j.ask }, shown: j.ask }); return; }
    let text = j.text;
    const body = { voice: true, ...(over ? { spoken: over } : {}) };
    if (before) {  // spoken on before the reply was heard: one line with the last
      body.replaces = before.text;
      text = before.text.replace(/[。、]$/, "") + (/[？！?!]$/.test(before.text) ? "" : before.ending === "done" ? "。" : "、") + text;
    }
    this.say(text, { body, ending: j.ending, react: before ? null : j.react, tStop: about.tStop });
  }

  joined(texts) { return texts.map((t) => t.trim()).filter(Boolean).map((t, i, a) => (i < a.length - 1 && !/[。、？！?!]$/.test(t) ? t + "。" : t)).join(""); }

  ownVoice(text) {
    const t = plain(text), at = this.now();
    this.clips = this.clips.filter((c) => at - c.t < ECHO_MS);
    return !!t && this.clips.some((c) => { const x = plain(c.text); return x === t || (t.length >= 3 && x.includes(t)); });
  }

  // the fixed lines, in order; false when there is none yet (a new voice, a new the server)
  clip(list, reply = {}) {
    for (const c of list || []) this.out.play(c.url, { text: c.text, reply, onStart: () => { this.clips.push({ text: c.text, t: this.now() + 1500 }); this.show(); } });
    if (list?.length) this.out.then(() => { this.active = this.now(); this.show(); });
    return !!list?.length;
  }

  async summon(rest, tStop) {
    const gen = this.gen;
    this.wipe(); this.page.heard = rest; this.spoken = null;
    this.pending = { texts: rest ? [rest] : [], tStop }; this.mode = "talk"; this.active = this.now(); this.show();
    let r;
    try { r = await this.api.summon(rest); } catch (e) {
      if (gen !== this.gen) return;
      this.pending = null; this.mode = "wait"; this.host.count("failed");
      this.tellScreen(e.message); return;
    }
    if (gen !== this.gen) return;
    if (r.state === "busy") { this.block(r.message, r.say); return; }
    this.blocked = null;
    if (r.state === "answered") {
      this.pending = null; this.mode = "wait";
      const words = r.answer, aloud = this.clip(r.say);
      this.page.said = [words]; this.host.waited(this.now() - tStop); this.show();
      if (!aloud || r.say.some((c) => c.text.includes("画面"))) this.notice({ kind: "answer", title: this.name, body: words });
      return;
    }
    if (r.state === "ready") { this.server = "ready"; if (!rest) this.clip(r.say); this.ready(); return; }
    if (this.server === "ready") { this.ready(); return; }  // it was ready before this answer came
    if (this.pending) this.clip(r.say);
    this.show();
  }

  // a word that ends the talk: a short answer, and back to waiting for the call. The microphone stays open; the server stays
  // loaded for some minutes and gives way to whoever needs the GPU, as after 「マイクを止める」.
  async bye(kind, playing = false) {
    const spoken = playing && this.spoken ? [...this.spoken] : null;
    this.host.count("finished");
    const q = this.quiet(), gen = this.gen;
    if (spoken) this.api.over(spoken).catch(() => {});  // how far the reading came
    this.blocked = null; this.wipe();
    await q;
    if (gen !== this.gen) return;
    const some = () => { const a = this.lines[kind] || []; return a.length ? [a[this.byes++ % a.length]] : []; };
    let say = some();
    if (!say.length) { await this.greet(); if (gen !== this.gen) return; say = some(); }  // made since the line to the server came up
    const words = say[0]?.text || (kind === "night" ? "はーい、おやすみ。" : "はーい、またね。");
    if (!this.clip(say) && this.server === "ready") await this.turn({ kind: "speak", body: { text: words }, shown: words });
    else { this.page.said = [words]; this.show(); }
    if (gen === this.gen && this.mode === "wait") this.rest();
  }

  // who to talk with, kept on the server; her reply, voice and name come from the next reply on
  async setCharacter(profile) {
    const r = await this.api.character(profile);
    await this.greet();
    return r;
  }

  // the two times kept on the server (the settings)
  async setTimes(v) {
    const r = await this.api.times(v);
    this.times = { ...this.times, ...r }; this.follow = r.follow_seconds || this.follow;
    return this.times;
  }

  // the server is ready: what was said meanwhile goes now
  ready() {
    const p = this.pending;
    if (!p) return;
    this.pending = null; this.active = this.now(); this.page.note = "";
    const text = this.joined(p.texts);
    if (text) this.say(text, { body: { voice: true }, tStop: p.tStop }); else this.show();
  }

  // the GPU is at other work: nothing is stopped for it. the server looks when it is free and says so (gpu); the answer is not
  // started by itself then (nobody may be there any more): the notice asks to call again.
  block(why, say = null) {
    this.pending = null; this.mode = "wait"; this.blocked = why || "サーバーの GPU を、ほかの仕事が使っています。"; this.host.count("busy");
    if (!this.clip(say || (this.lines.busy || []).slice(0, 1))) this.notice({ kind: "answer", title: "今は話せません", body: this.blocked + "\n空いたら知らせます。" });
    this.show();
  }

  gpu(e) {
    if (!this.blocked) return;
    if (e.busy) { this.blocked = e.message || this.blocked; return; }
    this.blocked = null; this.page = { heard: "", said: [], note: "GPU が空きました。" };
    this.notice({ kind: "free", title: "話せるようになりました", body: `サーバーの GPU が空きました。「ねえ、${this.name}」と呼んでください。` });
    if (!this.locked && !this.muted) this.clip((this.lines.free || []).slice(0, 1));
  }

  unblock() { this.blocked = null; this.wipe(); this.show(); }  // 「待つのをやめる」

  lost(why) {
    this.pending = null; this.mode = "wait"; this.host.count("failed");
    this.clip((this.lines.failed || []).slice(0, 1));
    this.tellScreen(why || "準備できませんでした");
  }

  tellScreen(words) { this.note(words); this.notice({ kind: "answer", title: this.name, body: words }); }

  // ----- a turn -----

  say(text, { body, ending = null, react = null, tStop }) {
    this.page = { heard: text, said: [], note: "" };
    const mine = this.mine = { text, ending, sound: false };
    this.host.count("turn");
    this.turn({ kind: "chat", body: { text, ...body }, mine, tStop });
    if (react) this.out.react(react.url, () => mine.sound || this.mine !== mine).then((skipped) => {
      if (!skipped) this.clips.push({ text: react.text, t: this.now() });
      this.api.reacted(react.text, skipped).catch(() => {});
    });
  }

  turn({ kind, body, mine = null, tStop = null, shown = null, item = null }) {
    const ctrl = this.ctrl = new AbortController(), reply = {}, said = [], sentences = [], gen = this.gen;
    this.spoken = kind === "speak" ? null : said;
    if (shown) this.page = { ...this.page, said: [shown], note: "" };
    const run = async () => {
      let first = true, sounds = 0;
      try {
        for await (const e of this.begun(kind, body, ctrl.signal)) {
          if (ctrl.signal.aborted || gen !== this.gen) break;
          if (e.type === "sentence") { sentences[e.i] = e.text; if (!shown) { this.page.said = sentences.filter(Boolean); this.show(); } }
          else if (e.type === "audio") {
            const text = sentences[e.i] || "";
            sounds++;
            this.out.play(e.url, { text, reply, onStart: () => {
              if (first) { first = false; if (mine) mine.sound = true; if (tStop != null) this.host.waited(this.now() - tStop); }
              if (text && !said.includes(text)) said.push(text);
              this.active = this.now(); this.show();
            } });
          } else if (e.type === "done" && e.wait && item) { item.told = false; this.newsAt = this.now() + e.wait * 1000;  // a reading is not over yet (another window's): later
          } else if (e.type === "tts_error") this.page.note = "声を作れなかった文があります";
          else if (e.type === "error") throw Object.assign(new Error(e.message), { code: e.code });
        }
        if (!sounds && mine && !ctrl.signal.aborted) mine.sound = true;
      } catch (e) {
        if (ctrl.signal.aborted || gen !== this.gen) return;
        if (mine) mine.sound = true;
        if (e.code === "not_ready" && kind === "chat") { this.again = { text: body.text, tStop }; return; }  // the server let go meanwhile: wake it for this line
        this.note("うまく返事ができませんでした：" + e.message);
      }
    };
    const done = this.turning = run().finally(() => {
      if (this.turning === done) this.turning = null;
      if (this.ctrl === ctrl) this.ctrl = null;
      this.active = this.now();
      this.out.then(() => { this.active = this.now(); this.show(); });
      const again = this.again; this.again = null;
      if (again && gen === this.gen) { this.server = "stopped"; this.summon(again.text, again.tStop); }
      this.show();
    });
    this.show();
    return done;
  }

  // the answer just spoken over may still be ending on the server: asked again a few times
  async* begun(kind, body, signal) {
    for (let k = 0; ; k++) {
      try { yield* this.api.stream(kind, body, signal); return; } catch (e) {
        if (e.code !== "busy" || k >= 5 || signal.aborted) throw e;
        await new Promise((r) => this.timer.set(r, 400));
      }
    }
  }

  // ----- the buttons -----

  // 「今のは呼んでない」
  async notCalled() {
    this.host.count("not_called");
    const q = this.quiet(); this.wipe(); this.sync();
    await q;
    this.rest(this.server !== "ready");  // still loading for nobody: stopped. Ready: as with 「マイクを止める」
  }
  // 「呼んだのに起きなかった」: counted, and taken as a call
  missed() { this.host.count("missed"); return this.open(); }
  // a press instead of the call
  open() { this.page.note = ""; if (this.mode === "wait" && this.listening()) return this.summon("", this.now()); }
  stop() { if (this.ctrl) this.ctrl.abort(); this.out.hush(); this.show(); }

  // ----- once a second -----

  tick() {
    if (this.mode !== "talk" || this.pending || this.turning || this.out.playing() || this.ears.state === "speaking") return;
    const idle = this.now() - this.active;
    const next = this.news.find((n) => n.state !== "asking" && !n.told);  // the server tells the oldest of them: that is the one marked
    if (idle > (next?.state === "say" ? SAY_AFTER_MS : NEWS_AFTER_MS) && this.server === "ready" && next && this.now() >= this.newsAt) {
      next.told = true;
      this.page = { heard: "", said: [], note: "" };
      this.turn({ kind: "tell", body: {}, item: next });
    } else if (idle > this.follow * 1000) { this.mode = "wait"; this.mine = null; this.spoken = null; this.show(); }
  }

  // ----- news and timers -----

  // はい／中止 to what an errand asks, pressed on this screen (never by voice): {} or { error } in words for the screen. The news
  // goes when the server says the errand is no longer asking.
  async answer(id, askId, yes) {
    if (!this.answers || !askId) return { error: "この PC では答えられません。画面（ブラウザ）で答えてください。" };
    try { await this.api.answer(id, askId, yes); return {}; } catch (e) {
      return { error: e.status === 409 ? "もう答えてあるか、確かめの中身が変わりました。" : e.status === 403 ? "この PC では答えられません。画面（ブラウザ）で答えてください。" : e.message || "答えを送れませんでした。" };
    }
  }

  notice(n) { if (this.locked) this.held.push(n); else this.host.notice(n); }

  gotNews(items) {
    const told = new Set(this.news.filter((n) => n.told).map((n) => n.id + n.state));
    this.news = items.map((n) => ({ ...n, told: told.has(n.id + n.state) }));
    let fresh = false;
    for (const n of items) {
      const key = `${n.id}:${n.state}`;
      if (this.seen.has(key)) continue;
      this.seen.add(key); fresh = true;
      if (n.state === "say") continue;  // said aloud in a moment, as part of the talk: no notice of its own
      if (n.state === "asking") this.notice({ kind: "ask", id: n.id, title: "確かめてほしいこと", body: n.ask || n.text });
      else this.notice({ kind: "news", id: n.id, title: n.state === "failed" ? "うまくいかなかったこと" : "頼んでいたこと", body: n.text + (n.summary ? "\n" + n.summary : "") });
    }
    if (fresh) this.host.seen([...this.seen].slice(-200));
  }

  setTimers() {
    for (const x of this.timers.values()) {
      this.timer.clear(x.handle);
      if (!x.rang) x.handle = this.timer.set(() => this.ring(x), Math.max(0, Math.min(x.due - this.clock(), 2 ** 31 - 1)));
    }
  }

  // rings also while muted, offline or locked; locked: the sound alone
  async ring(x) {
    if (x.rang || x.due > this.clock() + 500) return this.setTimers();
    x.rang = true;
    const voice = !this.locked && x.audio && !this.out.paused ? this.out.load(`timers/${x.id}/audio`) : null;
    if (voice) await voice.catch(() => {});  // the server forgets it once it has rung
    this.timerDone(x.id, "rung");
    this.host.notice({ kind: "timer", id: x.id, title: "タイマー", body: this.locked ? "時間です。" : x.text });
    this.show();
    await this.host.beep();
    if (voice && !this.locked && !this.out.paused) this.out.play(voice, { text: x.text, onStart: () => this.clips.push({ text: x.text, t: this.now() + 1500 }) });
  }

  cancelTimer(id) { const x = this.timers.get(id); if (x) { this.timer.clear(x.handle); this.timers.delete(id); this.timerDone(id, "cancelled"); this.show(); } }

  timerDone(id, state) {
    this.api.timer(id, state).then(() => this.unposted.delete(id), (e) => { if (e.code === "not_found") this.unposted.delete(id); else this.unposted.set(id, state); });
  }
}
