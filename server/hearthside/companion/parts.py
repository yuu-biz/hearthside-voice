"""The parts table (docs/house-config.md 「部品の配置」): which part does each role of the companion, and where it runs.

    [parts.<name>]   kind = "llm" | "tts" | "stt"; engine; at = "server" (default) | "client"; gpu = true when the server's
                     GPU is lent to it (only a part on the server is); and what its engine needs:
                       llm  engine "house"  the house's own head (its gate loads `model` on the GPU: gpu defaults to true)
                            engine "openai" an OpenAI-compatible server at `url` (`model`, `timeout`): nothing is loaded here
                       tts  engine "worker" the voice worker, a child of the server (`command`; empty: the house's own)
                            engine "http"   a hearthside-part tts at `url` (`token_file`: the file of its token, `timeout`)
                       stt  engine "worker" the recognizer, a child of the server (`exe`, `model`, `device`, `threads`)
                            engine "http"   a hearthside-part stt at `url` (`token_file`, `timeout`)
    [use]            front, back, tts, stt: the names of the parts for that role, tried from the left (back: front's when absent)
    [use.presets.<name>]  the same keys, for the roles a preset moves (the PC app's buttons: PUT /api/v1/parts/use)

A house without [parts] gets the table its [companion] settings mean (from_settings), so it runs as before. What a part says
of its engine is laid over the settings it stands for (overlay): model, rewrite_url, tts_worker, stt_exe... This version runs
the engines above from the server. A part at the client (P5: ears or voice the client runs itself) is not called by the
server: a client that says it runs it (POST /api/v1/device/parts) does that role itself where its name comes first (at_client);
the server's choice is the first part it calls (so each role still needs one). Only the server's parts with gpu = true make
the companion take the GPU (gpu_parts)."""
from dataclasses import dataclass, field

ROLES = {"front": "llm", "back": "llm", "tts": "tts", "stt": "stt"}
RUNS = {"llm": ("house", "openai"), "tts": ("worker", "http"), "stt": ("worker", "http")}  # what this version calls from the server
KEYS = {"kind", "engine", "at", "gpu", "url", "model", "timeout", "command", "exe", "device", "threads", "token_file"}
HOME = "home"  # the preset that is the house's own [use]
HERE = {"house", "worker"}  # the engines that run on the server itself (the only ones the server's GPU can be lent to)


@dataclass(frozen=True)
class Part:
    name: str
    kind: str
    engine: str
    at: str = "server"
    gpu: bool = False
    url: str = ""
    model: str = ""
    timeout: float = 0
    command: tuple = ()
    token_file: str = ""
    stt: dict = field(default_factory=dict)  # exe, model, device, threads of a recognizer worker

    def runs_here(self):
        return self.at == "server" and self.engine in RUNS[self.kind]

    def view(self):
        """What a screen may show of it (no commands; a url is an address, not a secret)."""
        return {"name": self.name, "kind": self.kind, "engine": self.engine, "at": self.at, "gpu": self.gpu,
                **({"url": self.url} if self.url else {}), **({"model": self.model} if self.model else {})}


def from_settings(s):
    """The table the [companion] settings mean (a house before P3): the head of the house's gate, the back stage at
    rewrite_url or the head, the voice worker (tts_worker or the house's), the recognizer of stt_exe."""
    parts = {"head": Part("head", "llm", "house", gpu=True, model=s["model"]),
             "voice": Part("voice", "tts", "worker", gpu=True, command=tuple(s["tts_worker"] or ())),
             "ears": Part("ears", "stt", "worker", stt={k: s["stt_" + k] for k in ("exe", "model", "device", "threads")})}
    if s["rewrite_url"]:
        parts["back"] = Part("back", "llm", "openai", url=s["rewrite_url"], model=s["model"], timeout=s["rewrite_timeout_seconds"])
    use = {"front": ["head"], "back": ["back" if s["rewrite_url"] else "head"], "tts": ["voice"], "stt": ["ears"]}
    return parts, use


def read_part(name, x):
    if not isinstance(x, dict):
        raise ValueError(f"[parts.{name}] is a table")
    if bad := sorted(set(x) - KEYS):
        raise ValueError(f"[parts.{name}]: unknown keys {bad}")
    kind = x.get("kind")
    if kind not in RUNS:
        raise ValueError(f"[parts.{name}] kind is llm, tts or stt")
    engine, at = str(x.get("engine") or ""), str(x.get("at") or "server")
    if not engine:
        raise ValueError(f"[parts.{name}] has no engine")
    if at not in ("server", "client"):
        raise ValueError(f"[parts.{name}] at is server or client")
    if engine in ("openai", "http") and not x.get("url"):
        raise ValueError(f"[parts.{name}] engine {engine} needs a url")
    command = x.get("command") or ()
    if not isinstance(command, (list, tuple)) or not all(isinstance(c, str) for c in command):
        raise ValueError(f"[parts.{name}] command is a list of strings")
    gpu = x.get("gpu", kind == "llm" and engine == "house")
    if not isinstance(gpu, bool):
        raise ValueError(f"[parts.{name}] gpu is true or false")
    return Part(name, kind, engine, at, gpu and at == "server" and engine in HERE, str(x.get("url") or "").rstrip("/"), str(x.get("model") or ""),
                float(x.get("timeout") or 0), tuple(command), str(x.get("token_file") or ""),
                {k: x[k] for k in ("exe", "model", "device", "threads") if k in x and kind == "stt"})


