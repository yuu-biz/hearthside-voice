"""The resident client (the PC app, companion/desktop): what it needs beside the conversation itself (companion.py).

- wake: is this piece of speech a call (「ねえ、ソラ」; call.py)? Only that comes back; what others say is neither answered, kept
  nor logged.
- summon: wake the companion up (gpu0, the LLM, the voice), or say why not now. Nothing that runs is stopped for it.
- events: one stream from the server to the client: the state, the errands' news, the timers.
- clips: a few fixed lines (「はーい。」, "not now") in the voice in use, made while the companion is awake and idle, so they
  can be said while it sleeps.

A client is who the house's auth lets in (e.g. a token's scope): these, and the conversation's own calls (listen,
chat, audio, ...). It does not read the conversation's history, change the character or the voice, or use the rest of
the house. What it needs of the house (the gate, the places) comes through the ports (companion_ports.House)."""
import asyncio
import functools
import hashlib
import json
import os
import re
import signal
import threading
import time
from typing import Literal

from fastapi import Depends, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from . import companion, errands, quick
from .companion.light import ref_key
from .companion_routes import legacy, may_answer, route

TIMES = {"follow_seconds": (10, 300), "idle_minutes": (1, 30)}  # what a client may change, and how far (PUT desk/times)
# the switches it may change too (on or off), which are the conversation's settings ([companion]) and count for the page as
# well: reactions, the short sound of listening (「うん。」) before a reply (not everyone
# likes it). Off, the reply's first piece is cut after its first 文節 so that it is heard sooner (quiet_first_phrase_chars).
SWITCHES = ("reactions",)

# ---------- the fixed lines ----------

LINES = {
    "ack": ["はーい。", "うん、なあに？"],
    "bye": ["はーい、またね。", "うん、またね。"],  # the client heard a word that ends the talk (its finish.mjs)
    "night": ["はーい、おやすみ。"],
    "wait": ["ちょっと待ってね、今、準備するから。"],
    "busy": ["ごめんね、今は別の仕事で手がふさがってて、できないんだ。あとでまた呼んでね。"],
    "free": ["お待たせ。もう話せるよ。"],
    "failed": ["ごめんね、うまく準備できなかった。少ししてから、また呼んでね。"],
    "timer": ["うん、測っておくね。"],
    "screen": ["画面に出しておいたよ。"],
}
NOW = re.compile(r"^今は、(午前|午後)(\d{1,2})時(?:(\d{1,2})分|ちょうど)だよ。$")
PAGE_ONLY = quick.RINGS  # not needed where the app itself answers: it is open, and it rings
AT_ONCE = re.compile(r"時|分|秒|タイマー|何日|曜|日付")  # small things that need no GPU ...
SKY = re.compile(r"天気|気温|降水|雨|雪|傘|晴")  # ... but a forecast is better read aloud: awake


def hour_line(half, h):
    return f"今は、{half}{h}時"


def all_lines():
    """Every fixed line, the ones needed first."""
    out = [t for ts in LINES.values() for t in ts]
    out += [hour_line(a, h) for a in ("午前", "午後") for h in range(12)] + ["ちょうどだよ。"] + [f"{m}分だよ。" for m in range(1, 60)]
    return out


