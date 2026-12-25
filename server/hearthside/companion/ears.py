"""Speech to text (the microphone): speech.cpp worker, audio decoding, VAD, and listen/peek pipeline."""
import array
import base64
import json
import math
import os
import queue
import random
import re
import signal
import subprocess
import tempfile
import threading
import time
import wave
from typing import Protocol

from ..companion_ports import Children
from ..voiced import voiced_ms
from .config import CompanionError
from .judge import (
    ASK_AGAIN,
    FILLERS,
    INTENT_SYSTEM,
    UNHEARD,
    ending_of,
    intent_of,
    judge_heard,
    kana_core,
    not_to_me,
    strip_echo,
    tidy_heard,
)

VAD_FILES = {"speech.mjs": "text/javascript", "libspeech.js": "text/javascript", "libspeech.wasm": "application/wasm"}


class SpeechRecognition(Protocol):
    lock: threading.Lock
    last_used: float
    load_s: float | None

    def alive(self) -> bool: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def transcribe(self, pcm, rate=16000, prompt="", early=False, keywords="", pad_s=None) -> dict: ...
    def drop_early(self) -> None: ...


class Stt:
    """speech.cpp's `speech worker <stt_model>` (worker protocol 4: JSON lines), started by the house's launcher (e.g. a
    transient user unit of its own, as the model takes ~2.5 GB of RAM). Started at the first transcription (or with the
    companion), stopped after stt_idle_minutes. transcribe() takes 16 kHz mono 16-bit PCM and returns the text."""

    def __init__(self, s, workdir, cmd=None, launcher=None):
        self.s, self.workdir, self.cmd = s, workdir, cmd
        self.launcher = launcher or Children()
        self.proc = None
        self.lock = threading.Lock()
        self.last_used = 0.0
        self.load_s = None
        self.n = 0
        self.early = None  # the id of a request a newer one may replace (the beginning of something still being said)
        self.write_lock = threading.Lock()

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def _read(self, timeout):
        out = queue.Queue()
        threading.Thread(target=lambda: out.put(self.proc.stdout.readline()), daemon=True).start()
        try:
            line = out.get(timeout=timeout)
        except queue.Empty:
            return None
        try:
            return json.loads(line) if line else None
        except ValueError:
            return None

    def start(self):
        """Load the model (about 2 s). Caller holds self.lock."""
        if self.alive():
            return
        s = self.s
        cmd = list(self.cmd) if self.cmd else [s["stt_exe"], "worker", s["stt_model"], "--device", s["stt_device"], "--threads", str(s["stt_threads"])]
        env = dict(os.environ, SPEECH_MODEL_DIR=s["stt_model_dir"], SPEECH_NO_UPDATE_CHECK="1")
        if not self.cmd:
            cmd = self.unit_cmd(cmd)
        t0 = time.time()
        self.log = open(os.path.join(self.workdir, "stt.log"), "w")
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, env=env,
                                     start_new_session=True, bufsize=1)
        m = self._read(120)
        if not m or m.get("type") != "ready":
            self.stop()
            raise CompanionError("stt_failed", f"音声認識 ({s['stt_model']}) の起動に失敗しました: {(m or {}).get('error')}", 500)
        self.load_s = round(time.time() - t0, 2)

    def unit_cmd(self, cmd):
        """`cmd` as the launcher starts it: its own memory limit and, with stt_cpu_weight, a bigger share of a full CPU."""
        s = self.s
        return self.launcher.command("ears", cmd, label=f"{os.path.basename(s['stt_model'])}, {s['stt_device']}", memory="6G",
                                     cpu_weight=int(s["stt_cpu_weight"]) if s.get("stt_cpu_weight") else None,
                                     env={"SPEECH_MODEL_DIR": s["stt_model_dir"], "SPEECH_NO_UPDATE_CHECK": "1"})

    def _write(self, lines):
        with self.write_lock:
            self.proc.stdin.write("".join(json.dumps(x) + "\n" for x in lines))
            self.proc.stdin.flush()

    def drop_early(self):
        """Stop an early request still at work: a newer one is here (the worker takes one at a time)."""
        rid, p = self.early, self.proc
        if rid and p:
            try:
                self._write([{"type": "cancel", "id": rid}])
            except (OSError, ValueError, AttributeError):
                pass

    def transcribe(self, pcm, rate=16000, prompt="", early=False, keywords="", pad_s=None):
        """pcm: 16-bit little-endian mono. Returns {"text", "stt_s", "load_s"} (load_s when the model was loaded now).
        early: a newer request may stop this one (CompanionError stt_replaced)."""
        self.drop_early()
        with self.lock:
            load_s = None
            if not self.alive():
                self.start()
                load_s = self.load_s
            pad_s = self.s["stt_pad_s"] if pad_s is None else pad_s
            if pad_s:  # a faint noise, not digital silence
                quiet = array.array("h", [random.randint(-20, 20) for _ in range(int(rate * pad_s))]).tobytes()
                pcm = quiet + pcm + quiet
            self.n += 1
            rid = f"l{self.n}"
            step = rate * 2 * 2  # 2-second chunks
            self._write([{"type": "chunk", "id": rid, "seq": k // step, "pcm": base64.b64encode(pcm[k:k + step]).decode()}
                         for k in range(0, max(len(pcm), 1), step)])
            t0 = time.time()
            req = {"type": "transcribe", "id": rid, "sample_rate": rate, "language": self.s["stt_language"]}
            req.update(self.s["stt_options"])
            if keywords and self.s["stt_hint_as"] == "keywords":
                req["keywords"] = keywords
            if prompt and self.s["stt_hint_as"] == "prompt":
                req["prompt"] = prompt  # Qwen3-ASR's context: words to expect (the character's name, ...)
            self.early = rid if early else None
            self._write([req])
            while True:
                m = self._read(120)
                if m is None:
                    self.stop()
                    raise CompanionError("stt_failed", "音声認識から応答がありませんでした", 500)
                if m.get("id") == rid and m.get("type") in ("end", "error", "cancelled"):
                    break
            self.early = None
            self.last_used = time.time()
            if m["type"] == "cancelled":
                raise CompanionError("stt_replaced", "新しい入力があったため中断しました", 409)
            if m["type"] != "end":
                raise CompanionError("stt_failed", f"文字起こしに失敗しました: {(m.get('error') or {}).get('message', m['type'])}", 500)
            return {"text": tidy_heard(m.get("text") or ""), "stt_s": round(time.time() - t0, 2), "load_s": load_s}

    def stop(self):
        p, self.proc = self.proc, None
        if not p:
            return
        try:
            p.stdin.close()
            p.wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            if not self.cmd:
                self.launcher.stop("ears", p)
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass


def decode_audio(src, max_seconds):
    """Any audio ffmpeg reads (the browser's webm/opus or mp4/aac) -> (16 kHz mono 16-bit PCM, seconds)."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", src, "-t", str(max_seconds), "-ar", "16000", "-ac", "1", "-f", "s16le", "-"],
                       capture_output=True, timeout=60)
    if r.returncode or not r.stdout:
        raise CompanionError("bad_audio", "録音データを読み込めませんでした", 400)
    return r.stdout, len(r.stdout) / 32000


def loudest_db(pcm, frame=800):
    """The loudest 50 ms (at 16 kHz) of 16-bit PCM, as RMS in dBFS (-120 for digital silence)."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    best = 0.0
    for i in range(0, len(a), frame):
        f = a[i:i + frame]
        if f:
            best = max(best, sum(x * x for x in f) / len(f))
    return round(20 * math.log10(math.sqrt(best) / 32768), 1) if best else -120.0


class EarsMixin:
    """The microphone: audio in, text and listening action out."""

    VAD_FILES = VAD_FILES

    def warm_stt(self):
        if not self.stt.lock.acquire(timeout=1):
            return
        try:
            self.stt.start()
            self.stt.last_used = time.time()
            self.logf(f"companion speech to text loaded ({self.stt.load_s} s)")
        except CompanionError as e:
            self.logf(f"companion speech to text did not load: {e}")
        finally:
            self.stt.lock.release()

    def vad_wasm_files(self):
        """name -> path of what the page needs to run Silero VAD itself (speech.cpp's WebAssembly build and the model),
        or {} when they are not on the server (the page then finds speech by the input level alone)."""
        d = self.s["vad_wasm_dir"]
        out = {n: os.path.join(d, n) for n in self.VAD_FILES if os.path.isfile(os.path.join(d, n))}
        model = os.path.join(self.s["stt_model_dir"], "sakasegawa--silero-vad-GGUF")
        for root, _dirs, files in os.walk(model) if os.path.isdir(model) else []:
            for f in files:
                if f.endswith(".gguf"):
                    out["silero-vad.gguf"] = os.path.join(root, f)
        return out if len(out) == len(self.VAD_FILES) + 1 else {}

    def stt_prompt(self):
        """Qwen3-ASR's context. A sentence, not a bare word: the bare name made it hear 「ただいま」 as 「ソラ」
        (2 of 24 lines); this sentence put the name right in 6 of 6 and changed nothing else but notation
        (measured by hand on a few dozen lines)."""
        c = self.character
        p = f"ユーザーが話しかけている相手は「{c['name']}」という名前のAI。"
        hints = [*(c.get("stt_hints") or []), *self.places_said()]
        if hints:
            p += "よく出る言葉: " + "、".join(hints) + "。"
        return p + self.s["stt_prompt"]

    def places_said(self):
        """The usual place of the weather (quick.json), for the recognizer: a station's name such as 大阪梅田 was written
        as 大阪梅波. Only a name of 3 letters or more: a short one would be written over other words."""
        place = getattr(getattr(self, "quick", None), "place", "") or ""
        return [place] if len(place) >= 3 else []

    def stt_keywords(self):
        """Haas's vocabulary: one a line, written form = readings (or how it was misheard). The character file's
        `stt_keywords` (an empty list: none), else the name and stt_hints as they are."""
        c = self.character
        return "\n".join([*(c["stt_keywords"] if c.get("stt_keywords") is not None else [c["name"], *(c.get("stt_hints") or [])]), *self.places_said()])

    def ears_body(self):
        """What a recognizer at the client is to be given with each utterance (all of POST /v1/stt/transcribe of hearthside-part
        but the pcm and early): the character's context and words, as the server's own ears are given them."""
        s, k = self.s, self.stt_keywords()
        return {"rate": 16000, "language": s["stt_language"], "options": s["stt_options"], "hint_as": s["stt_hint_as"], "pad_s": s["stt_pad_s"],
                "prompt": self.stt_prompt(), **({"keywords": k} if k else {})}

    def speech_seconds(self, pcm):
        """The seconds of speech in 16 kHz PCM by Silero VAD (speech.cpp's `speech vad`, CPU, one thread), or None
        when that cannot run. The audio goes to a 600 WAVE file in listen_dir (memory) for the moment it takes."""
        os.makedirs(self.listen_dir, mode=0o700, exist_ok=True)
        fd, path = tempfile.mkstemp(dir=self.listen_dir, suffix=".wav")
        try:
            with os.fdopen(fd, "wb") as f, wave.open(f, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(16000)
                w.writeframes(pcm)
            r = subprocess.run(self.vad_cmd + ["vad", self.s["vad_model"], "--format", "json", "--threads", "1", path],
                               capture_output=True, text=True, timeout=30,
                               env={**os.environ, "SPEECH_MODEL_DIR": self.s["stt_model_dir"], "SPEECH_NO_UPDATE_CHECK": "1"})
            if r.returncode:
                self.logf(f"companion vad failed: {r.stderr.strip()[-300:]}")
                return None
            regions = []
            for line in r.stdout.splitlines():
                if line.strip():
                    regions += json.loads(line).get("regions", [])
            return round(sum(x["end"] - x["start"] for x in regions), 2)
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            self.logf(f"companion vad failed: {e}")
            return None
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def has_voice(self, pcm):
        """Not key strokes, clicks or knocks, which the VAD and the recognizer take for a short word now and then."""
        least = self.s["voiced_min_ms"]
        return not least or voiced_ms(pcm) >= least

    def _hear_again(self, pcm, ok=lambda text: intent_of(text) == "aizuchi"):
        """A short answer (or what ok() takes) the recognizer wrote nothing for: {"text", ...} or {} (nothing, or something
        else: words made of a noise are not let in)."""
        a = array.array("h")
        a.frombytes(pcm[: len(pcm) // 2 * 2])
        g = min(20000 / max(1, max(map(abs, a), default=1)), 8)
        loud = array.array("h", [int(x * g) for x in a]).tobytes()
        for x, pad in ((loud, 0.6), (pcm, 1.0)):
            r = self.stt.transcribe(x, pad_s=pad)
            if kana_core(r["text"]) and ok(r["text"]):
                return {"text": r["text"], "again": True}
        return {}

    def peek(self, src):
        """What is being said over the reading, so far: {"intent", "chars"} by the word lists alone (no model, nothing
        decided): for stopping at 「いや」「待って」 before the line is over."""
        pcm, secs = decode_audio(src, 5)
        text = self.stt.transcribe(pcm, early=True, keywords=self.stt_keywords())["text"]
        now = time.time()
        said = [t for at, t in self.said if now - at < self.s["echo_window_seconds"]]
        left = strip_echo(text, said, self.s["echo_similarity"] - 0.15)[0] if said and text else text
        return {"intent": intent_of(left) if kana_core(left) else None, "chars": len(kana_core(left)), "audio_s": round(secs, 2)}

    def listen(self, src, playing=False, early=False, other_sound=False, alike=None):
        """src: a file of an utterance (removed by the caller). Returns {"text", "action", "ok", "reason", "message",
        "ask", "speech_s", "echo", "intent", "level_db", "audio_s", "decode_s", "stt_s", "vad_s", "load_s", "total_s", "busy", "load"}.
        action: "send" (ok: pass the text on, as voice), "ask" (garbled: say `ask` in the character's voice, do not
        pass it on), "drop" (silent, noise, echo, empty, short, filler: nothing to do, say nothing; while reading
        aloud, garbled too: read the sentence again) or "continue" (only while reading aloud: an aizuchi such as
        「うん」「へえ」 or a filler: go on reading from where it stopped).
        playing: the client was reading aloud while it recorded: the echo check is stricter and `intent` tells what
        was said over the voice: aizuchi (-> continue), stop (no, wait, not that) or talk (a question, something new);
        stop and talk are sent: stop reading and answer (with the sentences read so far, see turn's spoken).
        When part of the text was the voice read back, `text` is the rest and `heard` the whole.
        Also "ending" (done, open, unsure: how the text ends, ending_of) and "react" (a sound of listening to play while
        the reply is being made, {"text", "url"}, or None).
        early: perhaps not the whole yet (a newer request replaces it).
        other_sound: the client hears other sound playing (a video, music): a long line that is not said to her is dropped
        (reason not_to_me, judge.not_to_me). alike (0..1): how alike this utterance and what the client's PC was playing move, if the
        client can tell: at other_same or more it is that sound (not_to_me too, unless it calls her by name).
        Nothing of the audio is kept or logged; the text is not added to the conversation here."""
        self.stt.drop_early()
        t0 = time.time()
        pcm, secs = decode_audio(src, self.s["stt_max_seconds"])
        level = loudest_db(pcm)
        dec = round(time.time() - t0, 2)
        if secs < 0.2:
            raise CompanionError("too_short", "音声が短すぎます (長押しで話すか、押して話した後にもう一度押してください)", 400)
        r = {"text": "", "stt_s": 0, "load_s": None, "speech_s": None, "vad_s": None, "echo": None, "intent": None}
        reason = None
        if level < self.s["stt_silence_db"]:
            reason = "silent"
        elif self.s["stt_vad"] and self.vad_cmd:
            t1 = time.time()
            r["speech_s"] = self.speech_seconds(pcm)
            r["vad_s"] = round(time.time() - t1, 2)
            if r["speech_s"] is not None and r["speech_s"] < self.s["vad_min_speech_s"]:
                reason = "noise"
        if not reason and not self.has_voice(pcm):
            reason = "noise"
        if not reason:
            r.update(self.stt.transcribe(pcm, prompt=self.stt_prompt(), early=early, keywords=self.stt_keywords()))
            if not kana_core(r["text"]) and self.s["stt_retry_empty"] and 0.2 <= (r["speech_s"] or 0) <= 1.0:
                r.update(self._hear_again(pcm))
        return self._from_words(r, reason, secs, playing, other_sound, t0, level, dec, alike)

    def heard_text(self, text, seconds, playing=False, other_sound=False, level_db=None, speech_s=None, alike=None):
        """What the client's own ears made of an utterance (P5: the ears at the client): the same as listen from the words on
        (the name written again, misheard, filler, echo, said over the voice, the reply to ask again). seconds: how long it was."""
        if seconds < 0.2:
            raise CompanionError("too_short", "音声が短すぎます", 400)
        r = {"text": str(text or "")[:2000], "stt_s": 0, "load_s": None, "speech_s": speech_s, "vad_s": None, "echo": None, "intent": None}
        reason = "silent" if level_db is not None and level_db < self.s["stt_silence_db"] else None if r["text"].strip() else "empty"
        return self._from_words(r, reason, seconds, playing, other_sound, time.time(), level_db, 0, alike)

    def _from_words(self, r, reason, secs, playing, other_sound, t0, level, dec, alike=None):
        """listen and heard_text from the words on: r holds them (r["text"]); reason: why there are none to judge (silent, noise)."""
        if not reason:
            r["text"] = self.call.fix(r["text"])  # 「ソーラちゃん」 -> 「ソラちゃん」 (heard_fix)
            reason = judge_heard(r["text"], secs)
            core = re.sub(r"[\s、。，．,.!?！？…〜~]", "", r["text"])
            if not reason and FILLERS.match(core):
                reason = "filler"
            now = time.time()
            said = [t for at, t in self.said if now - at < self.s["echo_window_seconds"]]
            if said and r["text"] and reason in (None, "filler"):
                left, r["echo"] = strip_echo(r["text"], said, self.s["echo_similarity"] - (0.15 if playing else 0))
                if not left:
                    reason = "echo"
                elif left != r["text"]:
                    r["heard"], r["text"] = r["text"], left  # what was left once the voice read back is taken out
                    reason = judge_heard(left, secs) or ("filler" if FILLERS.match(re.sub(r"[\s、。，．,.!?！？…〜~]", "", left)) else None)
        if reason is None and (other_sound or alike is not None):
            ms = self.history.state["messages"]
            last = ms[-1]["content"] if ms and ms[-1]["role"] == "assistant" else ""
            called = self.call.called(r["text"]) is not None
            if (alike is not None and 0 < self.s["other_same"] <= alike and not called) or (other_sound and not_to_me(r["text"], last, called)):
                reason = "not_to_me"
        if playing and reason in (None, "filler"):
            r["intent"], r["intent_by"] = ("aizuchi" if reason == "filler" else intent_of(r["text"])), "words"
            if r["intent"] == "talk" and len(kana_core(r["text"])) <= self.s["intent_llm_max_chars"]:
                r.update(self.intent_by_llm(r["text"]))
        if playing and r["intent"] == "aizuchi":
            action = "continue"  # a sound of listening: go on reading, nothing to answer
        elif reason == "garbled" and not playing and (r["speech_s"] if r["speech_s"] is not None else secs) >= self.s["ask_min_speech_s"]:
            action = "ask"
        else:
            action = "send" if reason is None else "drop"
        ask = None
        if action == "ask":
            phrases = self.character.get("ask_again") or ASK_AGAIN
            ask = phrases[self.asked % len(phrases)]
            self.asked += 1
        r["ending"] = "done" if r["intent"] in ("stop", "aizuchi") else ending_of(r["text"])
        r["react"] = self.reaction_for(r["text"], playing) if action == "send" else None
        r.update(ok=reason is None, action=action, reason=reason, message=UNHEARD.get(reason), ask=ask, level_db=level,
                 audio_s=round(secs, 2), decode_s=dec, total_s=round(time.time() - t0, 2))
        r["busy"], r["load"] = self.crowded(r)
        return r

    def crowded(self, r):
        """(busy, load): busy when this recognition was slow (stt_s >= stt_slow_s); load = the 1-minute load average per
        core (None where unknown). The screen says 「混んでいる」 then; nothing is decided from it."""
        try:
            load = round(os.getloadavg()[0] / (os.cpu_count() or 1), 2)
        except (OSError, AttributeError):
            load = None
        return bool((r.get("stt_s") or 0) >= self.s["stt_slow_s"]), load

    def intent_by_llm(self, text):
        """{"intent", "intent_by": "llm", "intent_s"} by the conversation's model (INTENT_SYSTEM), or {} (not running,
        too slow, an odd answer: the word lists' answer stands)."""
        if not (self.s["intent_llm"] and self.with_llm and self.state == "ready"):
            return {}
        body = {"model": self.s["model"], "messages": [{"role": "system", "content": INTENT_SYSTEM}, {"role": "user", "content": text}],
                "stream": False, "max_tokens": 4, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}
        t0 = time.time()
        try:
            out = self.model.classify(body, self.s["intent_llm_timeout_s"]).strip().lower()
        except (OSError, ValueError, KeyError, IndexError) as e:
            return {"intent_by": f"words (llm: {type(e).__name__})", "intent_s": round(time.time() - t0, 2)}
        lab = next((x for x in ("aizuchi", "stop", "talk") if x in out), None)
        return {"intent": lab, "intent_by": "llm", "intent_s": round(time.time() - t0, 2)} if lab else {}
