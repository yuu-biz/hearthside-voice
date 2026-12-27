"""The settings file of a server of hearthside's own (hearthside serve; docs/serve.md): one TOML file, no secrets in it.

    [server]     listen ("127.0.0.1:8395"), allow_remote (false), data (the home: conversations, errands, tokens),
                 profiles (the characters), tokens (the file of tokens: hashes only), page (true: the owner's page at /)
    [llm]        url (an OpenAI-compatible server, before /v1), load_timeout_seconds
    [voice]      worker (a command: the voice worker's lines, docs/plugins.md), or irodori_repo / irodori_checkpoint / irodori_env
    [ears]       worker (a command: the recognizer's lines), or none: [companion] stt_exe and stt_model (speech.cpp)
    [companion]  [desk]   the companion's settings (hearthside.companion.defaults): what is not written is the default
    [auth]       the owner's browser without a token (hearthside.logins): owner_logins (names the front says, e.g. tailscale
                 serve's Tailscale-User-Login), login_header, login_header_uids ([0]: the front runs as root), origins,
                 logins (the file of `hearthside login add`: <data>/logins.json)
    [house]      the house's own parts, by "module:name" (called with the Config): gate, voices, launcher, status, auth;
                 or house: the whole companion_ports.House at once (its parts then; what it leaves out is the bundled one);
                 routes: called with (app, server) after the paths of hearthside, for the house's own paths;
                 paths: folders put before the others for those modules

A relative path is from the folder of the file; "~" is the home folder. In a command, "{TTS}", "{TTS_MF}" and "{TTS_CHIBI}" are the bundled voice
workers (hearthside.voice_worker) and "{python}" this Python."""
import importlib
import ipaddress
import os
import sys
import tomllib

from . import voice_worker

DEFAULT_LISTEN = "127.0.0.1:8395"
DEFAULT_DATA = "~/.local/share/hearthside"
SECTIONS = ("server", "llm", "voice", "ears", "companion", "desk", "house", "auth", "parts", "use")
HOUSE_PARTS = ("gate", "voices", "launcher", "status", "auth")


class ConfigError(Exception):
    pass


def listen_of(text):
    """"host:port" -> (host, port). The host may be an IPv6 address in brackets."""
    text = str(text).strip()
    host, sep, port = text.rpartition(":")
    if not sep or not port.isdigit() or not host:
        raise ConfigError(f"listen: write host:port (got {text!r})")
    host = host.strip("[]")
    port = int(port)
    if not 0 < port < 65536:
        raise ConfigError(f"listen: no such port {port}")
    return host, port


def loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class Config:
    """The file read: .raw (the sections), .root (its folder), and the paths made absolute."""

    def __init__(self, path):
        self.path = os.path.abspath(os.path.expanduser(path))
        self.root = os.path.dirname(self.path)
        try:
            with open(self.path, "rb") as f:
                self.raw = tomllib.load(f)
        except OSError as e:
            raise ConfigError(f"cannot read {self.path}: {e.strerror}") from None
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{self.path}: {e}") from None
        unknown = sorted(set(self.raw) - set(SECTIONS))
        if unknown:
            raise ConfigError(f"{self.path}: unknown sections {', '.join(unknown)} (known: {', '.join(SECTIONS)})")
        for name in SECTIONS:
            if not isinstance(self.raw.setdefault(name, {}), dict):
                raise ConfigError(f"[{name}] must be a table")
        s = self.raw["server"]
        self.host, self.port = listen_of(s.get("listen", DEFAULT_LISTEN))
        if not loopback(self.host) and s.get("allow_remote") is not True:
            raise ConfigError(f"listen {self.host}: only this machine (127.0.0.1) unless [server] allow_remote = true. Put a "
                              "front (a reverse proxy, tailscale serve) before it rather than opening it")
        self.data = self.where(s.get("data", DEFAULT_DATA))
        self.profiles = self.where(s.get("profiles", "profiles"))
        self.tokens = self.where(s.get("tokens", os.path.join(self.data, "tokens.json")))
        self.logins = self.where(self.raw["auth"].get("logins", os.path.join(self.data, "logins.json")))

    def where(self, p):
        p = os.path.expanduser(str(p))
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(self.root, p))

    def command(self, cmd):
        """A command of the file: its placeholders filled."""
        if not isinstance(cmd, list) or not all(isinstance(x, str) for x in cmd):
            raise ConfigError(f"a command is a list of strings (got {cmd!r})")
        fill = {"{TTS}": voice_worker.TTS, "{TTS_MF}": voice_worker.TTS_MF, "{TTS_CHIBI}": voice_worker.TTS_CHIBI, "{python}": sys.executable}
        return [fill.get(x, x) for x in cmd]

    def part(self, name, default=None):
        """The house's part `name` of [house] ("module:callable", called with this Config), or default."""
        made = self.ref(name)
        return made(self) if made else default

    def ref(self, name):
        """What [house] `name` names ("module:name"), not called; None when it is not written."""
        ref = self.raw["house"].get(name)
        if not ref:
            return None
        mod, sep, attr = str(ref).partition(":")
        if not sep or not mod or not attr:
            raise ConfigError(f"[house] {name}: write module:name (got {ref!r})")
        for p in reversed([self.where(x) for x in self.raw["house"].get("paths", [])]):
            if p not in sys.path:
                sys.path.insert(0, p)
        try:
            return getattr(importlib.import_module(mod), attr)
        except (ImportError, AttributeError) as e:
            raise ConfigError(f"[house] {name}: {e}") from None


def ears_worker(cfg):
    """The recognizer's command of [ears] worker, or None (the companion's own: stt_exe)."""
    w = cfg.raw["ears"].get("worker")
    return cfg.command(w) if w else None


class FilePlaces:
    """companion_ports.Places of the settings file."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.root, self.profiles = cfg.root, cfg.profiles

    def data(self):
        return self.cfg.data

    def settings(self, section):
        return self.cfg.raw.setdefault(section, {})

    def llm(self):
        x = self.cfg.raw["llm"]
        return {"url": str(x.get("url", "http://127.0.0.1:8080")).rstrip("/"), "load_timeout_seconds": x.get("load_timeout_seconds", 30)}

    def voice(self):
        x = self.cfg.raw["voice"]
        return {"irodori_repo": self.cfg.where(x["irodori_repo"]) if x.get("irodori_repo") else "",
                "irodori_checkpoint": x.get("irodori_checkpoint", ""), "irodori_env": dict(x.get("irodori_env", {}))}

    def voice_worker(self):
        x = self.cfg.raw["voice"]
        if x.get("worker"):
            return self.cfg.command(x["worker"])
        repo = self.voice()["irodori_repo"]
        return [os.path.join(repo, ".venv", "bin", "python"), voice_worker.TTS] if repo else []