@functools.lru_cache(maxsize=16)
def _sha256(path, mtime_ns, size):  # the times are in the key: a sample written again is read again
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Clips:
    """<data>/companion/<id>/clips/<hash>.wav: the fixed lines in each voice they were made in.

    A voice may bring its own WAV for a line (a take the owner chose): <sample>.clips.json beside its sample <sample>.wav (or .pt),
    {"ref_sha256": "<of the sample>", "clips": {"<the line as in LINES>": "<WAV, from that directory>"}}. It is played as it
    is instead of a made one, only while that very sample is the voice; other lines and voices are made as ever."""

    def __init__(self, comp, log):
        self.comp, self.log = comp, log
        self.making = threading.Lock()

    @property
    def dir(self):  # the character's own (it changes with who is talked with)
        return os.path.join(self.comp.history.dir, "clips")

    def _own(self, text, ref):
        """The voice's own WAV for this line, or None (none listed, the sample was replaced, the file is gone)."""
        if not ref:
            return None
        try:
            with open(os.path.splitext(ref)[0] + ".clips.json", encoding="utf-8") as f:
                d = json.load(f)
            p = os.path.join(os.path.dirname(ref), d["clips"][text])
            st = os.stat(ref)
            return p if os.path.isfile(p) and d["ref_sha256"] == _sha256(ref, st.st_mtime_ns, st.st_size) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _file(self, text, private_ok=True):
        c = self.comp
        ref, name = c.voice_ref(private_ok, make=False)
        own = self._own(text, ref)
        if own:  # a name of its own: a client that keeps the clips by their URL takes the new one
            try:
                st = os.stat(own)
                return hashlib.sha256(f"{text}|{ref}|{own}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16] + ".wav"
            except OSError:
                pass
        try:
            src = ref_key(c.house.voices, ref, file=True) if ref else f"{c.character.get('voice_caption')}|{c.character.get('voice_seed')}"
        except OSError:
            src = name
        sound = f"|{c.character['speed']}|{c.character['eq']}" if c.character.get("speed", 1.0) != 1.0 or c.character.get("eq") else ""  # the speed and the sound of a clip (none: as before)
        return hashlib.sha256(f"{text}|{src}|{c.s['tts_num_steps']}{sound}".encode()).hexdigest()[:16] + ".wav"

    def _where(self, text, private_ok):
        return self._own(text, self.comp.voice_ref(private_ok, make=False)[0]) or os.path.join(self.dir, self._file(text, private_ok))

    def get(self, text, private_ok=True):
        f = self._file(text, private_ok)
        return {"text": text, "url": f"companion/desk/clips/{f}"} if os.path.exists(self._where(text, private_ok)) else None

    def some(self, kind, private_ok=True):
        return [x for x in (self.get(t, private_ok) for t in LINES[kind]) if x]

    def path(self, name, private_ok):
        """The file, if it is a fixed line in the voice this client may hear."""
        if not re.fullmatch(r"[0-9a-f]{16}\.wav", name):
            return None
        for t in all_lines():
            if self._file(t, private_ok) == name:
                p = self._where(t, private_ok)
                return p if os.path.exists(p) else None
        return None

    def make(self, quiet):
        """Make what is missing, one at a time, while the companion is awake and nobody talks with it."""
        c = self.comp
        if not self.making.acquire(blocking=False):
            return 0
        n = 0
        try:
            os.makedirs(self.dir, mode=0o700, exist_ok=True)
            for t in all_lines():
                p = self._where(t, True)
                if os.path.exists(p):
                    continue
                if c.state != "ready" or c.turn_lock.locked() or time.time() - c.last_used < quiet:
                    return n
                try:
                    c.voice.speak(t, p + ".tmp.wav", int(c.character["voice_seed"]), c.voice_ref(True)[0])
                    if self._where(t, True) != p:  # the voice was changed meanwhile: not under the other voice's name
                        os.unlink(p + ".tmp.wav")
                        return n
                    os.replace(p + ".tmp.wav", p)
                except (companion.CompanionError, AttributeError, OSError, ValueError) as e:
                    self.log(f"desk: a fixed line was not made: {type(e).__name__}")
                    return n
                n += 1
            return n
        finally:
            self.making.release()
            if n:
                self.log(f"desk: {n} fixed lines made")


# ---------- the desk ----------

def since_ja(since):
    try:
        m = int((time.time() - time.mktime(time.strptime(since[:19], "%Y-%m-%dT%H:%M:%S"))) / 60)  # the gate writes local time
    except (TypeError, ValueError):
        return ""
    return f"（{m} 分前から）" if 0 < m < 60 else f"（{m // 60} 時間前から）" if m >= 60 else ""


class Desk:
    def __init__(self, house, comp, log, reserved=lambda: None):
        self.s = companion.defaults.read(house.places, "desk")
        self.house, self.gate, self.comp, self.log, self.reserved = house, house.gate, comp, log, reserved
        self.times_path = os.path.join(house.places.data(), "companion", "desk.json")
        kept = self._times()
        self.s.update(kept)
        comp.s.update({k: kept[k] for k in SWITCHES if k in kept})
        comp.idle_by = lambda: self.s["idle_minutes"] if self.started is not None and self.started == comp.started_at else None
        self.clips = Clips(comp, log)
        self.started = None  # comp.started_at of the conversation this client started
        self.heard_at = 0.0
        self.acks = 0
        self.lock = threading.Lock()
        self.rest_at, self.rest_till = None, 0.0  # since when nobody listens; the conversation stays loaded a while (rest)
        self.gpu = None  # while a client waits for the GPU: {"busy", "message"} (events)
        self.asked_at = self.free_at = self.waited = None
        self.watching, self.watch_lock = False, threading.Lock()
        self.talked_at = self.reads_till = self.paused_at = self.longest = 0.0  # what tells that the client went back to waiting (waits)
        self.paged = False  # the page talks in it too: it listens by its own rules

    # ----- the two times the owner sets in the client -----

    def _times(self):
        try:
            with open(self.times_path, encoding="utf-8") as f:
                d = json.load(f)
            return {**{k: d[k] for k, (lo, hi) in TIMES.items() if type(d.get(k)) is int and lo <= d[k] <= hi}, **{k: d[k] for k in SWITCHES if type(d.get(k)) is bool}}
        except (OSError, ValueError, AttributeError):
            return {}

    def set_times(self, new):
        """Kept in <data>/companion/desk.json, above the house's [desk]; from now on, also for the conversation under way."""
        with self.lock:
            keep = {**self._times(), **{k: v for k, v in new.items() if (k in TIMES or k in SWITCHES) and v is not None}}
            os.makedirs(os.path.dirname(self.times_path), mode=0o700, exist_ok=True)
            with open(self.times_path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(keep, f)
            os.replace(self.times_path + ".tmp", self.times_path)
            self.s.update(keep)
            self.comp.s.update({k: keep[k] for k in SWITCHES if k in keep})
        return self.times()

    def times(self):
        return {**{k: self.s[k] for k in TIMES}, **{k: bool(self.comp.s[k]) for k in SWITCHES}, "limits": {k: list(v) for k, v in TIMES.items()}}

    def settings(self, owner=False):
        """What the house keeps of the settings (GET /api/v1/settings): the times and switches (times) and the usual place for the
        weather, which only the owner's page is told."""
        return {**self.times(), "place": self.comp.quick.view().get("place") if owner else None}

    # ----- may it wake now? -----

    def llm_at_work(self):
        return self.gate.at_work(self.comp.s["model"])

    def held(self, holder):
        return f"サーバーの GPU を、{self.gate.who(holder)}が使っています{since_ja((holder or {}).get('since'))}"

    def busy(self):
        """(code, words for the screen) when the companion cannot be woken now, else None."""
        if self.comp.state in ("ready", "starting"):
            return None
        if r := self.reserved():
            return "reserved", f"今は予約の時間です（{r.name}、{r.end:%H:%M} まで）"
        if h := self.gate.holder():
            return "gpu_busy", self.held(h)
        if self.comp.portal_busy():
            return "gpu_busy", "サーバーの GPU を、別の仕事が使っています"
        if m := self.llm_at_work():
            return "gpu_busy", f"サーバーの GPU で、別のモデル（{m}）が答えを書いています"
        return None

    # ----- waiting: for the GPU to be free, or with the GPU for the client to come back -----

    def watch(self):
        """One thread while there is something to wait for."""
        with self.watch_lock:
            if not self.watching:
                self.watching = True
                threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        while not EXIT.is_set():
            try:
                self.look_rest()
                self.look_wait()
                self.look_gpu()
            except Exception as e:  # noqa: BLE001 - the LLM server away for a moment: looked at again
                self.log(f"desk watch: {type(e).__name__}")
            with self.watch_lock:
                if self.rest_at is None and not self.mine() and not (self.gpu and self.gpu["busy"]):
                    self.watching = False
                    return
            time.sleep(1)

    def look_gpu(self, now=None):
        """After "not now": is the GPU free? (events `gpu`) -> still to look."""
        now = now or time.time()
        if not self.gpu or not self.gpu["busy"]:
            return False
        if self.comp.state in ("ready", "starting") or now > self.asked_at + self.s["watch_hours"] * 3600:
            self.gpu = None
            return False
        if b := self.busy():
            self.free_at, self.gpu = None, {"busy": True, "message": b[1]}
            return True
        self.free_at = self.free_at or now
        if now < self.free_at + self.s["free_seconds"]:  # between two jobs of a queue it is free for a moment
            return True
        self.gpu = {"busy": False, "message": None}
        return False

    def look_rest(self, now=None):
        """While nobody listens: put the companion down when its time is over or someone needs the GPU -> still to look."""
        c, now, at = self.comp, now or time.time(), self.rest_at
        if at is None or c.state not in ("ready", "starting") or self.started != c.started_at:
            self.rest_at = None
            return False
        if c.last_used > at + 20:  # talked with again, from the page: the usual rules
            self.rest_at = None
            return False
        if now >= self.rest_till:
            why = f"the desk client rested for {(now - at) / 60:.0f} min"
        elif r := self.reserved():
            why = f"reserved: {r.name}"
        elif not (why := self.wanted()):
            return True
        self.put_down(why)
        return False

    def wanted(self):
        """Who waits for the GPU we hold, in words for the log, or None."""
        if self.gate.waiting():
            return "another job waits for the GPU"
        if self.comp.state == "ready" and (other := [m for m in self.gate.running() or [] if m != self.comp.s["model"]]):
            return f"{other[0]} was loaded"
        return None

    # The client goes back to waiting for the call by itself, follow_seconds after the last word or the end of the reading,
    # and does not say so (only a rest is told). So it is reckoned here, rather late than early: never in a talk.

    def mine(self):
        return self.comp.state in ("ready", "starting") and self.started is not None and self.started == self.comp.started_at

    def talked(self, page=False):
        """Something of the conversation came in: a line, or what was heard (also over the reading, which then stops for as
        long as that takes, at most max_speech_s, and may read its clip again)."""
        now = time.time()
        if now < self.reads_till:
            self.reads_till += min(now - self.paused_at, self.comp.s["vad_client"].get("max_speech_s", 20)) + self.longest
            self.paused_at = now
        self.talked_at, self.paged = now, self.paged or page

    def sent(self, ev):
        """An event of an answer goes out: the client reads its clips aloud one after the other."""
        self.talked_at = now = time.time()
        if ev.get("type") == "audio":
            secs = ev.get("seconds") or 0
            self.longest = max(self.longest, secs)
            self.reads_till = max(self.reads_till, now) + secs + max(self.comp.s["gaps_ms"].values(), default=0) / 1000

    def waits(self, now=None):
        """The conversation this client started is loaded, and the client is back to waiting for the call."""
        c, now = self.comp, now or time.time()
        if not self.mine() or c.state != "ready" or self.rest_at is not None or self.paged or c.turn_lock.locked():
            return False
        slack = c.s["vad_client"].get("max_speech_s", 20) + 10  # a line begun at the last moment is known here when it ends
        return now > max(self.talked_at, self.reads_till, c.last_used) + self.s["follow_seconds"] + slack

    def look_wait(self, now=None):
        """Back to waiting: whoever waits for the GPU gets it; nobody: it stays loaded for idle_minutes (tick)."""
        if self.waits(now) and (why := self.wanted()):
            self.put_down(why, now)

    def put_down(self, why, now=None):
        with self.lock:  # not between a call (summon) and its answer
            if self.rest_at is None and not self.waits(now):
                return False
            self.rest_at = None
            self.comp.stop(why)
            return True

    def give_way(self, why):
        """Before the house itself takes the GPU for something else. Returns when gpu0 is free of us (a start on its way
        sees the stop at its next step)."""
        if not self.put_down(f"gives way: {why}"):
            return
        for _ in range(400):
            if not self.gate.ours(self.gate.holder()):
                return
            time.sleep(0.1)

    # ----- the calls -----

    def wake(self, src, early=False, was_called=False):
        """One utterance heard while waiting -> {"wake": false}, or {"wake": true, "rest", "ending"}. was_called: the call was
        heard in its beginning already, this is what follows."""
        c = self.comp
        self.heard_at = time.time()
        pcm, secs = companion.decode_audio(src, 20)
        no = {"wake": True, "rest": "", "ending": "call"} if was_called else {"wake": False}
        if secs < 0.3 or companion.loudest_db(pcm) < c.s["stt_silence_db"]:
            return no
        if c.s["stt_vad"] and c.vad_cmd:
            sp = c.speech_seconds(pcm)
            if sp is not None and sp < c.s["vad_min_speech_s"]:
                return no
        if not c.has_voice(pcm):
            return no
        text = c.call.fix(c.stt.transcribe(pcm, prompt=c.stt_prompt(), early=early, keywords=c.stt_keywords())["text"])
        if not companion.kana_core(text) and c.s["stt_retry_empty"] and not was_called and secs <= 2:  # a lone 「ソラ」 is sometimes nothing to it
            text = c._hear_again(pcm, c.call.only).get("text", "")
        return self._called(text, secs, was_called)

    def wake_text(self, text, seconds, was_called=False):
        """As wake, for what the client's own ears made of the utterance (P5: the ears at the client); seconds: how long it was."""
        self.heard_at = time.time()
        if seconds < 0.3 or not str(text or "").strip():
            return {"wake": True, "rest": "", "ending": "call"} if was_called else {"wake": False}
        return self._called(self.comp.call.fix(str(text)[:2000]), seconds, was_called)

    def _called(self, text, secs, was_called):
        c = self.comp
        no = {"wake": True, "rest": "", "ending": "call"} if was_called else {"wake": False}
        rest = c.call.called(text)
        if rest is None and was_called and not companion.judge_heard(text, secs):
            rest = text.strip()
        if rest is None:
            return no
        return {"wake": True, "rest": rest, "ending": companion.ending_of(rest) if companion.kana_core(rest) else "call"}

    def summon(self, text="", private_ok=True):
        """Wake the companion for a line (or for nothing yet). {"state": answered | ready | starting | busy | failed,
        "say": [clips to play, in order], "answer": words for the screen, "message": why not}."""
        c, say = self.comp, lambda kind: self.clips.some(kind, private_ok)[:1]
        with self.lock:
            self.rest_at = self.gpu = None  # back, or asking anew
            self.talked_at, self.paged = time.time(), False
            self.reads_till = self.paused_at = self.longest = 0.0
            busy = self.busy()
            if text and c.s["quick"] and c.state != "ready" and (busy or AT_ONCE.search(text) and not SKY.search(text)):
                if a := c.quick.reply(text):  # the time, timers, the weather by rule
                    a = a.replace(PAGE_ONLY, "")
                    return {"state": "answered", "answer": a, "say": self.said(a, private_ok), "message": None}
            if busy:
                self.wait_for_gpu(busy[1])
                return {"state": "busy", "reason": busy[0], "message": busy[1], "say": say("busy"), "answer": None}
            acks = self.clips.some("ack", private_ok)
            self.acks += 1
            ack = [acks[self.acks % len(acks)]] if acks and not text else []
            if c.state == "ready":
                return {"state": "ready", "say": ack, "answer": None, "message": None}
            if c.state != "starting":
                try:
                    c.start(True)
                except (self.gate.Busy, companion.CompanionError):  # taken between the look and the start
                    self.wait_for_gpu("サーバーの GPU を、別の仕事が使い始めました")
                    return {"state": "busy", "reason": "gpu_busy", "message": self.gpu["message"], "say": say("busy"), "answer": None}
                self.started = c.started_at
                self.watch()
            return {"state": "starting", "say": ack or say("wait"), "answer": None, "message": None}

    def said(self, answer, private_ok):
        """The clips that say a quick answer without the GPU: the time word for word, else that it is done or on the screen."""
        if m := NOW.match(answer):
            parts = [self.clips.get(hour_line(m[1], int(m[2])), private_ok), self.clips.get(f"{int(m[3])}分だよ。" if m[3] else "ちょうどだよ。", private_ok)]
            if all(parts):
                return parts
        return self.clips.some("timer" if re.search(r"だね、測るよ。", answer) else "screen", private_ok)[:1]

    def wait_for_gpu(self, message):
        self.gpu, self.asked_at, self.free_at = {"busy": True, "message": message}, time.time(), None
        self.watch()

    def rest(self, now=False):
        """Nobody listens at the client (if its call started this). What is loaded stays for rest_minutes: whoever comes
        back soon talks at once (loading takes 25 s), and whoever needs the GPU gets it at once (look_rest, give_way).
        now: do not wait (the PC goes to sleep, or it was no call at all)."""
        c = self.comp
        if c.state not in ("ready", "starting") or self.started != c.started_at:
            return False
        self.rest_at = time.time()
        self.rest_till = self.rest_at + (0 if now else min(self.s["rest_minutes"], self.s["idle_minutes"]) * 60)
        if now and not c.turn_lock.locked():
            self.put_down("the desk client rests")
        else:
            self.watch()
        return True

    def view(self, private_ok=True):
        c = self.comp
        return {"name": c.character["name"], "state": c.state, "vad": {**c.s["vad_client"], "wasm": bool(c.vad_wasm_files())}, "gaps_ms": c.s["gaps_ms"],
                "names": [c.character["name"], *(c.character.get("heard_as") or [])], **self.who(), **self.times(), "clips": {k: self.clips.some(k, private_ok) for k in LINES}}

    def who(self):
        """Who is talked with, and who could be: the client may choose among them (PUT /character)."""
        c = self.comp
        return {"profile": c.profile, "characters": [{"profile": x["profile"], "name": x["name"]} for x in c.characters()]}

    def tick(self, now=None):
        """Every 30 s (main.housekeeping): give gpu0 back, keep the recognizer loaded while the client listens, make the fixed lines."""
        c, now = self.comp, now or time.time()
        if c.state == "ready" and self.started == c.started_at and self.rest_at is None and not c.turn_lock.locked() and now > c.last_used + self.s["idle_minutes"] * 60:
            c.stop(f"idle for {self.s['idle_minutes']} min (desk)")
        if now < self.heard_at + self.s["warm_minutes"] * 60:
            if c.stt.alive():
                c.stt.last_used = max(c.stt.last_used, now - 60)
            else:
                threading.Thread(target=c.warm_stt, daemon=True).start()
        if c.state == "ready" and self.heard_at and not c.turn_lock.locked():
            threading.Thread(target=self.clips.make, args=(self.s["clip_quiet_seconds"],), daemon=True).start()

    # ----- what the server tells -----

    def now(self):
        """{kind: what the client should know now}; a kind is sent again when it changes."""
        c = self.comp
        names, me = c.errands.names, c.character["id"]  # asked of another character than the one talked with: whose it was
        news = [{"id": t["id"], "state": t["state"], "text": t["text"], "summary": t.get("summary") or "",
                 "ask": (t.get("ask") or {}).get("text") if t["state"] == "asking" else None,
                 "ask_id": (t.get("ask") or {}).get("id") if t["state"] == "asking" else None,  # what a client with the mark answers to
                 "asked_of": names.get(errands.origin_of(t)) if errands.origin_of(t) not in (None, me) else None} for t in c.errands.news()]
        out = {"state": {"state": c.state, "detail": c.detail, "error": (c.error or {}).get("message"), "code": (c.error or {}).get("code")}, "news": {"items": news},
               "character": {"name": c.character["name"], "names": [c.character["name"], *(c.character.get("heard_as") or [])], **self.who()}}
        if c.state == "error" and (c.error or {}).get("code") == "gpu_busy" and self.started == c.started_at and not self.gpu and self.waited != c.started_at:
            self.waited = c.started_at  # taken while it was getting ready: the client waits for the GPU too
            self.wait_for_gpu("サーバーの GPU を、別の仕事が使い始めました")
        if g := self.gpu:
            out["gpu"] = g
        # `left` changes all the time and is not what changed: the client gets it fresh when the list does
        out["timers"] = {"timers": [{k: t.get(k) for k in ("id", "label", "text", "due", "state")} | {"audio": bool(t.get("audio"))} for t in c.quick.timers()]}
        return out


EXIT = threading.Event()  # the server is stopping: the open streams end, or uvicorn would wait for them


def watch_exit():
    """Set EXIT at the signal uvicorn stops for. (Not in the main thread, as in tests: nothing to do.)"""
    def wrap(sig):
        before = signal.getsignal(sig)

        def on(n, frame):
            EXIT.set()
            if callable(before):
                before(n, frame)
        signal.signal(sig, on)
    try:
        wrap(signal.SIGTERM)
        wrap(signal.SIGINT)
    except ValueError:
        pass


class Summon(BaseModel):
    text: str = Field("", max_length=2000, description="what was said after the call, if anything")


class WakeHeard(BaseModel):
    text: str = Field(..., max_length=2000, description="what the client's own speech to text made of the utterance")
    seconds: float = Field(..., ge=0, le=60, description="how long the utterance was")
    called: bool = Field(False, description="as for /device/wake: an earlier part of it was the call, this is the rest")


class ClientParts(BaseModel):
    parts: list[str] = Field(..., max_length=20, description="the names of the parts at the client ([parts.<name>] at = \"client\") this client runs; [] for none")


class Rest(BaseModel):
    now: bool = Field(False, description="true: give the GPU back at once instead of staying loaded for a while")


class Times(BaseModel):
    model_config = ConfigDict(extra="forbid")  # these and nothing else of the house's settings
    follow_seconds: int | None = Field(None, ge=TIMES["follow_seconds"][0], le=TIMES["follow_seconds"][1], strict=True, description="silent for this long: back to waiting for the call")
    idle_minutes: int | None = Field(None, ge=TIMES["idle_minutes"][0], le=TIMES["idle_minutes"][1], strict=True, description="not talked with for this long: the GPU is given back")
    reactions: bool | None = Field(None, strict=True, description="the short sound of listening (「うん。」) before a reply; off: the reply's first words are read sooner (also for the page)")


class Character(BaseModel):
    profile: str = Field(max_length=40, description="a `profile` of GET /api/v1/companion/desk \"characters\"")


class Whose(BaseModel):
    profile: str = Field(max_length=40, description="the `profile` the client shows (GET /api/v1/device): another one talked with by now is refused (409)")


class TimerEnd(BaseModel):
    state: Literal["rung", "cancelled"]


class UsualPlace(BaseModel):
    place: str = Field("", max_length=40, description='a city, town or village in Japan; "" for none')


def routes(app, auth, desk, save_recording, ApiError):
    """家の認証（auth.client: 認証済みの利用者を返す依存関係。auth.owner(c): それがオーナーの画面か）と、録音の保存処理、エラー型を家から受け取る。
    Each path of contract/hearthside-api-v1.json that the resident client takes is here; the ones of before A6 (under
    /api/v1/companion/desk) answer as they did."""
    P = "/api/v1/companion/desk"  # before A6
    who = auth.client

    def owner_only(c, what):
        if not auth.owner(c):
            raise ApiError(403, "forbidden", f"only the owner's page {what}")

    @route(app, "get", "/api/v1/device", P)
    def desk_view(c=Depends(who)):
        """For the resident client at its start: the name, how to cut speech (vad), the fixed lines it may play, the settings
        (as GET /api/v1/settings), who it may talk with (as GET /api/v1/characters), and `answers`: whether this client may answer
        what an errand asks from its own screen (POST /api/v1/errands/{tid}/answer; its token has the mark)."""
        return {**desk().view(c.private_voices), "answers": may_answer(auth, c)}

    @route(app, "put", "/api/v1/character")
    async def character_choose(body: Character, c=Depends(who)):
        """Choose who to talk with (kept across restarts). Between turns it is at once; in the middle of one, from the next
        reply on: the reply being made goes on with the one who began it. The conversation, the voice chosen and the fixed
        lines are each one's own. -> {profile, applied, characters}"""
        d = desk()
        r = await asyncio.to_thread(d.comp.choose, body.profile)
        d.log(f"companion character {body.profile} by {c.name}")
        return {**r, "characters": d.comp.characters()}

    @legacy(app, "put", P + "/character")
    async def desk_character(body: Character, c=Depends(who)):
        """The one thing of the companion's person this client may change: the person among those the owner has made."""
        d = desk()
        r = await asyncio.to_thread(d.comp.choose, body.profile)
        return {**r, **d.who()}

    @route(app, "post", "/api/v1/device/wake", P + "/wake")
    async def desk_wake(request: Request, early: bool = False, called: bool = False, c=Depends(who)):
        """One utterance (as for /conversation/listen) heard while waiting: was it a call (「ねえ、ソラ」)? {"wake": false}, or
        {"wake": true, "rest": what followed, "ending"}. called: an earlier part of it was the call, this is the rest (a longer
        piece is sometimes misheard where its beginning was not). Nothing of it is kept or logged."""
        d = desk()
        src = await save_recording(request, d.comp.listen_dir)
        try:
            return await asyncio.to_thread(d.wake, src, early, called)
        finally:
            try:
                os.unlink(src)
            except OSError:
                pass

    @route(app, "post", "/api/v1/device/heard")
    def desk_heard(body: WakeHeard, c=Depends(who)):
        """As /device/wake, for a client whose own ears (a part at the client) wrote the utterance down: the text, not the audio.
        The same answer; nothing of it is kept or logged."""
        return desk().wake_text(body.text, body.seconds, body.called)

    @route(app, "post", "/api/v1/device/parts")
    def desk_parts(body: ClientParts, c=Depends(who)):
        """Which parts at the client this client runs (its own ears or voice; all of them each time, at every connect): ->
        {"parts", "at_client": {role: part}}, the roles it does itself now (where such a part comes first in the role's use).
        The ears at the client: send the text to /conversation/heard and /device/heard instead of the audio."""
        try:
            return desk().comp.declare_parts(c.name, [n[:64] for n in body.parts])
        except companion.CompanionError as e:
            raise ApiError(e.status, e.code, str(e)) from None

    @route(app, "post", "/api/v1/device/summon", P + "/summon")
    async def desk_summon(body: Summon, c=Depends(who)):
        """Called: wake the companion up unless the GPU is at work (nothing is stopped for it), or answer at once what needs
        no GPU (the time, a timer)."""
        r = await asyncio.to_thread(desk().summon, body.text, c.private_voices)
        desk().log(f"desk summon by {c.name}: {r['state']}")
        return r

    @route(app, "post", "/api/v1/device/rest", P + "/rest")
    async def desk_rest(body: Rest | None = None, c=Depends(who)):
        """Nobody listens at the client now (only a conversation it started): the GPU goes back after a few minutes, at once
        when another job needs it, or now."""
        return {"rested": await asyncio.to_thread(desk().rest, bool(body and body.now))}

    @route(app, "get", "/api/v1/settings")
    def settings_view(c=Depends(who)):
        """What the house keeps of the settings, for every client alike: the two times and the switches (reactions: the short
        sound of listening before a reply, one switch for the page and the PC app), the limits, and `place` (the usual place for
        the weather: the owner's page only, null for the others)."""
        return desk().settings(auth.owner(c))

    @route(app, "put", "/api/v1/settings", P + "/times")
    def settings_change(body: Times, c=Depends(who)):
        """The times and switches the owner sets in a client, within limits; what is left out stays. -> as GET /api/v1/settings
        without `place`."""
        r = desk().set_times(body.model_dump())
        desk().log(f"desk times by {c.name}: {r['follow_seconds']} s, {r['idle_minutes']} min, reactions {'on' if r['reactions'] else 'off'}")
        return r

    @route(app, "put", "/api/v1/settings/place")
    def settings_place(body: UsualPlace, c=Depends(who)):
        """The usual place for the weather (a city, town or village in Japan; "" for none): the owner's page only."""
        owner_only(c, "sets the usual place")
        try:
            return desk().comp.quick.set_place(body.place)
        except ValueError as e:
            raise ApiError(422, "bad_place", str(e))

    @route(app, "get", "/api/v1/memory/record", P + "/record")
    def desk_record(before: float | None = None, limit: int = 40, c=Depends(who)):
        """The conversation and the errands to look back at (the owner's page and the PC app's full view): the exchanges
        newest first, `limit` of them older than `before` (an epoch; `more` says whether older ones are left), and, in the
        first page, every errand with its state, times and answer. Only read; nothing is written or logged of it."""
        return desk().comp.record(before, limit)

    @route(app, "post", "/api/v1/memory/record/clear")
    async def record_clear(body: Whose, c=Depends(who)):
        """「会話の記録をリセット」 (the client asked yes first): the conversation with the one talked with now starts empty, on the
        screen and for the model. What was said is put aside, not deleted (GET /api/v1/memory/kept); the other characters'
        conversations, the character's own files (SOUL.md, MEMORY.md) and the errands stay. -> {character, profile, kept}
        (kept: the id it was put aside as, null when it was empty)"""
        d = desk()
        r = await asyncio.to_thread(d.comp.clear_record, body.profile)
        d.log(f"companion record cleared by {c.name}: {r['character']}")
        return r

    @route(app, "get", "/api/v1/memory/kept")
    def record_kept(c=Depends(who)):
        """The records of the one talked with now that were put aside, newest first: {character, profile, name, kept: [{id, t,
        turns, first, last, summary}]}. Only how many and when; nothing of what was said."""
        return desk().comp.kept_records()

    @route(app, "post", "/api/v1/memory/kept/{kid}/restore")
    async def record_restore(kid: str, body: Whose, c=Depends(who)):
        """A record put aside comes back as the conversation; the one of now is put aside in its place. -> {character, profile,
        restored, kept}"""
        d = desk()
        r = await asyncio.to_thread(d.comp.restore_record, kid, body.profile)
        d.log(f"companion record brought back by {c.name}: {r['character']} {kid}")
        return r

    @route(app, "get", "/api/v1/events", P + "/events")
    async def desk_events(c=Depends(who)):
        """Server-sent events, one JSON per data: line: `state`, `news` (errands with something to tell), `timers`, `character`
        (who is talked with, and who could be), and `gpu` while a call was turned down for the GPU ({busy, message}; busy false
        once: it is free); each at the start and when it changes. A comment line every 15 s shows that the line is alive."""
        d = desk()

        async def gen():
            sent, quiet = {}, 0
            while not EXIT.is_set():
                for kind, v in d.now().items():
                    key = json.dumps(v, ensure_ascii=False, sort_keys=True)
                    if sent.get(kind) != key:
                        sent[kind], quiet = key, 0
                        yield "data: " + json.dumps({"type": kind, "now": time.time(), **v}, ensure_ascii=False) + "\n\n"
                await asyncio.sleep(0.5)
                quiet += 1
                if quiet >= 30:
                    quiet = 0
                    yield ": alive\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    def timer(tid):
        q = desk().comp.quick
        if not any(t["id"] == tid for t in q.timers()):
            raise ApiError(404, "not_found", "no such timer")
        return q

    @route(app, "get", "/api/v1/timers")
    def timers_view(c=Depends(who)):
        """The running timers (a client rings each when its `left` seconds are over, then posts rung; `missed`: nobody rang in
        time), and where the weather comes from. `place`, the usual place for the weather: to the owner's page only."""
        v = desk().comp.quick.view()
        return v if auth.owner(c) else {**v, "place": None}

    @route(app, "post", "/api/v1/timers/{tid}", P + "/timers/{tid}")
    def desk_timer_end(tid: str, body: TimerEnd, c=Depends(who)):
        """The client rang it (or showed that it was missed), or the owner called it off."""
        timer(tid)
        desk().comp.timer_end(tid, body.state)
        desk().talked()  # it rings aloud
        return {"ok": True}

    @route(app, "get", "/api/v1/timers/{tid}/audio", P + "/timers/{tid}/audio")
    def desk_timer_audio(tid: str, c=Depends(who)):
        """The words to ring with, in the companion's voice (so not for a client without private voices)."""
        p = timer(tid).audio(tid) if c.private_voices else None
        if not p:
            raise ApiError(404, "not_found", "no such clip")
        return FileResponse(p, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @route(app, "get", "/api/v1/device/clips/{name}", P + "/clips/{name}")
    def desk_clip(name: str, c=Depends(who)):
        """A fixed line (the ones of GET /api/v1/device `clips`), in the voice in use."""
        p = desk().clips.path(name, c.private_voices)
        if not p:
            raise ApiError(404, "not_found", "no such clip")
        return FileResponse(p, media_type="audio/wav", headers={"Cache-Control": "no-store"})
