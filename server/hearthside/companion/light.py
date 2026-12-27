"""The light voices ([companion] light_voices, docs/house-config.md 「速い声」): a voice of one character with a worker of its own on the
CPU (voice_worker/companion_tts_chibi.py), chosen in the list of voices like any other. The usual voice stays loaded beside it, so
the GPU's hold is as ever, the change is there from the next reply, and a clip the light one cannot make is made by the usual one.

    [companion.light_voices.<name>]   label, character (the id of whom it is), python (of its own environment), model, yomi (folders),
                                      voice, threads, words = {"語" = "カタカナ'"}, or command (in python's place: another worker, or
                                      this one, "{TTS_CHIBI}", started in a unit of its own)

A house without them has nothing of this file at work. One whose files are not there is not in the list."""
import hashlib
import json
import os
import re
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field

from .. import voice_worker
from .config import CompanionError
from .voice import Voice

KEYS = {"label", "character", "python", "command", "model", "yomi", "voice", "threads", "words"}
NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
RETRY_S = 60  # a worker that did not start is not tried again for every sentence
NOTE = "話し方の指示と感情のタグは効きません"


@dataclass(frozen=True)
class Light:
    name: str
    label: str
    character: str
    command: tuple
    model: str
    yomi: str
    voice: str = ""
    threads: int = 2
    words: dict = field(default_factory=dict)

    def there(self):
        return (all(os.path.isfile(os.path.join(d, f)) for d in (self.model, self.yomi) for f in ("model.safetensors", "config.json"))
                and all(os.path.isfile(c) for c in self.command if os.path.isabs(c)))

    def spec(self):
        """VOICE.json of the worker."""
        return {"model": self.model, "yomi": self.yomi, "voice": self.voice, "threads": self.threads, "words": self.words}

    def key(self):
        """What a clip made with it depends on: the model and the readings the house gave."""
        try:
            st = os.stat(os.path.join(self.model, "model.safetensors"))
            made = [st.st_mtime_ns, st.st_size]
        except OSError:
            made = []
        return "light-" + hashlib.sha256(json.dumps([self.spec(), made], sort_keys=True).encode()).hexdigest()[:16]

    def ref(self):
        return LightRef(self)

    def view(self):
        """style: whether the ways of speaking and the marks of feelings do anything with this voice (absent: they do)."""
        return {"name": self.name, "label": self.label, "source": "light", "private": False, "seconds": None, "style": False, "note": NOTE}


class LightRef(str):
    """What voice_ref gives for a light voice: a path like any reference, which says whose worker makes the clip."""

    def __new__(cls, light):
        s = super().__new__(cls, os.path.join(light.model, "model.safetensors"))
        s.light = light
        return s


def ref_key(voices, ref, file=False):
    """voices.key (file: file_key) of a reference, a light voice's own for one."""
    light = getattr(ref, "light", None)
    return light.key() if light else voices.file_key(ref) if file else voices.key(ref)


def read_lights(s, root):
    """{name: Light} of [companion] light_voices; ValueError for what cannot be (as a wrong part is refused at the start)."""
    out = {}
    for name, x in (s.get("light_voices") or {}).items():
        where = f"[companion.light_voices.{name}]"
        if not isinstance(x, dict) or not NAME.match(name):
            raise ValueError(f"{where} is a table, its name letters, digits, - and _")
        if bad := sorted(set(x) - KEYS):
            raise ValueError(f"{where}: unknown keys {bad}")
        if missing := [k for k in ("label", "character", "model", "yomi") if not isinstance(x.get(k), str) or not x[k]]:
            raise ValueError(f"{where} needs {', '.join(missing)}")
        command = x.get("command") or ([x["python"], voice_worker.TTS_CHIBI] if x.get("python") else None)
        if not isinstance(command, list) or not all(isinstance(c, str) for c in command):
            raise ValueError(f"{where} needs python (a path), or command (a list of strings)")
        words = x.get("words") or {}
        if not isinstance(words, dict) or not all(isinstance(v, str) for v in words.values()):
            raise ValueError(f"{where} words is a table: \"語\" = \"カタカナ\"")
        at = lambda p: os.path.normpath(os.path.join(root, os.path.expanduser(p)))  # noqa: E731
        out[name] = Light(name, x["label"], x["character"], (at(command[0]), *(voice_worker.TTS_CHIBI if c == "{TTS_CHIBI}" else c for c in command[1:])), at(x["model"]), at(x["yomi"]),
                          str(x.get("voice") or ""), int(x.get("threads") or 2), dict(words))
    return out


