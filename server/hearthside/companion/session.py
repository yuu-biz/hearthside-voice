"""The companion session: lifecycle, GPU start/stop, priming, idle checks, and status view."""
import hashlib
import os
import re
import threading
import time
from .. import companion_shared, errands, quick
from ..call import Call
from .characters import (
    CharacterMixin,
    active_profile,
    load_character,
    move_former,
    origin_guess,
    profile_path,
    profile_ref,
)
from .config import FACTOR_EVERY, WAITER_IDLE_MIN, CompanionError, Stopped, settings
from .ears import EarsMixin, SpeechRecognition
from .flow import FlowMixin
from .history import History, now_text
from .light import NOTE, read_lights
from .parts import Table
from .switch import PartsMixin
from .reactions import ReactionsMixin
from .voice import VoiceChoiceMixin


class Companion(CharacterMixin, VoiceChoiceMixin, EarsMixin, ReactionsMixin, FlowMixin, PartsMixin):
    """One companion for the whole house (one character, one conversation, one GPU session). house: its ports
    (companion_ports.House): the places, the gate, the voices, the launcher, the machine's status."""

    def __init__(self, house, log, voice_cmd=None, stt_cmd=None):
        self.house, self.logf = house, log
        self.gate = house.gate
        self.guard = house.gate.guard  # who holds the GPU and whether a job waits (the gate's line); None: the fixed idle time
        # the parts table (P3, parts.py): [parts]/[use], or what the settings mean; what the parts say is laid over the settings
        self.base_settings = settings(house)
        self.parts = Table(self.base_settings, house.places.settings("parts"), house.places.settings("use"))
        self.s = self.parts.overlay(self.base_settings)
        self.lights = read_lights(self.base_settings, house.places.root)  # {} in a house without light voices
        for x in self.lights.values():
            if not x.there():
                log(f"companion light voice {x.name}: its files are not there; it is not in the list")
        self.switch_lock, self.parts_note, self.stt_cmd = threading.Lock(), "", stt_cmd
        self.declared = {}  # client name -> the names of the parts at the client it runs (declare_parts)
        self.voice_cmd = voice_cmd
        # who it is: the profile chosen last (active.json), else [companion] profile. The conversation (summary, turns, clips, the
        # voice chosen) is the character's own folder; what is the owner's, not the character's, is in <data>/companion/shared/:
        # the errands, the timers, the weather's place. Until 0.3.9 that was the folder
        # of the profile in the settings: moved from there once (companion_shared.move)
        places, data = house.places, house.places.data()
        chosen = active_profile(data, places)
        path = profile_ref(places, chosen) if chosen else profile_path(self.s, places)
        self.profile = chosen or os.path.splitext(os.path.basename(path))[0]  # the profile file's name
        self.character = load_character(path, places.root, house.voices)
        self.call = Call.of(self.character)  # its name at the beginning of a line
        move_former(data, self.character, log)
        self.history = History(data, self.character["id"])
        home = load_character(profile_path(self.s, places), places.root, house.voices)["id"]
        companion_shared.move(data, home, log)
        self.shared_dir = companion_shared.where(data)
        os.makedirs(self.shared_dir, mode=0o700, exist_ok=True)
        self.next_profile = None  # chosen in the middle of a turn: the next one is with this character
        self.host_status = house.status  # () -> the machine's state, or None: the house has none to tell
        self.state, self.error, self.detail = "stopped", None, ""
        self.voice = None
        self.last_used = 0.0
        self.started_at = None
        self.ready_info = {}
        self.turn_lock = threading.Lock()
        self.session_lock = threading.Lock()
        self.start_thread = None
        self.waiting_for_gpu = False
        self.prime_lock = threading.Lock()
        self.primed_now = None
        self.primed_wait = None  # how the errands under way stood when the conversation was read ahead (None: not read, or being read)
        self.turn_id = self.unwanted = None  # the turn at work; the turn to give up
        self.live = None  # the exchange written but still being made into speech (not in the history yet): its two messages
        self.writing = False  # the LLM is writing a reply
        self.reading_until = 0.0  # when what was last made into speech is read to its end (a client plays it as it comes): news waits for that
        self.over = 0.0  # when someone was last heard speaking over the reading (ahead)
        self.summarizing = False
        self.summary_stop = None  # set: the summary at work gives the slot to a turn (it is not in the turn lock)
        self.summary_stops = 0  # summaries stopped so since the server started
        self.summary_skip = None  # the tokens a summary would leave, when that is still over summarize_at_tokens (maybe_summarize)
        self.lock_waited = 0.0  # the seconds the last turn waited for the one before it
        self.last_voice = False  # the last line came from the microphone (what prime reads ahead for, after news)
        self.with_llm = True  # False: a voice-only session (the text comes from outside, POST /api/v1/companion/speak)
        self.spoken = 0
        self.said = []  # (time, sentence) read aloud lately: what the mic may hear back (echo)
        self.asked = 0
        self.reacts = ("", {})  # (the voice's name, {kind: [{"text", "url"}]})
        self.reacted = (None, "")  # (turns then, text) of the last one played
        self.react_run = 0  # lines in a row that got one
        self.react_why = None  # for the line heard last: "hear"/"think" (offered) or the rule that said no
        self.react_counts = {}  # {reason: lines} since the server started (GET /companion "reactions"): names and numbers only
        self.errands = errands.Errands(self.shared_dir, words=self.s["errand_words"])
        self.errands.me, self.errands.names = self.character["id"], self.names()
        self.errands.moved = self.errands_moved
        self.errands.short = bool(self.s["rewrite"])
        self.errands.can = tuple(k for k in self.s["worker_can"] if k in errands.KINDS) if self.s["worker"] else ()
        self.errands.results = self.s["worker_results"] or errands.RESULTS
        self.history.slots = self.house_slots()
        if any("origin" not in t for t in self.errands.items):
            guess = origin_guess(data, home)
            if n := self.errands.backfill(guess, guess):
                log(f"companion: {n} errands given the character they were asked of (guessed from their times)")
        self.quick = quick.Quick(self.shared_dir, status=house.status)
        self.voices = house.voices
        self.voice_name = self._load_voice_choice()
        # the head and the back stage of an errand (rewrite): the conversation's model, or another at a place of its own
        self.model, self.back_model = self._new_models(self.parts)
        self.back_stop = None  # set: the back stage at work gives the slot to a turn (rewrite_preempt)
        self.errand_thread = None  # the last errand's wording at work (errand_offered)
        self.last_rewrite = None  # what the back stage said last, for a look (talk-eval): {line, s, tokens, kind, task, sure, say, ask}
        self.stt: SpeechRecognition = self._new_stt(self.parts)
        self.vad_cmd = [self.s["vad_exe"]] if self.s["vad_exe"] and os.path.exists(self.s["vad_exe"]) else None  # `speech vad` (Silero VAD)
        # recordings wait here while they are turned into text: in memory (the user's tmpfs, /run/user/<uid>, 700) so
        # nothing of the audio reaches the disk; the data directory only when there is no such place
        run = os.environ.get("XDG_RUNTIME_DIR", "")
        self.listen_dir = (os.path.join(run, "hearthside-listen-" + hashlib.sha1(self.history.dir.encode()).hexdigest()[:10])
                           if run and os.path.isdir(run) else os.path.join(self.history.dir, "listen"))
        for d in {self.listen_dir, os.path.join(self.history.dir, "listen")}:  # recordings a crash left behind: never kept
            self._clear_dir(d)

    @staticmethod
    def _clear_dir(d):
        for f in os.listdir(d) if os.path.isdir(d) else []:
            try:
                os.unlink(os.path.join(d, f))
            except OSError:
                pass

    # ----- view -----

    def view(self):
        h = self.history.state
        return {"state": self.state, "detail": self.detail, "error": self.error, "model": self.s["model"], "with_llm": self.with_llm,
                "waiting_for_gpu": self.state == "starting" and self.waiting_for_gpu,
                "character": {**{k: self.character.get(k) for k in ("id", "name", "greeting", "voice_caption")},
                              **({"voice_caption": f"{x.label}。{NOTE}"} if (x := self._chosen_light()) else {})},
                "profile": self.profile, "characters": self.characters(),
                "character_file": os.path.relpath(self.character["file"], self.house.places.root),
                "holder": self.gate.holder(), "ready_info": self.ready_info,
                "idle_stop_at": (self.last_used + self.idle_limit() * 60) if self.state == "ready" else None,
                "someone_waits": bool(self.guard and self.state == "ready" and self.guard.someone_waits()),
                "gpu_guard": self.guard.view() if self.guard else None,
                "can_preempt": self.can_preempt(),
                "summarizing": self.summarizing, "stt": {"loaded": self.stt.alive(), "model": re.sub(r"\.gguf$", "", os.path.basename(self.s["stt_model"])), "device": self.s["stt_device"]},
                "mic_url": self.s.get("mic_url") or "",
                "reactions": dict(self.react_counts),
                "vad": {**self.s["vad_client"], "wasm": bool(self.vad_wasm_files())},
                "gaps_ms": self.s["gaps_ms"],
                "memory": {"summary": h["summary"], "turns": h["turns"], "in_context_messages": len(h["messages"]), "folded_messages": h["folded"],
                           "context_tokens": h["context_tokens"] or self.history.estimate(self.character),
                           "summarize_at_tokens": self.s["summarize_at_tokens"], "max_context_tokens": self.s["max_context_tokens"],
                           "summary_stops": self.summary_stops, "summary_skipped_at": self.summary_skip},
                "log": [{k: r.get(k) for k in ("turn", "role", "content", "t")} for r in self.history.tail(80)]}

    # ----- start / stop -----

    def can_preempt(self):
        """[止めてもらって始める]: the holder declared it stops at once (stop now) or within a minute (checkpoint): {seconds} or None."""
        if not self.guard or self.state not in ("stopped", "error"):
            return None
        yes, sec = self.guard.can_preempt()
        return {"seconds": sec} if yes else None

    def start(self, with_llm=True, wait_for_gpu=False, preempt=False):
        """Take gpu0, load the LLM (unless with_llm is False: voice only), then Irodori (in a thread; the page polls the view).
        preempt: first ask a holder that can stop at once to yield (the gate's preempt), then wait for gpu0 as the owner."""
        if preempt:
            if not self.can_preempt():
                raise CompanionError("not_preemptable", "GPU を使用中のプログラムは、途中で止めることに対応していません。「空いたら始める」を使ってください")
            wait_for_gpu = True
        with self.session_lock:
            if self.state in ("starting", "ready"):
                if self.state == "ready" and with_llm and not self.with_llm:
                    raise CompanionError("voice_only", "音声のみで起動中です。会話を使うには一度終了して再起動してください")
                return
            if self.start_thread and self.start_thread.is_alive():
                raise CompanionError("stopping", "前の起動をキャンセル中です。完了後にやり直してください")
            with self.gate.before_start():
                h = self.gate.holder()
                busy = self.portal_busy()
                if busy and not (wait_for_gpu and h):
                    raise CompanionError("portal_busy", busy)
                if h and not wait_for_gpu:
                    raise self.gate.Busy(h)
                self.state, self.error, self.detail = "starting", None, "GPU を確保しています" if self.parts.gpu_parts(with_llm) else "部品を用意しています"
                self.waiting_for_gpu = wait_for_gpu
                self.with_llm = with_llm
                self.started_at = time.time()
                self.start_thread = threading.Thread(target=self._start, args=(wait_for_gpu, preempt), daemon=True)
                self.start_thread.start()

    def _start(self, wait_for_gpu, preempt=False):
        t0 = time.time()
        loading_llm = False
        try:
            self._still_starting()
            if preempt and not self.guard.preempt():
                raise CompanionError("preempt_failed", "GPU を使用中のプログラムに、停止の合図を送れませんでした")
            if preempt:
                self.logf("companion: asked the holder to yield (the gate's preempt)")
            self.voice = self._new_voice(self.parts)  # a worker here, or a hearthside-part elsewhere (switch.py)
            self.voice.take(wait_for_gpu, check=self._still_starting if wait_for_gpu else None)
            with self.session_lock:
                self._still_starting()
                self.waiting_for_gpu = False
            if wait_for_gpu and (busy := self.portal_busy()):
                raise CompanionError("portal_busy", busy)
            llm_s = None
            if self.with_llm and self.parts.head_loads():  # the house's head loads it; a head at a place of its own has it
                self.detail = "会話のモデルを載せています"
                t1 = time.time()
                loading_llm = True
                self.gate.load(self.s["model"])
                llm_s = round(time.time() - t1, 1)
                self._still_starting()
            self.detail = "声の部品を載せています"
            r = self.voice.load()
            with self.session_lock:
                self._still_starting()
                self.ready_info = {"llm_load_s": llm_s, "tts_load_s": r.get("load_s"), "voice_made_s": r.get("voice_s"),
                                   "total_s": round(time.time() - t0, 1)}
                self.state, self.detail = "ready", ""
                self.last_used = time.time()
            self.logf(f"companion ready ({self.ready_info})")
            threading.Thread(target=self._factor_loop, daemon=True).start()
            threading.Thread(target=self._warm, daemon=True).start()
            if self.s["quick"]:
                threading.Thread(target=self.quick.warm, daemon=True).start()
        except Stopped:
            if self.voice:
                self.voice.stop(immediate=self.waiting_for_gpu)
            self.voice = None
            try:
                if loading_llm and self.s["model"] in (self.gate.running() or []):
                    self.gate.unload(self.s["model"])
            except Exception:  # noqa: BLE001
                pass
        except self.gate.Busy as e:
            self._fail("gpu_busy", str(e))
        except Exception as e:  # noqa: BLE001 - shown on the page
            self._fail(getattr(e, "code", "start_failed"), str(e))
        finally:
            self.waiting_for_gpu = False

    def _warm(self):
        """What makes the first lines quick: the recognizer loaded, the conversation read, the reactions made."""
        self.warm_stt()
        if self.with_llm:
            self.prime(True)
        self.make_reactions()

    def prime(self, voice):
        """Let the LLM read the conversation up to where the next line's words will stand: the first token then comes in
        0.4-0.5 s instead of 0.7-1.3 s. A turn that starts meanwhile waits for what it would have to read anyway.
        The prompt stops inside the next user message, without its closing marks: llama-server can go on only from
        exactly where it stopped (Gemma's sliding window: else it goes back to its last checkpoint, the start of that
        message), and past about 32 new tokens a batch costs 0.6 s more (the weights kept on the CPU are copied to the
        GPU). So the time (NOW_MARK) is read here too."""
        if not (self.s["prime"] and self.with_llm and self.parts.head_loads() and self.state == "ready") or self.turn_lock.locked() or self.summarizing or time.time() - self.over < 10:
            return
        self._read_ahead(voice)

    def errands_moved(self):
        """An errand was written, taken, handed on or ended: what was read ahead says how they stood before. Read again, unless a turn or
        the back stage is at work (it is read after them)."""
        if self.state == "ready" and self.primed_wait is not None and self.back_stop is None and not self.turn_lock.locked() and self.errands.waiting() != self.primed_wait:
            self.primed_wait = None  # until it is read: the next move does not start another
            threading.Thread(target=self.prime, args=(self.last_voice,), daemon=True).start()

    def ahead(self, spoken):
        """Someone is speaking over the reading, which stopped after these sentences: read the conversation as it will be
        then (the reply cut there, History.cut_last), while they still speak; without it the first token took 2-3 s.
        None: it was nothing, the reading goes on; the conversation as it is again."""
        if spoken is not None:
            self.reading_until = 0.0  # the reading was stopped: nothing is being read any more
            if self.summary_stop is not None:  # a line is coming: the summary gives it the slot now (turn would, a moment later)
                self.summary_stop.set()
        if not (self.s["prime"] and self.with_llm and self.parts.head_loads() and self.state == "ready"):  # reading ahead is the house's head's
            return
        self.over = time.time() if spoken is not None else 0.0
        if spoken is None:
            threading.Thread(target=self.prime, args=(True,), daemon=True).start()
            return
        at, turn = self.over, self.turn_id

        def go():
            while (self.writing or self.summarizing) and time.time() - at < 5:  # the one slot is taken; the reply is not cut short for a guess
                time.sleep(0.05)
            live = self.live
            if self.writing or self.over != at or self.turn_id is not turn:
                return
            ms = [dict(x) for x in self.history.state["messages"] + (live or [])]
            History.cut(ms, spoken)
            self._read_ahead(True, ms)
        threading.Thread(target=go, daemon=True).start()

    def _read_ahead(self, voice, ms=None):
        self.primed_now = (now_text(), time.time()) if self.s["tell_time"] else None
        mark = self.primed_now[0] if self.primed_now else None
        self.primed_wait = self.errands.waiting() if self.s["tasks"] else ""  # and how the errands under way stand: the same for whatever is said next
        msgs = self.history.messages(self.character, "", voice, mark, self.primed_wait, ms=ms)
        tail = msgs[-1]["content"]
        with self.prime_lock:  # stop() waits for it: a request after the unload would load the model again
            if self.state != "ready":
                return
            try:
                text = self.model.upstream(self.s["model"], "/apply-template", {"messages": msgs, "chat_template_kwargs": {"enable_thinking": False}})["prompt"]
                k = text.rindex(tail) + len(tail) if tail else 0
                if k:
                    self.model.upstream(self.s["model"], "/completion", {"prompt": text[:k], "n_predict": 0, "cache_prompt": True})
            except (OSError, ValueError, KeyError) as e:
                self.logf(f"companion prime: {type(e).__name__}")

    def _now(self, line):
        """The time to tell the model: the one it has read already (prime) while that is less than 3 minutes old, the
        exact one when the line is about the time."""
        p = self.primed_now
        if p and 0 <= time.time() - p[1] < 180 and not re.search(r"何時|時間|時刻|何分|なんじ", line):
            return p[0]
        return now_text()

    def _still_starting(self):
        if self.state != "starting":  # stopped meanwhile
            raise Stopped()

    def _fail(self, code, msg):
        if self.voice:
            self.voice.stop(immediate=self.waiting_for_gpu)
        self.voice = None
        with self.session_lock:
            if self.state != "stopped":
                self.state, self.error, self.detail = "error", {"code": code, "message": msg}, ""
                self.logf(f"companion did not start: {code} {msg}")

    def stop(self, why="stopped"):
        pending = None
        with self.session_lock:
            if self.state == "stopped":
                return
            if self.state == "starting":  # _start sees it at its next step and lets gpu0 go
                self.state, self.detail = "stopped", ""
                self.logf(f"companion start cancelled ({why})")
                if not self.waiting_for_gpu:
                    return
                pending = self.start_thread
            else:
                with self.turn_lock, self.prime_lock:
                    self.state = "stopped"
                    if self.voice:
                        self.voice.stop()
                    self.voice = None
                    try:
                        if self.s["model"] in (self.gate.running() or []):
                            self.gate.unload(self.s["model"])
                    except Exception:  # noqa: BLE001
                        pass
                self.detail = ""
                self.logf(f"companion stopped ({why})")
                self.write_factor(False)
        if pending:
            pending.join()
        self.stt.stop()

    idle_by = staticmethod(lambda: None)  # desk.py: the minutes for a conversation its client started, else None

    def idle_minutes(self):
        return self.idle_by() or self.s["idle_stop_minutes"]

    def factor_busy(self, now=None):
        """Is the owner being talked with? (a turn at work, or a word within a minute) -> the CPU factor says busy."""
        now = now or time.time()
        return self.state == "ready" and (self.turn_lock.locked() or now < self.last_used + 60)

    def portal_busy(self):
        """A text when the house's own jobs use the GPU, else None (the gate's word)."""
        return self.gate.busy()

    def write_factor(self, busy, now=None):
        self.gate.factor(busy, now)

    def _factor_loop(self):
        """Every FACTOR_EVERY seconds while the companion is up; removes the file when it goes down."""
        while self.state in ("ready", "starting"):
            self.write_factor(self.factor_busy())
            time.sleep(FACTOR_EVERY)
        self.write_factor(False)

    def idle_limit(self, now=None):
        """Minutes without a word before the companion lets gpu0 go: WAITER_IDLE_MIN while a GPU job stands in line (so it
        frees gpu0 for them early, measured from the last word), else idle_minutes() (15)."""
        m = self.idle_minutes()
        if m > WAITER_IDLE_MIN and self.guard and self.guard.someone_waits():
            return WAITER_IDLE_MIN
        return m

    def idle_check(self, now=None):
        now = now or time.time()
        if self.stt.alive() and not self.stt.lock.locked() and now > self.stt.last_used + self.s["stt_idle_minutes"] * 60:
            self.stt.stop()
            self.logf(f"companion speech to text stopped (idle for {self.s['stt_idle_minutes']} min)")
        if self.state == "ready" and not self.turn_lock.locked() and now > self.last_used + self.idle_limit(now) * 60:
            self.stop(f"idle for {self.idle_limit(now)} min" + (" (a GPU job waits)" if self.idle_limit(now) < self.idle_minutes() else ""))
            return True
        if self.state == "ready" and self.voice and not self.voice.alive():
            self._fail("tts_failed", "the voice worker stopped")
        return False

    def house_slots(self, c=None):
        """The house's slots of the system text: {{errands}}, from what the worker does (errand_rules.house_errands); {{others}},
        the other characters of the house (errand_rules.house_others); and the character's own 「# 頼みごとの例」, only when there
        is a worker. c: the character it is for (default: the one talked with). Both errand parts are said in the house's words."""
        c = c or self.character
        worker = bool(self.s["tasks"] and self.errands.can)
        text = errands.house_errands(self.errands.can, self.errands.results) if self.s["tasks"] else ""
        examples = c.get("errand_examples", "") if worker else ""
        for a, b in self.errands.words:
            text, examples = text.replace(a, b), examples.replace(a, b)
        return {"errands": text, "others": errands.house_others(self.others(c["id"])), "errand_examples": examples}

    def reset(self):
        with self.turn_lock:
            self.history.reset()
        if self.state == "ready":
            threading.Thread(target=self.prime, args=(True,), daemon=True).start()

    # ----- the record of the conversation, put aside and brought back (a client's 「会話の記録をリセット」) -----

    def _between_turns(self):
        """The turn lock, taken for a moment between two turns (a reply being made goes on to its end first)."""
        if not self.turn_lock.acquire(timeout=30):
            raise CompanionError("busy", "いま返事を作っています。少し待ってから、もう一度", 409)

    def _talked_with(self, profile):
        """The one the client means is the one talked with now (a screen left open while another was chosen must not clear hers)."""
        if profile and (profile != self.profile or self.next_profile not in (None, self.profile)):
            raise CompanionError("other_character", "キャラクターが切り替わっています。画面を開き直してから、もう一度実行してください", 409)

    def clear_record(self, profile=None):
        """The conversation with the one talked with now starts empty, on the screen and for the model; what was said is put
        aside (History.clear), not deleted, and can be brought back (restore_record). The other characters' conversations, the
        character's own files (SOUL.md, MEMORY.md) and the errands are not touched. -> {character, profile, kept}"""
        self._between_turns()
        try:
            self._talked_with(profile)
            kid = self.history.clear()
            self.errands.forget_talk()  # a 「進めておこうか？」 of the talk put aside waits for no yes now (written errands stay)
        finally:
            self.turn_lock.release()
        self.logf(f"companion record of {self.character['id']} put aside" + (f" ({kid})" if kid else " (it was empty)"))
        if self.state == "ready":
            threading.Thread(target=self.prime, args=(True,), daemon=True).start()
        return {"character": self.character["id"], "profile": self.profile, "kept": kid}

    def kept_records(self):
        """The records of the one talked with now that were put aside, newest first."""
        return {"character": self.character["id"], "profile": self.profile, "name": self.character["name"], "kept": self.history.kept()}

    def restore_record(self, kid, profile=None):
        """A record put aside comes back; the one of now is put aside in its place. -> {character, profile, restored, kept}"""
        self._between_turns()
        try:
            self._talked_with(profile)
            try:
                r = self.history.restore(kid)
            except KeyError:
                raise CompanionError("not_found", "その控えはありません", 404) from None
            self.errands.forget_talk()
        finally:
            self.turn_lock.release()
        self.logf(f"companion record of {self.character['id']} brought back ({kid})")
        if self.state == "ready":
            threading.Thread(target=self.prime, args=(True,), daemon=True).start()
        return {"character": self.character["id"], "profile": self.profile, **r}