class Table:
    """The parts and the use of the house. written: the house wrote [parts] (else the table is its settings'). down: the
    names of parts that failed in use (skipped when a role is chosen, until the use is changed)."""

    def __init__(self, s, parts=None, use=None, down=()):
        self.written = bool(parts)
        if parts:
            self.parts = {n: read_part(n, x) for n, x in parts.items()}
            self.use = {r: list((use or {}).get(r) or []) for r in ROLES}
            if not self.use["back"]:
                self.use["back"] = list(self.use["front"])
            self.presets = {str(k): self._check({r: list(v) for r, v in (p or {}).items()}, f"[use.presets.{k}]")
                            for k, p in ((use or {}).get("presets") or {}).items()}
            if self.presets and HOME not in self.presets:  # back to what the house wrote (the PC app's 「いつもの」)
                self.presets[HOME] = {r: list(v) for r, v in self.use.items()}
        else:
            self.parts, self.use = from_settings(s)
            self.presets = {}
        self._check(self.use, "[use]")
        self.preset = HOME  # the preset in use ("": roles moved one by one)
        self.down = set(down)
        self.chosen = {r: self._first(r) for r in ROLES}

    def _check(self, use, where):
        for role, names in use.items():
            if role not in ROLES:
                raise ValueError(f"{where}: no role {role!r} (front, back, tts, stt)")
            if not isinstance(names, list) or not names:
                raise ValueError(f"{where} {role}: a list of part names")
            for n in names:
                if n not in self.parts:
                    raise ValueError(f"{where} {role}: no part named {n!r}")
                if self.parts[n].kind != ROLES[role]:
                    raise ValueError(f"{where} {role}: {n!r} is a {self.parts[n].kind} part, not {ROLES[role]}")
        return use

    def changed(self, preset=None, use=None, down=None):
        """A table of the same parts with the use changed: a preset's roles, then `use`'s, laid over the use now. ValueError
        when a name is not a preset or a part of that role, or a role has no part the server calls."""
        new = {r: list(v) for r, v in self.use.items()}
        if preset is not None:
            if preset not in self.presets:
                raise ValueError(f"no preset named {preset!r}" + (f" (there are {', '.join(self.presets)})" if self.presets else ""))
            new.update(self.presets[preset])
        if use:
            new.update(self._check({r: list(v) for r, v in use.items()}, "use"))
        t = Table.__new__(Table)
        t.written, t.parts, t.presets, t.use = self.written, self.parts, self.presets, new
        t.down = set(self.down if down is None else down)
        t.preset = (preset if not use else "") if preset is not None else ("" if use else self.preset)
        t.chosen = {r: t._first(r) for r in ROLES}
        return t

    def after_failing(self, role):
        """The table with the part of `role` taken as down: the next of its use (ValueError: there is none)."""
        return self.changed(down=self.down | {self[role].name})

    def _first(self, role):
        for n in self.use[role]:
            if self.parts[n].runs_here() and n not in self.down:
                return self.parts[n]
        if any(n in self.down for n in self.use[role]):
            raise ValueError(f"[use] {role}: no part left of {self.use[role]} (down: {', '.join(sorted(self.down))})")
        raise ValueError(f"[use] {role}: none of {self.use[role]} is a part the server calls in this version (engines {', '.join(RUNS[ROLES[role]])}, at the server)")

    def __getitem__(self, role):
        return self.chosen[role]

    def gpu_parts(self, with_llm=True):
        """The roles whose part on the server takes its GPU: one hold of it for all (the voice worker holds it)."""
        return tuple(r for r, need in (("tts", self["tts"].gpu), ("llm", with_llm and self["front"].gpu)) if need)

    def head_loads(self):
        """Is the conversation's model loaded by the house's gate (the head of the house)?"""
        return self["front"].engine == "house"

    def overlay(self, s):
        """The settings with what the chosen parts say laid over the keys they stand for (a table from the settings: the same)."""
        f, b, t, e = self["front"], self["back"], self["tts"], self["stt"]
        out = dict(s)
        if f.model:
            out["model"] = f.model
        if b.engine == "openai":
            out.update(rewrite_url=b.url, **({"rewrite_timeout_seconds": b.timeout} if b.timeout else {}))
        elif self.written:
            out["rewrite_url"] = ""  # the back stage is the house's head: the front's model
        if self.written:
            out["tts_worker"] = list(t.command) if t.engine == "worker" else []
        out.update({"stt_" + k: v for k, v in e.stt.items()} if e.engine == "worker" else {})
        return out

    def at_client(self, declared):
        """{role: part name} of the roles a client does itself: the first of the role's use (not down) that is a part this client
        said it runs (POST /api/v1/device/parts, a part at = "client"), before the part the server chose. Ears and voice only."""
        out = {}
        for role in ("stt", "tts"):
            for n in self.use[role]:
                p = self.parts[n]
                if n in self.down:
                    continue
                if p.at == "client" and n in declared:
                    out[role] = n
                    break
                if p is self.chosen[role]:
                    break
        return out

    def client_parts(self):
        return {n for n, p in self.parts.items() if p.at == "client" and p.kind in ("stt", "tts")}

    def view(self):
        return {"parts": [p.view() for p in self.parts.values()], "use": self.use, "chosen": {r: p.name for r, p in self.chosen.items()},
                "presets": self.presets, "preset": self.preset, "down": sorted(self.down), "written": self.written, "gpu": list(self.gpu_parts())}
