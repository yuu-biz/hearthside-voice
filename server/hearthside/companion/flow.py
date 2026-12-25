"""The conversation flow: one turn, fixed replies, reading aloud from outside, errands news, and summarizing."""
import os
import re
import threading
import time
import urllib.error

from .. import errand_taken, errands
from .config import AUDIO_RE, CompanionError
from .history import clean_summary, summary_request
from .judge import HOLD_TEXT, hold_of
from .llm import unstick
from .sentences import Reader, one_file


class FlowMixin:
    """Turn execution, fixed replies, speech reading, errand news, record and summarization."""

    def _noting(self, emit):
        """emit, keeping the sentences read aloud for the echo check."""
        def e(ev):
            if ev.get("type") == "sentence":
                now = time.time()
                self.said = [x for x in self.said if now - x[0] < self.s["echo_window_seconds"]] + [(now, ev["text"])]
            emit(ev)
        return e

    def audio_path(self, name, private_ok=True):
        """A clip. For a client without private_voices only the clips of its own speak requests (x...) that were not
        made with a private voice: the conversation's clips (turns, relay) are the owner's."""
        if not AUDIO_RE.match(name or ""):
            return None
        d = os.path.join(self.history.dir, "audio")
        if not private_ok:
            m = re.match(r"^(x\d+)[-.]", name)
            if not m or os.path.exists(os.path.join(d, m.group(1) + ".private")):
                return None
        p = os.path.join(d, name)
        return p if os.path.exists(p) else None

    def ask_again(self, text, emit, private_ok=True):
        """Ask to say it again, in the character's voice (not added to the conversation)."""
        return self.speak(text, emit, None, private_ok)

    def turn(self, user_text, emit, client_gone=lambda: False, private_ok=True, voice=False, spoken=None, replaces=None, tasks_ok=False):
        """replaces: the line before, spoken on before its reply was heard: user_text holds it too, so that exchange is
        taken back. tasks_ok: errands may be found in the line (the client has the scope tasks).
        One exchange. emit(event dict) is called from this thread: delta, sentence, audio, done, error, summary.
        voice: the text came from the microphone (speech to text): the model is told it may hold mistakes (VOICE_NOTE).
        spoken: the user spoke over the last reply as it was read: the sentences of it that were read aloud (the
        reply is kept up to there, with CUT_MARK; see History.cut_last)."""
        if self.state != "ready":
            raise CompanionError("not_ready", "会話が始まっていません")
        if not self.with_llm:
            raise CompanionError("voice_only", "音声のみで起動中です (会話モデルを載せていません)")
        if spoken is not None or replaces:  # the answer still being made is no longer wanted: do not wait for its last clips
            self.unwanted = self.turn_id
        if self.back_stop is not None and self.s["rewrite_preempt"]:  # the back stage gives the one slot to this line, and goes on after it
            self.back_stop.set()
        if self.summary_stop is not None:  # so does a summary: it is tried again after this turn
            self.summary_stop.set()
        t_lock = time.time()
        if not self.turn_lock.acquire(timeout=90):
            raise CompanionError("busy", "前の返事 (または要約) がまだ終わっていません")
        self.lock_waited = time.time() - t_lock
        self.last_voice = bool(voice)
        self.apply_next()
        self.turn_id = mine = object()
        self.over, self.live = 0.0, None
        page_gone, reading = client_gone, None

        def client_gone():
            return page_gone() or self.unwanted is mine
        try:
            self.last_used = time.time()
            if voice and self.react_why:  # the line that came through /listen: what was decided about the sound of listening
                why, self.react_why = ("joined" if replaces else self.react_why), None
                if why not in ("hear", "think"):
                    self.react_run = 0
                    self.reaction_note(f"none_{why}")
                else:
                    self.reaction_note(f"offered_{why}")
            if spoken is not None:
                self.history.cut_last(spoken)
            if replaces:
                self.history.take_back(replaces)
                self.errands.unsay(replaces)
            fixed = self.quick.reply(self.call.without(self.call.fix(user_text))) if self.s["quick"] else None
            fixed = fixed or (self.errands.reply(user_text) if tasks_ok and self.s["tasks"] else None)
            fixed = fixed or (self.hold_reply(user_text) if self.s["hold"] else None)
            if fixed:
                self._say_fixed(user_text, fixed, emit, client_gone, private_ok, voice)
                self._speak_timers()
            else:
                ms = self.history.state["messages"]
                last_reply = ms[-1]["content"] if ms and ms[-1]["role"] == "assistant" else ""
                mine_ok = tasks_ok and self.s["tasks"]
                note = (self.errands.waiting(user_text) if mine_ok else "") + (self.quick.note(user_text) if self.s["quick"] else "") + (self.errands.note(user_text, last_reply) if mine_ok else "")
                # with the back stage, a line that asks for an errand is only taken on here: the reply ends with the sentence
                # that takes it on (「うん、調べてくるね。」), and what it is about is the second bubble's
                take_only = bool(tasks_ok and self.s["tasks"] and self.s["rewrite"] and self.errands.wanted and self.errands.worker_near())  # away: it says so
                self._turn(user_text, emit, client_gone, private_ok, voice, note, take_only)
                if tasks_ok and self.s["tasks"]:
                    if self.errands.can_take(user_text):
                        reading = self.errand_offered(user_text, client_gone(), voice)
                    elif errand_taken.promised(self.history.state["messages"][-1]["content"]) and errand_taken.asks_work(user_text):
                        self.errands.say(errand_taken.CANNOT)  # what the house's worker does not do is not written down: a promise of it is taken back
        finally:
            self.live, self.writing = None, False
            self.last_used = time.time()
            self.turn_lock.release()
        self.maybe_summarize(emit)
        if not client_gone():
            threading.Thread(target=lambda: (reading and reading.join(), self.prime(voice)), daemon=True).start()

    def _reading(self, t0, rs):
        """What was just made into speech plays till about now + this: the pauses between sentences are the page's (gaps_ms, 0.45 s)."""
        end = t0 + (rs.get("first_audio_s") or 0) + (rs.get("audio_seconds") or 0) + 0.5 * max(0, (rs.get("sentences") or 1) - 1)
        self.reading_until = max(self.reading_until, end, time.time())

    def _say_fixed(self, user_text, text, emit, client_gone, private_ok, voice, hidden=False):
        """A reply that is not the model's (an errand confirmed, its news): the events and the history of a turn."""
        n = self.history.state["turns"] + 1
        self._prune_audio(n)
        t0 = time.time()
        ref, vname = self.voice_ref(private_ok)
        rd = Reader(self.voice, os.path.join(self.history.dir, "audio"), str(n), int(self.character["voice_seed"]), self._noting(emit), t0, ref,
                    self.s, stop=client_gone)
        emit({"type": "delta", "text": text})
        rd.feed(text)
        rs = rd.finish()
        stats = {"first_token_s": 0, "first_audio_s": rs["first_audio_s"], "total_s": round(time.time() - t0, 2), "completion_tokens": 0,
                 "sentences": rs["sentences"], "audio_seconds": rs["audio_seconds"], "synth_s": rs["synth_s"], "voice": vname, "fixed": True}
        self._reading(t0, rs)
        self.history.add_turn(user_text, text, stats, voice, hidden)
        emit({"type": "done", "turn": n, "reply": text, "stats": stats, "context_tokens": self.history.state["context_tokens"]})

    def _speak_timers(self):
        """The words of a new timer, made now: they can ring when the companion has stopped, as long as a page or the PC app is open."""
        d = os.path.join(self.shared_dir, "timers")
        for x in self.quick.unspoken():
            os.makedirs(d, exist_ok=True)
            keep = {t["id"] + ".wav" for t in self.quick.timers()}
            for f in set(os.listdir(d)) - keep:
                os.unlink(os.path.join(d, f))
            p = os.path.join(d, x["id"] + ".wav")
            try:
                self.voice.speak(self.quick.ring_text(x), p, int(self.character["voice_seed"]), self.voice_ref(True)[0])
                self.quick.spoken(x["id"], p)
            except (CompanionError, AttributeError, OSError, ValueError) as e:
                self.logf(f"companion timer's words not made (it rings without them): {type(e).__name__}")
                return

    def timer_end(self, tid, state):
        x = self.quick.end_timer(tid, state)
        if state == "rung":
            self.said.append((time.time(), self.quick.ring_text(x)))  # the mic may hear it back

    def record(self, before=None, limit=40):
        """What was said and what was asked for, to look back at: the exchanges of the conversation newest
        first, `limit` before `before`; with the first page, the errands too (state, when they were taken and finished, the answer).
        Only the owner's page asks (main.py)."""
        out = {"name": self.character["name"], "character": self.character["id"], **self.history.record(before, max(1, min(int(limit), 200)))}
        if before is None:
            out["errands"] = [{**e, "finished": e["updated"] if e["state"] in ("done", "failed", "cancelled") else None} for e in self.errands.list()]
        return out

    # ----- errands: found in what is said, confirmed, written down; who carries them out is outside (errands.py) -----

    def errand_offered(self, text, hurry=False, voice=False):
        """The model's reply took something on (「調べてくるね」) or asked whether to (「進めておこうか？」). What to write is read
        from the lines by a request of its own, after the reply (it takes the conversation's place in the one slot: asked
        before the reply it made the first sound 1.5-2 s later), and the conversation is read again behind it (turn:
        prime). hurry: the next line is already here (or the page is gone): the line itself is the wording. Returns the
        thread at it, or None.
        With the back stage (the setting rewrite) that request is the back stage's: it reads the errand from the talk before it
        (what 「それ」 left out, a misheard name), with thinking if so set, and says what it took on in a second bubble (news,
        state "say") or, unsure, asks once (「〇〇のことだよね？」) and waits for the yes. A line that asks for something by its own
        words is taken on even when the reply asked back what (errand_rules.wanted)."""
        e = self.errands
        offer = e.offered(text, self.history.state["messages"], forced=bool(self.s["rewrite"]) and not hurry)
        if not offer:
            return None
        self.logf(f"companion errand: {'asked about' if not offer['go'] else 'taken on' if not offer['maybe'] else 'perhaps taken on'}")
        offer["origin"] = {"character": self.character["id"], "turn": self.history.state["turns"], "voice": bool(voice)}  # the line it was asked in

        def go():
            try:
                if self.s["rewrite"] and (offer["maybe"] or not hurry):
                    self._back_stage(text, offer)
                else:
                    what = None if hurry else errands.read(self._ask_llm(errands.request(text, offer["reply"], offer["before"]), 60), text)
                    if what:
                        offer["text"] = what
                    if offer["go"]:
                        e.put(offer, None if hurry else self._same_errand)
            finally:
                offer["read_at"] = time.time()
                offer["read"].set()
        th = self.errand_thread = threading.Thread(target=go, daemon=True)
        th.start()
        return th

    def _back_stage(self, text, offer):
        """The back stage of an errand just taken on (errand_offered): its wording, then the second bubble or the question."""
        e = self.errands
        r = self._rewrite(text, offer)
        if r is None:  # no answer (an error, too slow): the line itself, as before
            what = errands.read(self._ask_llm(errands.request(text, offer["reply"], offer["before"]), 60), text) if not offer.get("off") else None
            r = {"kind": "頼み", "task": what or "", "sure": True, "say": "", "ask": "", "fallback": True}
        if r.get("fallback"):
            self.last_rewrite = {**(self.last_rewrite or {}), "line": text, "fallback": True}
        if not r["sure"] and r["task"] and errands.WHICH.match(r["ask"] or ""):  # 「どの図書館のことかな？」: which one is the worker's to find
            r = {**r, "sure": True, "ask": ""}
        if offer.get("forced") and (r["kind"] == "なし" or not r["sure"] or not r["task"] or r.get("fallback")):
            return  # the reply asked back what to look up, and the back stage does not know either: the question stands
        if offer["maybe"] and r["kind"] == "なし":  # 「きれいに並べておくね」 in a talk about something else: no errand
            e.drop(offer)
            return
        if offer["go"] and (r["kind"] == "なし" or not r["task"]) and r["ask"]:  # nothing to look up anywhere in the talk: asked what, not taken on
            e.drop(offer)
            e.say(r["ask"])
            return
        if r["task"] and r["kind"] != "なし":
            offer["text"] = r["task"]
        if not offer["go"]:  # 「進めておこうか？」 was asked: it waits for the yes, with the better wording
            return
        if not r["sure"] and r["ask"]:
            talk = " ".join(m["content"] for m in offer.get("talk") or offer["before"])
            if right := errands.heard_right(r["ask"], offer["reply"], talk):  # the reply had it right: that is the one to ask about
                r["ask"] = f"{right}のことだよね？"
            offer["text"] = errands.by_ask(offer["text"], r["ask"])  # the yes is to the name asked about
            e.say(r["ask"], offer, ask=True)
            return
        e.put(offer, self._same_errand)
        if r["say"] and offer.get("id") and not errands.said_already(r["say"], offer["reply"]):  # the reply named it already: said once
            e.say(r["say"], offer)

    def _rewrite(self, text, offer):
        """The back stage's answer ({kind, task, sure, say, ask}) or None. With one slot for both (rewrite_preempt), a turn
        that starts meanwhile stops it, and it starts again once that turn is over (the first words are never kept waiting)."""
        s = self.s
        body = {"model": s["rewrite_model"] or s["model"], "stream": True, "max_tokens": int(s["rewrite_max_tokens"]), "temperature": 0,
                "messages": errands.rewrite_request(self.character["name"], text, offer["reply"], offer.get("talk") or offer["before"]),
                "chat_template_kwargs": {"enable_thinking": bool(s["rewrite_thinking"])}}
        t0, stops = time.time(), 0
        while time.time() - t0 < s["rewrite_timeout_seconds"] and not offer.get("off") and self.state == "ready":
            stop = self.back_stop = threading.Event()
            out, end, t1 = [], {}, time.time()
            try:
                for kind, v in self.back_model.stream(body, lambda: stop.is_set() or offer.get("off") or time.time() - t0 > s["rewrite_timeout_seconds"]):
                    if kind == "delta":
                        out.append(v)
                    else:
                        end = v
            except (OSError, ValueError) as ex:
                self.logf(f"companion back stage: {type(ex).__name__}")
                return None
            finally:
                if self.back_stop is stop:
                    self.back_stop = None
            if stop.is_set() and end.get("finish") == "stopped":  # a turn wanted the slot: again once it is over
                stops += 1
                time.sleep(0.3)
                while (self.turn_lock.locked() or self.writing) and time.time() - t0 < s["rewrite_timeout_seconds"]:
                    time.sleep(0.1)
                continue
            if end.get("finish") == "stopped":
                return None
            tm = end.get("timings") or {}
            r = errands.read_rewrite("".join(out))
            self.last_rewrite = {"line": text, "s": round(time.time() - t1, 2), "wait_s": round(t1 - t0, 2), "stops": stops,
                                 "tokens": tm.get("predicted_n"), "answer": "".join(out)[:400], **(r or {})}
            if r is None:
                self.logf("companion back stage: no answer to read")
            return r
        return None

    def hold_reply(self, text):
        """The fixed reply to 「ちょっと待って」 and the like, or None."""
        kind = hold_of(text)
        if not kind:
            return None
        xs = (self.character.get("holds") or {}).get(kind) or HOLD_TEXT[kind]
        return xs[self.history.state["turns"] % len(xs)]

    def _ask_llm(self, messages, max_tokens, timeout=6):
        body = {"model": self.s["model"], "messages": messages, "max_tokens": max_tokens, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}
        try:
            return self.model.complete(body, timeout)[0]
        except (OSError, ValueError, KeyError, IndexError) as e:
            self.logf(f"companion question to the model: {type(e).__name__}")
            return ""

    def _same_errand(self, old, new):
        """Is the errand `new` the live one `old` said again, when their words alone do not tell? No answer: no."""
        same = errands.read_same(self._ask_llm(errands.same_request(old, new), 6))
        self.logf(f"companion errand: nearly the words of a live one, {'the same one said again' if same else 'another one'}")
        return same

    def tell_news(self, emit, client_gone=lambda: False, private_ok=True):
        """Read the news of an errand (done, failed) nobody has heard yet, between two lines of the conversation."""
        if self.state != "ready":
            raise CompanionError("not_ready", "会話が始まっていません")
        if not self.turn_lock.acquire(timeout=2):
            raise CompanionError("busy", "会話の途中です")
        self.apply_next()
        said = False
        try:
            t = next(iter(self.errands.news()), None)
            if not t:
                emit({"type": "done", "reply": "", "stats": {}})
                return
            wait = self.reading_until - time.time()
            if wait > 0:  # what is being read is read to its end first: the next news comes after it, one at a time, never over it
                emit({"type": "done", "reply": "", "stats": {}, "wait": round(wait + 1, 1)})
                return
            o, me = errands.origin_of(t), self.character["id"]  # asked of another one: this one tells it, saying whose it was
            asked_of = (self.names().get(o) or None) if o and o != me else None
            if t["state"] == "say":  # the back stage's second bubble: what was taken on, said again (or its question)
                self._say_fixed(f"（頼みごとの言い直し: {t['task']}）", t["text"], emit, client_gone, private_ok, False, hidden=True)
            else:
                self._say_fixed(f"（頼みごとの知らせ: {t['text']}）", errands.news_line(t, asked_of=asked_of), emit, client_gone, private_ok, False, hidden=True)
            said = True
            if not client_gone():
                self.errands.told(t["id"], me)
        finally:
            self.turn_lock.release()
        if said and not client_gone():  # the news (or the second bubble) is in the history now: read it ahead for the next line
            threading.Thread(target=self.prime, args=(self.last_voice,), daemon=True).start()

    def _turn(self, user_text, emit, client_gone, private_ok=True, voice=False, note="", take_only=False):
        c, s = self.character, self.s
        if self.history.estimate(c, user_text) + c["max_tokens"] > s["max_context_tokens"]:
            self._summarize(emit, force=True)  # should not happen with summarize_at well below; a hard cap all the same
        n = self.history.state["turns"] + 1
        self._prune_audio(n)
        body = {"model": s["model"], "messages": self.history.messages(c, user_text, voice, self._now(user_text) if s["tell_time"] else None, note), "stream": True, "stream_options": {"include_usage": True},
                "timings_per_token": True, "max_tokens": c["max_tokens"], "chat_template_kwargs": {"enable_thinking": False}, **c["sampling"]}
        t0 = time.time()
        first_token = None
        ref, vname = self.voice_ref(private_ok)
        rd = Reader(self.voice, os.path.join(self.history.dir, "audio"), str(n), int(c["voice_seed"]), self._noting(emit), t0, ref, self.s,
                    stop=client_gone)
        reply, end, rests, first_end = [], {}, 0, None
        held = [k for k, on in (("summary", self.summarizing), ("prime", self.prime_lock.locked()), ("back", self.back_stop is not None)) if on]
        alone = [bool(s["first_alone"])]  # still to stop after the first piece
        paused = [False]
        self.writing = True
        try:
            while True:
                for kind, v in self.model.stream(body, lambda: paused[0] or client_gone()):
                    if kind == "delta":
                        if first_token is None:
                            first_token = time.time() - t0
                        reply.append(v)
                        stuck = unstick("".join(reply))
                        if stuck is not None:
                            reply[:] = [stuck]
                            end = {"finish": "stuck"}
                            break
                        if take_only and (cut := errand_taken.promise_end("".join(reply))):
                            v = v[:len(v) - (len("".join(reply)) - cut)]  # 「…調べてくるね。」 and no more (「何を調べてほしいか教えて？」)
                            reply[-1] = v
                            if v:
                                emit({"type": "delta", "text": v})
                                rd.feed(v)
                            end = {"finish": "taken"}
                            break
                        emit({"type": "delta", "text": v})
                        rd.feed(v)
                        if alone[0] and rd.voiced:
                            alone[0], paused[0] = False, True
                    else:
                        end = v
                if first_end is None:
                    first_end = end  # the first request's (first_alone stops it after the first piece; the rest is a second one)
                if end.get("finish") == "stuck":
                    self.logf("companion reply: stuck on the same words, cut")
                if not paused[0] or end.get("finish") != "stopped" or client_gone():
                    break
                # the first piece is cut: let Irodori have the GPU, then go on from what is written so far
                paused[0] = False
                rests += 1
                rd.first_done.wait(10)
                body = {**body, "messages": body["messages"][:] + [{"role": "assistant", "content": "".join(reply)}]}
        except (urllib.error.URLError, OSError) as e:
            rd.finish()
            raise CompanionError("chat_failed", f"{s['model']}: {e}", 502)
        self.live = [{"role": "user", "content": user_text, **({"voice": True} if voice else {})}, {"role": "assistant", "content": "".join(reply).strip()}]
        self.writing = False
        rs = rd.finish()
        text = "".join(reply).strip()
        tm, us = end.get("timings") or {}, end.get("usage") or {}
        stats = {"first_token_s": round(first_token, 2) if first_token else None, "first_audio_s": rs["first_audio_s"],
                 "total_s": round(time.time() - t0, 2), "prompt_tokens": tm.get("prompt_n") or us.get("prompt_tokens"),
                 "cached_tokens": tm.get("cache_n"), "completion_tokens": tm.get("predicted_n") or us.get("completion_tokens"),
                 "decode_tps": round(tm["predicted_per_second"], 1) if tm.get("predicted_per_second") else None,
                 "sentences": rs["sentences"], "audio_seconds": rs["audio_seconds"], "synth_s": rs["synth_s"], "finish": end.get("finish"),
                 "voice": vname, "rests": rests, "waited_lock_s": round(self.lock_waited, 2)}
        ft = (first_end or {}).get("first") or (first_end or {}).get("timings") or {}
        if ft.get("prompt_ms") is not None:  # what the first words waited for: the prompt read (cache_n of it was kept) and the slot
            stats["first_prompt"] = {"prompt_n": ft.get("prompt_n"), "cache_n": ft.get("cache_n"), "prompt_ms": round(ft["prompt_ms"], 1)}
            if first_token and (first_end or {}).get("first"):
                stats["waited_slot_s"] = round(max(0.0, first_token - (ft["prompt_ms"] + (ft.get("predicted_ms") or 0)) / 1000), 2)
        if held:
            stats["slot_held_by"] = held
        if (tm.get("prompt_n") or us.get("prompt_tokens")) and tm.get("cache_n"):
            stats["prompt_tokens"] = (tm.get("prompt_n") or 0) + tm["cache_n"]  # llama-server counts only the new part in prompt_n
        self._reading(t0, rs)
        if text:
            self.history.add_turn(user_text, text, stats, voice)
        emit({"type": "done", "turn": n, "reply": text, "stats": stats, "context_tokens": self.history.state["context_tokens"]})

    # ----- reading text from outside -----

    def speak(self, text, emit, file_format=None, private_ok=True):
        """Read text that came from outside with the same voice: sentence and audio events, then
        done. Not added to the history (the one who wrote it keeps the conversation). Works in both kinds of session."""
        if self.state != "ready":
            raise CompanionError("not_ready", "音声が未起動です (POST /api/v1/companion/start)")
        if not self.turn_lock.acquire(timeout=90):
            raise CompanionError("busy", "前の読み上げ (または返事) がまだ終わっていません")
        self.apply_next()
        try:
            self.last_used = time.time()
            self.spoken += 1
            n = self.spoken
            self._prune_audio(None, f"x{n}")
            d = os.path.join(self.history.dir, "audio")
            ref, vname = self.voice_ref(private_ok)
            if ref and self._voice_info(vname)["private"]:
                open(os.path.join(d, f"x{n}.private"), "w").close()  # only clients with private_voices may fetch these clips
            rd = Reader(self.voice, d, f"x{n}", int(self.character["voice_seed"]), self._noting(emit), None, ref, self.s)
            rd.feed(text)
            rs = rd.finish()
            rs["voice"] = vname
            if file_format and rd.clips:
                t1 = time.time()
                out = os.path.join(d, f"x{n}.{file_format}")
                one_file([os.path.join(d, f"x{n}-{c['i']}.wav") for c in sorted(rd.clips, key=lambda c: c["i"])], out, file_format, self.house.voices)
                rs["file_s"] = round(time.time() - t1, 2)
                rs["file_bytes"] = os.path.getsize(out)
                emit({"type": "file", "url": f"companion/audio/x{n}.{file_format}?v={int(rd.t0)}", "bytes": rs["file_bytes"],
                      "at_s": round(time.time() - rd.t0, 2)})
            emit({"type": "done", "stats": rs})
            return rs
        finally:
            self.last_used = time.time()
            self.turn_lock.release()

    # ----- summary -----

    def maybe_summarize(self, emit=None):
        """After a turn: fold the older turns into the summary when the conversation has grown past summarize_at_tokens.
        Not when folding cannot bring it back under (the newest keep_recent_turns turns and the summary alone are as long):
        it would run after every turn, for nothing (logged once; the settings are to change)."""
        h, at = self.history.state, self.s["summarize_at_tokens"]
        now = h["context_tokens"] or self.history.estimate(self.character)
        if now < at:
            self.summary_skip = None
            return False
        msgs = self.history.foldable(self.s["keep_recent_turns"])
        if not msgs:
            return False
        after = self.history.after_fold(self.character, len(msgs), self.s["summary_max_chars"], now)
        if after >= at:
            if self.summary_skip is None:
                self.logf(f"companion summary skipped: after folding it would still be about {after} tokens (summarize_at_tokens {at}); "
                          "raise summarize_at_tokens or lower keep_recent_turns")
            self.summary_skip = after
            return False
        self.summary_skip = None
        return self._summarize(emit)

    def _summarize(self, emit=None, force=False):
        """Fold the older turns into the summary. Outside a turn (force False) the turn lock is not held while the model
        writes it: a line that comes meanwhile stops it (turn sets summary_stop) and is answered at once; the summary is tried
        again after that turn. What is written is folded in only if those turns are still the oldest ones (no reset meanwhile).
        force: inside a turn (the context is full), with its lock held, not to be stopped."""
        msgs = self.history.foldable(0 if force else self.s["keep_recent_turns"])
        if not msgs or (not force and (self.state != "ready" or self.turn_lock.locked())):
            return False
        before = self.history.state["summary"]
        stop = None if force else threading.Event()
        self.summary_stop, self.summarizing = stop, True
        emit and emit({"type": "summarizing", "messages": len(msgs)})
        t0 = time.time()
        try:
            body = {"model": self.s["model"], "messages": summary_request(self.character, self.history, msgs, self.s["summary_max_chars"]), "stream": True,
                    "max_tokens": 900, "temperature": 0.3, "top_p": 0.9, "chat_template_kwargs": {"enable_thinking": False}}
            out, end = [], {}
            for kind, v in self.model.stream(body, (lambda: stop.is_set() or self.state != "ready") if stop else None):
                if kind == "delta":
                    out.append(v)
                else:
                    end = v
            if end.get("finish") == "stopped":
                self.summary_stops += 1
                self.logf(f"companion summary: stopped after {time.time() - t0:.1f} s, a line came (again after it)")
                emit and emit({"type": "summary_stopped", "seconds": round(time.time() - t0, 1)})
                return False
            summary = clean_summary("".join(out), self.s["summary_max_chars"])
            if not summary:
                raise CompanionError("summary_failed", "the summary was empty", 500)
            if not force:
                if not self.turn_lock.acquire(timeout=90):
                    raise CompanionError("summary_failed", "a turn did not end", 500)
            try:
                ms = self.history.state["messages"]
                if not force and (self.history.state["summary"] != before or len(ms) < len(msgs) or any(a is not b for a, b in zip(ms, msgs))):
                    self.logf("companion summary: the conversation changed meanwhile (reset, taken back): not folded")
                    return False
                self.history.fold(len(msgs), summary)
                self.history.state["context_tokens"] = self.history.estimate(self.character)
                self.history.save()
            finally:
                if not force:
                    self.turn_lock.release()
            self.logf(f"companion summary: {len(msgs)} messages folded in {time.time() - t0:.1f} s")
            emit and emit({"type": "summary", "summary": summary, "folded": len(msgs), "seconds": round(time.time() - t0, 1),
                           "context_tokens": self.history.state["context_tokens"]})
            return True
        except Exception as e:  # noqa: BLE001 - the conversation goes on; the next turn tries again
            self.logf(f"companion summary failed: {e}")
            emit and emit({"type": "summary_error", "message": str(e)})
            return False
        finally:
            if self.summary_stop is stop:
                self.summary_stop = None
            self.summarizing = False

    def _prune_audio(self, turn, prefix=None):
        """Keep the clips of the last keep_audio_turns turns (and as many speak / relay requests); remove clips that a
        reset or a restart left with the numbers about to be used again."""
        d = os.path.join(self.history.dir, "audio")
        keep = self.s["keep_audio_turns"]
        letter, sn = (prefix[0], int(prefix[1:])) if prefix else ("", turn)
        for f in os.listdir(d):
            m = re.match(r"^([xr]?)(\d+)[-.]", f)
            if not m or m.group(1) != letter or sn is None:
                continue
            k = int(m.group(2))
            if k <= sn - keep or k >= sn:
                try:
                    os.unlink(os.path.join(d, f))
                except OSError:
                    pass