class LightWorker(Voice):
    """A light voice's worker: a child of the server, never under the gate nor in the launcher's unit (that one is the usual voice's)."""

    def __init__(self, light, s, character, workdir):
        super().__init__(None, s, character, workdir, cmd=list(light.command), gpu=())
        self.light, self.silent = light, False

    def _file(self, name, body):
        p = os.path.join(self.workdir, name)
        with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(body, f, ensure_ascii=False)
        return p

    def take(self, wait_for_gpu=False, check=None):
        cmd = [*self.cmd, self._file("tts-light.json", self.light.spec()), self._file("tts-light-settings.json", {})]
        self.log = open(os.path.join(self.workdir, "tts-light.log"), "w")
        try:
            self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, start_new_session=True, bufsize=1)
        except OSError as e:
            raise CompanionError("tts_failed", f"the light voice did not start: {type(e).__name__}", 500) from None
        if self._read(30) is None:
            self.stop(immediate=True)
            raise CompanionError("tts_failed", f"the light voice did not start; see {self.log.name}", 500)

    def _read(self, timeout, check=None):
        r = super()._read(min(timeout, 60 if timeout > 120 else 15), check)  # a clip takes 0.1 s: 15 s is a worker that hangs
        self.silent = r is None
        return r

    def speak(self, text, out, seed, ref=None, steps=None):
        try:
            return super().speak(text, out, seed)
        except (CompanionError, OSError) as e:
            if self.silent or isinstance(e, OSError):  # its next line would be this clip's: begin anew
                self.stop(immediate=True)
            raise

    def stop(self, immediate=False):
        p = self.proc
        super().stop(immediate)
        if p and p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass


class WithLight:
    """The usual voice, and beside it the light one's worker from when it is first wanted until the session ends. A clip goes to
    the one its reference names. Whatever else is asked of a voice is the usual one's."""

    def __init__(self, voice, chosen, usual_ref, log):
        self.usual, self.chosen, self.usual_ref, self.logf = voice, chosen, usual_ref, log
        self.worker, self.failed_at, self.starting = None, None, threading.Lock()

    def __getattr__(self, name):  # alive, take, voice_file, lock...: the usual voice's
        if name == "usual":
            raise AttributeError(name)
        return getattr(self.usual, name)

    def load(self):
        r = self.usual.load()
        if light := self.chosen():
            self._get_ready(light)
        return r

    def ready(self, light, again=True):
        """The light voice's worker, started and loaded if it is not (about 3 s). again: also when it failed a moment ago."""
        with self.starting:
            w = self.worker
            if w and w.alive() and w.light == light:
                return w
            if not again and self.failed_at and time.monotonic() - self.failed_at < RETRY_S:
                raise CompanionError("tts_failed", "the light voice did not start a moment ago", 500)
            self.worker = None
            if w:
                w.stop()
            w = LightWorker(light, self.usual.s, self.usual.c, self.usual.workdir)
            try:
                w.take()
                r = w.load()
            except (CompanionError, OSError) as e:
                w.stop(immediate=True)
                self.failed_at = time.monotonic()
                raise e if isinstance(e, CompanionError) else CompanionError("tts_failed", f"the light voice did not load: {type(e).__name__}", 500) from None
            self.worker, self.failed_at = w, None
            self.logf(f"companion light voice: {light.name} loaded ({r.get('load_s')} s)")
            return w

    def speak(self, text, out, seed, ref=None, steps=None):
        light = getattr(ref, "light", None)
        if not light:
            return self.usual.speak(text, out, seed, ref, steps)
        try:
            return self.ready(light, again=False).speak(text, out, seed)
        except CompanionError as e:
            self.logf(f"companion light voice: {e}; the usual voice says it")
            return self.usual.speak(text, out, seed, self.usual_ref(), steps)

    def use(self, character, workdir):
        with self.starting:
            w, self.worker = self.worker, None  # it is the last character's
        if w:
            w.stop()
        self.usual.use(character, workdir)
        if light := self.chosen():  # the new one's own: made ready before the first line, not by it
            threading.Thread(target=self._get_ready, args=(light,), daemon=True).start()

    def _get_ready(self, light):
        try:
            self.ready(light)
        except CompanionError as e:  # the usual voice speaks meanwhile
            self.logf(f"companion light voice: {e}")

    def stop(self, immediate=False):
        with self.starting:
            w, self.worker = self.worker, None
        if w:
            w.stop(immediate)
        self.usual.stop(immediate)
