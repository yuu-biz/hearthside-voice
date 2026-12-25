"""The companion's ports to the house it runs in (docs/plugins.md): what the companion
(server/hearthside/companion/, desk.py, quick.py, talk_eval.py, ...) needs of the machine and of the programs around it, and
nothing more. The companion reads these and never the house's own modules; the house hands it one House.

  places    the data folder, the settings of a section (the defaults are the companion's own), the profiles, the head's and the voice's addresses
  gate      who holds the GPU, waiting for it, the house's own jobs on it, the CPU's yielding, the head's model loaded
  voices    the reference voices to choose from, and what a clip made with one depends on
  launcher  how a worker of the voice or of the ears is started and stopped
  status    the machine's own state (disk, memory, GPU, what runs), to be answered aloud; or None
  auth      who is asking (the PC app): a dependency of the web framework that returns the client

Only the standard library here. What is bundled (the nothing gate, children for workers, no voices) is enough to run
the companion on one machine; the house replaces any of them.
Tests use the same small ones, or fakes of their own; every one passes the contracts of tests/test_companion_ports.py."""
import os
import signal
import subprocess
from contextlib import nullcontext
from typing import Any, Callable, Protocol


class GpuBusy(Exception):
    """The GPU is held by someone the request may not displace. .holder: who holds it (a dict), or None."""

    def __init__(self, holder, hint=""):
        who = holder.get("owner", "unknown") if holder else "unknown"
        super().__init__(f"the GPU is in use by {who}" + (f" since {holder.get('since')}" if holder and holder.get("since") else "") + (f"; {hint}" if hint else ""))
        self.holder = holder


# ---------- the ports ----------

class Places(Protocol):
    root: str  # what relative paths in a profile (and the profiles' folder) are read against
    profiles: str  # the folder of the profiles (<name>.yaml), relative to root or absolute

    def data(self) -> str: ...  # the data folder: <data>/companion/<character>/, <data>/companion/shared/, ...
    def settings(self, section: str) -> dict: ...  # the house's settings of a section ("companion", "desk"), as written
    def llm(self) -> dict: ...  # the head: {"url": an OpenAI-compatible server, "load_timeout_seconds"}
    def voice(self) -> dict: ...  # the voice's worker: {"irodori_repo", "irodori_checkpoint", "irodori_env": {...}}
    def voice_worker(self) -> list: ...  # the voice's worker command when [companion] tts_worker is empty


class Guard(Protocol):
    def someone_waits(self) -> bool: ...  # a job stands in line for the GPU
    def view(self) -> dict | None: ...  # what the screens show of the line
    def can_preempt(self) -> tuple: ...  # (may the holder be asked to stop now, in how many seconds)
    def preempt(self) -> bool: ...  # ask it


class Gate(Protocol):
    Busy: type  # the exception the gate's commands end in when the GPU is taken (GpuBusy or a subclass of the house's)
    guard: Guard | None  # the line, when the house has one; None: the companion keeps its fixed idle time

    def holder(self) -> dict | None: ...  # who holds the GPU ({"owner", "since", ...}), or None
    def waiting(self) -> Any: ...  # true when someone waits for the GPU
    def ours(self, holder: dict | None) -> bool: ...  # is that the companion's own voice holding it
    def who(self, holder: dict | None) -> str: ...  # the holder in words for the owner (「画像を作る仕事」)
    def busy(self) -> str | None: ...  # the house's own jobs use the GPU now: in words, else None
    def before_start(self) -> Any: ...  # a context the companion starts inside (the house makes room first)
    def wrap(self, command: list, job: str, wait: int, parts: tuple) -> list: ...  # the command to run holding the GPU for these parts
    def factor(self, busy: bool, now: float | None = None) -> None: ...  # the owner is being talked with: heavy CPU jobs wait
    def running(self) -> list: ...  # the head's models loaded now
    def load(self, model: str) -> None: ...
    def unload(self, model: str) -> None: ...
    def at_work(self, model: str) -> str | None: ...  # another model writing an answer on the GPU now, or None


class Voices(Protocol):
    def list(self, private_ok: bool = True, latent: bool = False) -> list: ...  # [{"name", "label", "source", "private", "seconds", "path", ...}]
    def info(self, name: str) -> dict | None: ...
    def path(self, name: str, private_ok: bool = True, latent: bool = False) -> Any: ...
    def latent(self, path: str, reading: dict) -> Any: ...  # the reference of a latent voice file, read this way
    def key(self, ref: Any) -> str: ...  # what a clip made with this reference depends on (the name it is kept under)
    def file_key(self, ref: Any) -> str: ...  # the same, for a reference that may be a plain file
    def check_eq(self, eq: list) -> list: ...  # a profile's eq as the voice reads it; ValueError when it cannot
    def check_reading(self, reading: dict) -> dict: ...  # a latent voice's reading; ValueError when it cannot
    def join(self, files: list, out: str, gap_ms: int) -> None: ...  # the clips of a reply as one WAV


