"""The voice (TTS): the voice worker (under the house's gate when it takes the GPU), plus voice choice and reference trimming."""
import hashlib
import json
import os
import queue
import signal
import subprocess
import threading
import time
from typing import Protocol

from .config import CompanionError

OWN = "@character"  # the voice name of the character's own latent (voice_file): not one of the house's voices
GPU_WAIT_SECONDS = 3600  # how long a start that waits for the GPU stands in line


def gpu_parts(*, tts_server, llm_server):
    """The parts on the server that use its GPU (the ears run on the CPU): the voice and the head share one hold of it."""
    return tuple(name for name, local in (("tts", tts_server), ("llm", llm_server)) if local)


class SpeechSynthesis(Protocol):
    def speak(self, text, out, seed, ref=None, steps=None) -> dict: ...


class Voice:
    """The house's voice worker (places.voice_worker: hearthside/voice_worker/companion_tts.py) inside its gate, started by its launcher.
    Taking it holds the GPU for the parts that take it (gpu: parts.Table.gpu_parts; none: it runs without the gate); stop() releases it."""

    def __init__(self, house, s, character, workdir, cmd=None, *, with_llm=True, gpu=None):
        self.house, self.s, self.c, self.workdir = house, s, character, workdir
        self.proc = None
        self.lock = threading.Lock()
        self.with_llm = with_llm
        self.cmd = cmd  # tests: a fake worker command instead of the gate + Irodori
        self.gpu = None if gpu is None else tuple(r for r in gpu if r != "llm" or with_llm)  # None: the voice and the head on the server

    def voice_file(self):
        key = json.dumps([self.c["voice_caption"], self.c["style_caption"], self.c["lock_text"], self.c["voice_seed"],
                          self.s["tts_precision"], self.s["tts_num_steps"]], ensure_ascii=False)
        return os.path.join(self.workdir, f"voice-{hashlib.sha256(key.encode()).hexdigest()[:12]}.wav")

    def take(self, wait_for_gpu=False, check=None):
        """Start the guarded worker: returns when the GPU is held. The gate's Busy when someone else holds it."""
        h = self.house
        t = h.places.voice()
        st = {"repo": t["irodori_repo"], "checkpoint": t["irodori_checkpoint"], "precision": self.s["tts_precision"],
              "num_steps": self.s["tts_num_steps"], "codec_device": self.s["tts_codec_device"], "voice_caption": self.c["voice_caption"], "style_caption": self.c["style_caption"],
              "lock_text": self.c["lock_text"], "lock_file": self.voice_file(), "seed": int(self.c["voice_seed"]),
              "ref_seconds": float(self.s.get("voice_ref_seconds") or 0)}
        if self.s["tts_worker"] and self.s["tts_needs_ref"] and not os.path.exists(self.voice_file()):
            raise CompanionError("tts_failed", "この音声エンジンは説明文からの声作成に非対応です。tts_worker を空にして既定エンジンで作成してください", 500)
        sf = os.path.join(self.workdir, "tts-settings.json")
        fd = os.open(sf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False)
        wait = GPU_WAIT_SECONDS if wait_for_gpu else 0
        if self.cmd:
            cmd = self.cmd + [sf]
        else:
            worker = self.s["tts_worker"] or h.places.voice_worker()
            gpu = gpu_parts(tts_server=True, llm_server=self.with_llm) if self.gpu is None else self.gpu
            guarded = h.gate.wrap([*worker, sf], self.c["id"], wait, gpu) if gpu else [*worker, sf]  # nothing on the GPU: not in its line
            cmd = h.launcher.command("voice", guarded, label=self.c['id'], env=t.get("irodori_env", {}))
        env = dict(os.environ, **t.get("irodori_env", {}))
        self.log = open(os.path.join(self.workdir, "tts.log"), "w")
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, env=env,
                                     start_new_session=True, bufsize=1)
        first = self._read(wait + 30, check=check)
        if first is None:
            rc = self.proc.wait(timeout=10)
            if rc == 75:  # the gate's word for "taken" (EX_TEMPFAIL)
                raise h.gate.Busy(h.gate.holder())
            raise CompanionError("tts_failed", f"the voice worker did not start (exit {rc}); see {self.log.name}", 500)

    def _read(self, timeout, check=None):
        out, proc = queue.Queue(), self.proc  # stopped meanwhile: self.proc is gone, the pipe just ends

        def rd():
            out.put(proc.stdout.readline())
        threading.Thread(target=rd, daemon=True).start()
        deadline = time.monotonic() + timeout
        while True:
            if check:
                check()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            try:
                line = out.get(timeout=min(remaining, 0.25) if check else remaining)
                break
            except queue.Empty:
                continue
        if not line:
            return None
        try:
            return json.loads(line)
        except ValueError:
            return None

    def load(self):
        """Load Irodori (and make the voice once). Returns the worker's ready line."""
        self.proc.stdin.write('{"cmd": "load"}\n')
        self.proc.stdin.flush()
        r = self._read(300)
        if not r or not r.get("ready"):
            self.stop()
            raise CompanionError("tts_failed", f"the voice part did not load; see {self.log.name}", 500)
        return r

    def speak(self, text, out, seed, ref=None, steps=None):
        """ref: a reference WAV, or a latent voice of the house's voices (voices.latent), which brings how it is read (a chosen voice); None: the character's voice made from its caption. steps: this clip only."""
        with self.lock:
            if not self.alive():
                raise CompanionError("tts_failed", "the voice worker is not running", 500)
            m = {"cmd": "speak", "text": text, "out": out, "seed": seed}
            if self.c.get("speed", 1.0) != 1.0:
                m["duration_scale"] = round(1.0 / self.c["speed"], 4)  # the speed of the character: >1 faster
            if self.c.get("eq"):
                m["eq"] = self.c["eq"]
            if ref:
                m["ref"] = ref
                if getattr(ref, "reading", None):
                    m["reading"] = ref.reading
            if steps:
                m["num_steps"] = int(steps)
            self.proc.stdin.write(json.dumps(m, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            r = self._read(120)
        if not r:
            raise CompanionError("tts_failed", "the voice part did not answer", 500)
        if not r.get("ok"):
            raise CompanionError("tts_failed", r.get("error", "the voice part failed"), 500)
        return r

    def alive(self):
        proc = self.proc
        return proc is not None and proc.poll() is None

    def use(self, character, workdir):
        """Another character from the next clip on (the session goes on: gpu0 stays held, the model stays loaded). Its own
        voice from the caption is made once in the worker when it is not there yet; a chosen voice needs nothing."""
        with self.lock:
            self.c, self.workdir = character, workdir
            if not self.alive() or self.cmd or self.s["tts_worker"]:  # a stand-in or another engine: it takes the voice by reference
                return
            m = {"cmd": "character", "voice_caption": character["voice_caption"], "style_caption": character["style_caption"],
                 "lock_text": character["lock_text"], "lock_file": self.voice_file(), "seed": int(character["voice_seed"])}
            self.proc.stdin.write(json.dumps(m, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            r = self._read(300)
        if not r or not r.get("ok"):
            raise CompanionError("tts_failed", f"the voice of {character['name']} could not be made: {(r or {}).get('error', 'no answer')}", 500)

    def stop(self, immediate=False):
        p, self.proc = self.proc, None
        if not p:
            return
        try:
            if immediate and p.poll() is None:
                if not self.cmd:
                    self.house.launcher.stop("voice", p)
                else:
                    os.killpg(p.pid, signal.SIGTERM)
            p.stdin.close()
            p.wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            if not self.cmd:
                self.house.launcher.stop("voice", p)
            try:
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass


class VoiceChoiceMixin:
    """The voice chosen for the active character: its own caption/latent or a reference voice."""

    OWN = OWN
    _ref_lock = threading.Lock()

    def _voice_file(self):
        return os.path.join(self.history.dir, "voice.json")

    def own_voice(self):
        """The character's own voice file (voice_file) as a voice of the house's voices' shape, or None: not set, not there, or the
        voice worker is one that takes a WAV only."""
        c = self.character
        if not c.get("voice_file") or not os.path.isfile(c["voice_file"]) or not self._latents():
            return None
        try:
            reading = self.house.voices.check_reading(c.get("voice_reading"))
        except ValueError:
            reading = {}
        return {"name": self.OWN, "path": self.house.voices.latent(c["voice_file"], reading), "source": "character", "private": False, "latent": True,
                "label": f"{c['name']}の声（{os.path.basename(os.path.dirname(c['voice_file'])) or 'キャラの声'}）", "seconds": None}

    def _light(self, name):
        """The light voice of this name (light.py), when it is this character's and its files are there."""
        x = self.lights.get(name)
        return x if x and x.character == self.character["id"] and x.there() else None

    def _voice_info(self, name):
        if x := self._light(name):
            return {**x.view(), "path": x.ref(), "latent": True}  # latent: not a recording to be cut
        return self.own_voice() if name == self.OWN else self.voices.info(name)

    def _load_voice_choice(self):
        try:
            with open(self._voice_file(), encoding="utf-8") as f:
                d = json.load(f)
            name = str(d.get("name") or "")
            return self._usual_voice() if d.get("light") and not self._light(name) else name  # the light voice is gone: as if none was chosen
        except (OSError, ValueError, AttributeError):
            return self._usual_voice()

    def _usual_voice(self):
        c = self.character  # not chosen yet: the character's own, else one the profile names, else [companion] voice
        if c.get("voice_file") or c.get("voice"):
            return self.OWN if self.own_voice() else str(c.get("voice") or "")
        return str(self.s.get("voice") or "")

    def _usual_ref(self):
        """The reference that speaks for a light voice that cannot (never a private one: who listens is not known here)."""
        v = self._voice_info(self._usual_voice())
        if not v or v["private"]:
            return None
        return v["path"] if v.get("latent") else self._short_ref(v["path"])

    def _chosen_light(self):
        return self._light(self.voice_name)

    def _latents(self):
        """Whether the voice's worker takes a latent reference: companion_tts.py does, the others (MF) want a WAV."""
        return not self.s["tts_worker"]

    def voice_list(self, private_ok):
        """The voices this client may choose: the character's own first (name ""), then the house's voices."""
        own = {"name": "", "label": f"{self.character['name']}の声（説明から作る）", "source": "caption", "private": False}
        mine = self.own_voice()
        return [own] + ([{k: mine.get(k) for k in ("name", "label", "source", "private", "seconds")}] if mine else []) + [x.view() for n, x in self.lights.items() if self._light(n)] + [{k: v.get(k) for k in ("name", "label", "source", "private", "seconds")} for v in self.voices.list(private_ok, latent=self._latents())]

    def set_voice(self, name, private_ok):
        name = name or ""
        light = self._light(name)
        if light and self.state == "ready" and self.voice:  # ready first, then chosen: when it does not start, the voice stays
            try:
                self.voice.ready(light)
            except CompanionError as e:
                raise CompanionError("part_failed", f"「{light.label}」の準備ができませんでした: {e}", 409) from None
        if name and not light and not (self.own_voice() if name == self.OWN else self.voices.path(name, private_ok, latent=self._latents())):
            raise CompanionError("unknown_voice", f"声 {name!r} はありません (または使えません)", 404)
        fd = os.open(self._voice_file(), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"name": name, "t": time.time(), **({"light": True} if light else {})}, f, ensure_ascii=False)
        self.voice_name = name
        self.logf(f"companion voice: {name or '(caption)'}")
        if self.state == "ready":
            threading.Thread(target=self.make_reactions, daemon=True).start()
        return self.voice_view(private_ok)

    def voice_ref(self, private_ok, make=True):
        """(the reference, a WAV or a latent of the house's voices, or None; the name used). A private voice is not used for a client without private_voices:
        it gets the character's own voice instead (so a client without private_voices never makes speech with someone's recording)."""
        v = self._voice_info(self.voice_name) if self.voice_name else None
        if not v and self.voice_name in self.lights:  # its files went away in use
            v = self._voice_info(self._usual_voice())
        if not v or (v["private"] and not private_ok):
            return None, ""
        cut = make and not v.get("latent")  # the worker cuts a latent to the same length itself
        return (self._short_ref(v["path"]) if cut else v["path"]), v["name"]

    def _short_ref(self, path):
        """The first voice_ref_seconds of a reference, as a cached copy (made again when the source changes)."""
        secs = float(self.s.get("voice_ref_seconds") or 0)
        if secs <= 0:
            return path
        try:
            st = os.stat(path)
        except OSError:
            return path
        key = hashlib.sha256(f"{path}|{st.st_mtime_ns}|{st.st_size}|{secs}".encode()).hexdigest()[:16]
        d = os.path.join(self.history.dir, "voices")
        out = os.path.join(d, f"ref-{key}.wav")
        with self._ref_lock:
            return out if os.path.exists(out) else self._cut_ref(path, out, secs)

    def _cut_ref(self, path, out, secs):
        os.makedirs(os.path.dirname(out), mode=0o700, exist_ok=True)
        tmp = f"{out}.{os.getpid()}.tmp.wav"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-t", str(secs), "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", tmp],
                           capture_output=True, text=True, timeout=60)
        if r.returncode or not os.path.exists(tmp):
            return path
        os.chmod(tmp, 0o600)
        os.replace(tmp, out)
        return out

    def voice_view(self, private_ok):
        _, used = self.voice_ref(private_ok, make=False)
        v = self._voice_info(self.voice_name) if self.voice_name else None
        return {"name": self.voice_name if (not v or private_ok or not v["private"]) else "", "used": used,
                "missing": bool(self.voice_name and not v), **({"style": False, "note": v["note"]} if v and v.get("source") == "light" else {})}
