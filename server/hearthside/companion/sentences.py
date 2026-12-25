"""Sentences as they are written, what is read aloud, and turning text into sentence clips."""
import os
import queue
import re
import subprocess
import threading
import time

from .config import CompanionError, DEFAULTS, FILE_FORMATS
from .voice import SpeechSynthesis

END = "。！？!?…\n"
CLOSERS = "」』）)】〉》\"'”’"
SPEAKABLE = re.compile(r"[ぁ-んァ-ヶ一-龠々ーA-Za-z0-9０-９]")
PARTICLES = "はがをにでともへて"
KANJI_KANA = re.compile(r"[ァ-ヶ一-龠々]")
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⏩-⏺️‍]")


class Sentences:
    """Feed the reply as it streams; get whole sentences back as soon as they end. A sentence shorter than min_chars
    waits for the next one ("うん。" alone sounds clipped), except at the very end."""

    def __init__(self, min_chars=4, first_comma_chars=12, first_phrase_chars=0):
        self.buf = ""
        self.min = min_chars
        self.first_comma = first_comma_chars  # the first piece may end at 、 once this long: the first sound comes sooner
        self.first_phrase = first_phrase_chars  # ... or after a particle (文節) once this long, when no 、 comes (0: off)
        self.n = 0

    def feed(self, text):
        self.buf += text
        out = []
        while True:
            cut = self._cut()
            if cut is None:
                break
            s, self.buf = self.buf[:cut], self.buf[cut:]
            out.append(s)
        return self._merge(out)

    def _cut(self):
        cut = self._cut_sentence()
        if cut is None and self.n == 0 and self.first_comma:
            k = self.buf.find("、")
            while k >= 0:
                if k + 1 < len(self.buf) and len(speakable(self.buf[:k + 1])) >= self.first_comma:
                    if self.buf.find("。", 0, k) < 0:
                        cut = k + 1
                    break
                k = self.buf.find("、", k + 1)
        if cut is None and self.n == 0 and self.first_phrase:
            cut = self._cut_phrase()
        if cut is not None:
            self.n += 1
        return cut

    def _cut_phrase(self):
        """The end of the first 文節 at or past first_phrase speakable characters: a particle (は が を に で と も へ て)
        followed by a kanji or katakana (a new word). Not when a 、 or a sentence end is close behind (they cut better)."""
        for k in range(len(self.buf) - 1):
            if self.buf[k] in END or self.buf[k] == "、":
                return None
            if self.buf[k] in PARTICLES and KANJI_KANA.match(self.buf[k + 1]) and len(speakable(self.buf[:k + 1])) >= self.first_phrase:
                rest = self.buf[k + 1:]
                if len(rest) < 3:  # wait: a 、 or 。 may follow at once
                    return None
                return k + 1
        return None

    def _cut_sentence(self):
        i = 0
        while i < len(self.buf):
            if self.buf[i] in END:
                j = i + 1
                while j < len(self.buf) and (self.buf[j] in END or self.buf[j] in CLOSERS or EMOJI.match(self.buf[j])):
                    j += 1
                if j == len(self.buf):  # more 。！ or a 」 may still come
                    return None
                if len(speakable(self.buf[:j])) >= self.min:
                    return j
            i += 1
        return None

    @staticmethod
    def _merge(parts):
        return [p for p in parts if p.strip()]

    def flush(self):
        s, self.buf = self.buf, ""
        return [s] if s.strip() else []


def speakable(text):
    """What Irodori reads: no *actions*, （stage directions）, emoji, markdown marks; '' when nothing is left to say."""
    x = EMOJI.sub("", text)
    x = re.sub(r"[*＊][^*＊\n]{0,60}[*＊]", "", x)
    x = re.sub(r"[（(][^）)\n]{0,40}[）)]", "", x)
    x = re.sub(r"^[\s\-・●#>]+", "", x, flags=re.M)
    x = re.sub(r"[*_`#~]", "", x)
    x = re.sub(r"\s+", " ", x).strip()
    return x if SPEAKABLE.search(x) else ""


