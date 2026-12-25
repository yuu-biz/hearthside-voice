"""The voice and the ears on a machine of their own (engine "http" in [parts], docs/house-config.md): the companion calls a
hearthside-part (hearthside/part_server.py) as it would talk to its own worker. HttpVoice is what the session uses of Voice,
HttpStt what it uses of Stt. Nothing of the server's GPU is taken for them. The token is read from the part's token_file
(600) on the server; it is never logged."""
import base64
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from .config import CompanionError
from .ears import tidy_heard


class Part:
    def __init__(self, part, kind):
        self.url, self.kind, self.timeout = part.url.rstrip("/"), kind, float(part.timeout or 120)
        self.token_file, self.name = part.token_file, part.name

    def token(self):
        if not self.token_file:
            return ""
        with open(os.path.expanduser(self.token_file), encoding="utf-8") as f:
            return f.read().strip()

    def call(self, path, body=None, timeout=None, raw=False):
        """POST (GET when body is None) to the part; its JSON, or (bytes, X-Part) when raw. CompanionError <kind>_failed when
        it cannot be reached or refuses (the message is the part's, never the token)."""
        h = {"Authorization": "Bearer " + self.token()} if self.token_file else {}
        data = None
        if body is not None:
            h["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode()
        req = urllib.request.Request(self.url + path, data=data, method="GET" if body is None else "POST", headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                got = r.read()
                if raw:
                    return got, json.loads(r.headers.get("X-Part") or "{}")
                return json.loads(got or b"{}")
        except urllib.error.HTTPError as e:
            with e:
                try:
                    msg = json.loads(e.read())["error"]["message"]
                except (ValueError, KeyError, TypeError):
                    msg = f"HTTP {e.code}"
            raise CompanionError(f"{self.kind}_failed", f"the {self.kind} part {self.name} refused: {msg}", 409 if e.code == 409 else 500,
                                 down=e.code >= 500) from None
        except (OSError, ValueError) as e:
            raise CompanionError(f"{self.kind}_failed", f"the {self.kind} part {self.name} cannot be reached: {type(e).__name__}", 500, down=True) from None


def downed(f):
    """A call of a part that tells its owner (on_down) when the part cannot be reached or fails on its side."""
    def run(self, *a, **k):
        try:
            return f(self, *a, **k)
        except CompanionError as e:
            if e.extra.get("down") and self.on_down:
                self.on_down()
            raise
    return run


class HttpVoice:
    """The voice of a hearthside-part tts: started, loaded and asked as the worker is; each clip comes back as WAV bytes
    and is written where the server would have had its worker write it. gpu: the roles that still take the server's GPU
    (the house's head): a small holder (hold.py) stands in the gate's line for them, as the voice worker would have."""

    def __init__(self, part, s, character, workdir, house, gpu=()):
        self.part, self.s, self.c, self.workdir, self.house = Part(part, "tts"), s, character, workdir, house
        self.places, self.gpu = house.places, tuple(gpu)
        self.lock = threading.Lock()
        self.started, self.holder, self.on_down = False, None, None

    def _hold(self, wait_for_gpu, check):
        from .voice import GPU_WAIT_SECONDS
        h, wait = self.house, GPU_WAIT_SECONDS if wait_for_gpu else 0
        cmd = h.launcher.command("voice", h.gate.wrap([sys.executable, "-m", "hearthside.companion.hold"], self.c["id"], wait, self.gpu),
                                 label=f"gpu hold, {self.c['id']}")
        self.log = open(os.path.join(self.workdir, "tts.log"), "w")
        self.holder = p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True,
                                           start_new_session=True, bufsize=1)
        out = queue.Queue()
        threading.Thread(target=lambda: out.put(p.stdout.readline()), daemon=True).start()
        deadline = time.monotonic() + wait + 30
        while True:
            if check:
                check()
            try:
                line = out.get(timeout=0.25)
                break
            except queue.Empty:
                if time.monotonic() > deadline:
                    line = ""
                    break
        if not line:
            rc = p.wait(timeout=10)
            self.holder = None
            if rc == 75:  # the gate's word for "taken"
                raise h.gate.Busy(h.gate.holder())
            raise CompanionError("tts_failed", f"the GPU could not be held for the head (exit {rc}); see {self.log.name}", 500)

    def voice_file(self):
        """The name Voice gives the character's own voice; the part keeps the file under it."""
        from .voice import Voice
        return Voice.voice_file(self)

    def take(self, wait_for_gpu=False, check=None):
        t = self.places.voice()
        st = {"repo": t.get("irodori_repo", ""), "checkpoint": t.get("irodori_checkpoint", ""), "precision": self.s["tts_precision"],
              "num_steps": self.s["tts_num_steps"], "codec_device": self.s["tts_codec_device"], "voice_caption": self.c["voice_caption"],
              "style_caption": self.c["style_caption"], "lock_text": self.c["lock_text"], "lock_file": os.path.basename(self.voice_file()),
              "seed": int(self.c["voice_seed"]), "ref_seconds": float(self.s.get("voice_ref_seconds") or 0)}
        if self.gpu:
            self._hold(wait_for_gpu, check)
        try:
            self.part.call("/v1/tts/start", {"settings": st}, timeout=180)
        except CompanionError:
            self._let_go()
            raise
        self.started = True

    def _let_go(self, immediate=False):
        p, self.holder = self.holder, None
        if not p:
            return
        try:
            if immediate:
                self.house.launcher.stop("voice", p)
            p.stdin.close()
            p.wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            self.house.launcher.stop("voice", p)
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass

    def load(self):
        r = self.part.call("/v1/tts/load", {}, timeout=330)
        if not r.get("ready"):
            raise CompanionError("tts_failed", f"the voice part {self.part.name} did not load", 500)
        return r

    @downed
    def speak(self, text, out, seed, ref=None, steps=None):
        with self.lock:
            m = {"text": text, "seed": seed}
            if self.c.get("speed", 1.0) != 1.0:
                m["duration_scale"] = round(1.0 / self.c["speed"], 4)
            if self.c.get("eq"):
                m["eq"] = self.c["eq"]
            if ref:
                with open(str(ref), "rb") as f:
                    m["ref"] = {"name": os.path.basename(str(ref)), "data": base64.b64encode(f.read()).decode()}
                if getattr(ref, "reading", None):
                    m["reading"] = ref.reading
            if steps:
                m["num_steps"] = int(steps)
            wav, info = self.part.call("/v1/tts/speak", m, raw=True)
        with open(out, "wb") as f:
            f.write(wav)
        return {"ok": True, "out": out, **{k: v for k, v in info.items() if k not in ("ok", "out")}}

    def alive(self):
        return self.started

    def use(self, character, workdir):
        with self.lock:
            self.c, self.workdir = character, workdir
            if not self.started or self.s["tts_worker"]:
                return
            r = self.part.call("/v1/tts/character", {"voice_caption": character["voice_caption"], "style_caption": character["style_caption"],
                                                     "lock_text": character["lock_text"], "lock_file": os.path.basename(self.voice_file()),
                                                     "seed": int(character["voice_seed"])}, timeout=330)
        if not r.get("ok"):
            raise CompanionError("tts_failed", f"the voice of {character['name']} could not be made: {r.get('error', 'no answer')}", 500)

    def stop(self, immediate=False):
        was, self.started = self.started, False
        if was:
            try:
                self.part.call("/v1/tts/stop", {}, timeout=30)
            except CompanionError:
                pass
        self._let_go(immediate)


class HttpStt:
    """The ears of a hearthside-part stt: what the session uses of Stt (lock, last_used, load_s, alive, start, stop,
    transcribe, drop_early). The part keeps its recognizer loaded; `alive` is that it was reached."""

    def __init__(self, part, s, workdir):
        self.part, self.s, self.workdir = Part(part, "stt"), s, workdir
        self.lock, self.last_used, self.load_s, self.reached, self.on_down = threading.Lock(), 0.0, None, False, None

    def alive(self):
        return self.reached

    def start(self):
        if not self.reached:
            self.part.call("/v1/health", timeout=10)
            self.reached = True

    def stop(self):
        if self.reached:
            self.reached = False
            try:
                self.part.call("/v1/stt/stop", {}, timeout=30)
            except CompanionError:
                pass

    def drop_early(self):
        try:
            self.part.call("/v1/stt/cancel", {}, timeout=5)
        except CompanionError:
            pass

    @downed
    def transcribe(self, pcm, rate=16000, prompt="", early=False, keywords="", pad_s=None):
        s = self.s
        body = {"pcm": base64.b64encode(pcm).decode(), "rate": rate, "language": s["stt_language"], "options": s["stt_options"],
                "hint_as": s["stt_hint_as"], "pad_s": s["stt_pad_s"] if pad_s is None else pad_s, "early": bool(early),
                **({"prompt": prompt} if prompt else {}), **({"keywords": keywords} if keywords else {})}
        with self.lock:
            t0 = time.time()
            try:
                r = self.part.call("/v1/stt/transcribe", body)
            except CompanionError as e:
                if e.status == 409 and "stt_replaced" in str(e):
                    raise CompanionError("stt_replaced", "新しい入力があったため中断しました", 409) from None
                raise
            self.reached, self.last_used = True, time.time()
            return {"text": tidy_heard(r.get("text") or ""), "stt_s": round(time.time() - t0, 2), "load_s": r.get("load_s")}