class Launcher(Protocol):
    def command(self, part: str, command: list, *, label: str = "", env: dict | None = None, memory: str | None = None,
                cpu_weight: int | None = None) -> list: ...  # part "voice" or "ears": the command line that starts it
    def stop(self, part: str, proc: subprocess.Popen | None = None) -> None: ...  # stop it (it did not end by itself)


class Status(Protocol):
    """The machine's own state, to be answered aloud (disk, memory, GPU, what runs). What it asks of that state, and how it is said, is the house's."""
    def __call__(self) -> dict | None: ...  # the state, or None when it cannot be read
    def kind(self, text: str) -> str | None: ...  # what a line asks of the state (the house's own names for it), or None: it asks nothing of it
    def answer(self, kind: str, state: dict) -> str: ...  # the spoken answer


class Auth(Protocol):
    client: Callable  # a dependency of the web framework: -> the client (.name, .private_voices), or the request is refused
    owner: Callable  # (client) -> bool: it is the owner's own screen (what sets the usual place, reads it), not a token
    # need(*scopes) -> a dependency like `client` that lets in only a client with one of these scopes (.scopes): the conversation's
    # own paths (hearthside.api). Optional: without it, `client` is let in everywhere (a house without scopes)


# ---------- what is bundled ----------

class NothingGate:
    """The GPU is always free and nothing waits; the head's server keeps its models loaded by itself."""
    Busy = GpuBusy
    guard = None

    def holder(self):
        return None

    def waiting(self):
        return []

    def ours(self, holder):
        return False

    def who(self, holder):
        return f"別の仕事（{(holder or {}).get('owner') or '不明'}）"

    def busy(self):
        return None

    def before_start(self):
        return nullcontext()

    def wrap(self, command, job, wait, parts):
        return list(command)

    def factor(self, busy, now=None):
        pass

    def running(self):
        return []

    def load(self, model):
        pass

    def unload(self, model):
        pass

    def at_work(self, model):
        return None


class Children:
    """Workers as child processes of the companion itself (their own process group, stopped by a signal)."""

    def command(self, part, command, *, label="", env=None, memory=None, cpu_weight=None):
        return list(command)

    def stop(self, part, proc=None):
        if proc is not None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except OSError:
                pass


class NoVoices:
    """Only the character's own voice (made from its caption): no reference voices to choose."""

    def list(self, private_ok=True, latent=False):
        return []

    def info(self, name):
        return None

    def path(self, name, private_ok=True, latent=False):
        return None

    def latent(self, path, reading):
        return Latent(path, reading)

    def key(self, ref):
        if not isinstance(ref, Latent):
            return str(ref)
        try:
            t = os.stat(ref).st_mtime_ns
        except OSError:
            t = 0
        return f"{ref}|{t}|{sorted(ref.reading.items())}"

    def file_key(self, ref):
        return self.key(ref) if isinstance(ref, Latent) else f"{ref}|{os.stat(ref).st_mtime_ns}"

    def check_eq(self, eq):
        from .voice_worker.eq_check import check_eq  # the bundled voice's (what clip_tidy.py applies)
        return check_eq(eq)

    def check_reading(self, reading):
        from .voice_worker.latent_ref import check_reading  # the bundled voice's
        return check_reading(reading)

    def join(self, files, out, gap_ms):
        import wave
        with wave.open(files[0]) as w0:
            params = w0.getparams()
        with wave.open(out, "wb") as o:
            o.setparams(params)
            for i, f in enumerate(files):
                with wave.open(f) as w:
                    o.writeframes(w.readframes(w.getnframes()))
                if i < len(files) - 1:
                    o.writeframes(b"\0\0" * int(params.framerate * gap_ms / 1000) * params.nchannels)


class Latent(str):
    """The path of a latent voice file, with how it is read."""

    def __new__(cls, path, reading=None):
        x = super().__new__(cls, path)
        x.reading = dict(reading or {})
        return x


class House:
    """All the ports in one. Left out: the bundled one (a nothing gate, children, no voices, no status, no auth)."""

    def __init__(self, places: Places, gate: Gate | None = None, voices: Voices | None = None, launcher: Launcher | None = None,
                 status: Status | None = None, auth: Auth | None = None, **more):
        self.places, self.gate, self.voices = places, gate or NothingGate(), voices or NoVoices()
        self.launcher, self.status, self.auth = launcher or Children(), status, auth
        self.__dict__.update(more)  # what a house hands to one part only (talk_eval: measure, silent_voice)


PORTS = ("places", "gate", "voices", "launcher", "status", "auth")