def first_phrase(s):
    """Where the first piece of a reply may end after a particle: first_phrase_chars, or with the sound of listening off
    (reactions false) quiet_first_phrase_chars."""
    return int(s.get("first_phrase_chars") or 0) or (0 if s["reactions"] else int(s.get("quiet_first_phrase_chars") or 0))


class Reader:
    """Text in, sentences and their speech out: feed() takes text as it arrives (an LLM's stream, or text sent from
    outside), cuts whole sentences (Sentences), drops what is not spoken (speakable) and has the
    Irodori worker speak them one after another in a thread of its own. emit() gets {"type": "sentence"} at once and
    {"type": "audio", "url"} as each clip is ready (or "tts_error"). finish() waits for the last clip; returns timings.
    voice: anything with speak(text, out, seed, ref) -> {seconds, synth_s}. Clips are <audio_dir>/<prefix>-<i>.wav.
    ref: the reference (WAV or latent) of the chosen voice (None: the character's own)."""

    def __init__(self, voice: SpeechSynthesis, audio_dir, prefix, seed, emit, t0=None, ref=None, s=None, stop=lambda: False):
        self.voice, self.dir, self.prefix, self.seed, self.emit, self.ref = voice, audio_dir, prefix, seed, emit, ref
        self.stop = stop  # -> True: nobody listens any more (the client went away): the sentences left get no voice
        s = s or DEFAULTS
        self.t0 = t0 or time.time()
        self.split = Sentences(first_comma_chars=int(s["first_comma_chars"]), first_phrase_chars=first_phrase(s))
        self.first_steps = int(s.get("first_steps") or 0)
        self.q = queue.Queue()
        self.k = 0
        self.clips = []
        self.first_audio = None
        self.first_done = threading.Event()  # the first piece is speech (or failed): the GPU is free again
        self.voiced = 0  # pieces given to the voice
        self.th = threading.Thread(target=self._speak_all, daemon=True)
        self.th.start()

    def feed(self, text):
        self._say(self.split.feed(text))

    def _say(self, parts):
        for p in parts:
            sp = speakable(p)
            self.emit({"type": "sentence", "i": self.k, "text": p.strip(), "spoken": bool(sp)})
            if sp:
                self.voiced += 1
                self.q.put((self.k, sp))
            self.k += 1

    def _speak_all(self):
        while True:
            item = self.q.get()
            if item is None:
                return
            i, text = item
            if self.stop():
                self.first_done.set()
                continue
            out = os.path.join(self.dir, f"{self.prefix}-{i}.wav")
            try:
                r = self.voice.speak(text, out, self.seed + i, self.ref, self.first_steps if i == 0 and self.first_steps else None)
            except Exception as e:  # noqa: BLE001 - one sentence without a voice; the text is still there
                self.emit({"type": "tts_error", "i": i, "message": str(e)})
                self.first_done.set()
                continue
            if self.first_audio is None:
                self.first_audio = time.time() - self.t0
            self.clips.append({"i": i, "seconds": r["seconds"], "synth_s": r["synth_s"]})
            self.emit({"type": "audio", "i": i, "url": f"companion/audio/{self.prefix}-{i}.wav?v={int(self.t0)}", "seconds": r["seconds"],
                       "synth_s": r["synth_s"], "at_s": round(time.time() - self.t0, 2)})
            self.first_done.set()

    def finish(self):
        self._say(self.split.flush())
        self.q.put(None)
        self.th.join()
        return {"first_audio_s": round(self.first_audio, 2) if self.first_audio is not None else None, "sentences": self.k,
                "audio_seconds": round(sum(x["seconds"] for x in self.clips), 2), "synth_s": [x["synth_s"] for x in self.clips]}


def one_file(wavs, out, fmt, voices):
    """The clips of one reply as one file (250 ms between sentences), for a player that takes one file. voices: the
    house's, which join its clips."""
    tmp = out + ".join.wav"
    voices.join(wavs, tmp, 250)
    if fmt == "wav":
        os.replace(tmp, out)
        return
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-ac", "1", *FILE_FORMATS[fmt], out], capture_output=True, text=True, timeout=120)
    os.unlink(tmp)
    if r.returncode:
        raise CompanionError("encode_failed", r.stderr.strip()[-200:], 500)
