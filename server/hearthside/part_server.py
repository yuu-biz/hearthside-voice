"""hearthside-part: one part of the companion (the voice or the ears) on a machine of its own (docs/house-config.md, the
configuration b: the head on one machine, the voice and the ears on another). The companion's server calls it over HTTP
(engine "http" in its [parts]: hearthside/companion/remote.py); here it runs the same worker the server would run as a child.

    hearthside-part tts --command PYTHON WORKER.py [--listen 127.0.0.1:8401] [--token-file F] [--dir D]
    hearthside-part stt --command SPEECH worker MODEL --device cpu --threads 4 [--model-dir M] [--listen ...] [--token-file F]

It listens on 127.0.0.1 unless told otherwise (put tailscale serve or the like before it, never 0.0.0.0 by default). Every call
needs `Authorization: Bearer <the token in --token-file>` (a file of 600; `hearthside-part token F` writes a new one).

    GET  /v1/health                       {kind, version, running}
    tts: POST /v1/tts/start {settings}    the worker started with these settings (its lock_file kept here): its first line
         POST /v1/tts/load                {ready, load_s, voice_s}
         POST /v1/tts/speak {text, seed, duration_scale?, eq?, num_steps?, reading?, ref?: {name, data (base64)}}
                                          the clip (audio/wav); X-Part: the worker's line (seconds, synth_s)
         POST /v1/tts/character {...}     another character's voice made from its caption
         POST /v1/tts/stop
    stt: POST /v1/stt/transcribe {pcm (base64, 16-bit mono), rate, language, options, prompt?, keywords?, hint_as, pad_s, early}
                                          {text, stt_s, load_s}
         POST /v1/stt/cancel              the early request at work stops (a newer one is here)
         POST /v1/stt/stop"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import queue
import secrets
import signal
import subprocess
import sys
import tempfile
import threading

from . import __version__

LISTEN = "127.0.0.1:8401"


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Lines:
    """A child speaking JSON lines (the voice worker's protocol)."""

    def __init__(self, cmd, cwd, log, env=None):
        self.proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
                                     env=dict(os.environ, **(env or {})), start_new_session=True, bufsize=1)

    def alive(self):
        return self.proc.poll() is None

    def send(self, m):
        self.proc.stdin.write(json.dumps(m, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def read(self, timeout):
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

    def stop(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass


class VoicePart:
    """The voice worker (hearthside/voice_worker/companion_tts.py or another of its protocol), one at a time. The character's
    voice made from its caption is kept in `workdir` under the name the server gave it, so it is made once here too."""

    def __init__(self, command, workdir):
        self.command, self.workdir = list(command), workdir
        self.lock, self.worker, self.n = threading.Lock(), None, 0
        self.log = open(os.path.join(workdir, "tts.log"), "a")

    def _here(self, name):
        return os.path.join(self.workdir, os.path.basename(str(name or "voice.wav")))

    def start(self, settings):
        with self.lock:
            self._stop()
            st = dict(settings, lock_file=self._here(settings.get("lock_file")))
            sf = os.path.join(self.workdir, "tts-settings.json")
            with os.fdopen(os.open(sf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False)
            self.worker = Lines([*self.command, sf], self.workdir, self.log, settings.get("env"))
            first = self.worker.read(120)
            if first is None:
                self._stop()
                raise Refused(502, "the voice worker did not start")
            return first

    def _ask(self, m, timeout):
        if not self.worker or not self.worker.alive():
            raise Refused(409, "the voice worker is not running: start it first")
        self.worker.send(m)
        r = self.worker.read(timeout)
        if r is None:
            self._stop()
            raise Refused(502, "the voice worker did not answer")
        return r

    def load(self):
        with self.lock:
            return self._ask({"cmd": "load"}, 300)

    def character(self, m):
        with self.lock:
            return self._ask({**m, "cmd": "character", "lock_file": self._here(m.get("lock_file"))}, 300)

    def speak(self, m):
        with self.lock:
            self.n += 1
            out = os.path.join(self.workdir, f"clip-{self.n}.wav")
            msg = {k: m[k] for k in ("text", "seed", "duration_scale", "eq", "num_steps", "reading") if k in m}
            msg.update(cmd="speak", out=out)
            if ref := m.get("ref"):
                data = base64.b64decode(ref["data"])
                name = f"ref-{hashlib.sha256(data).hexdigest()[:16]}{os.path.splitext(os.path.basename(ref.get('name') or 'x.wav'))[1][:8]}"
                path = os.path.join(self.workdir, name)
                if not os.path.exists(path):
                    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                        f.write(data)
                msg["ref"] = path
            r = self._ask(msg, 120)
            try:
                if not r.get("ok"):
                    return r, b""
                with open(out, "rb") as f:
                    return r, f.read()
            finally:
                if os.path.exists(out):
                    os.unlink(out)

    def _stop(self):
        w, self.worker = self.worker, None
        if w:
            w.stop()

    def stop(self):
        with self.lock:
            self._stop()

    def running(self):
        return bool(self.worker and self.worker.alive())


class EarsPart:
    """The recognizer (speech.cpp's `speech worker`, or another of its protocol), through the companion's own Stt: the server
    sends what it would have used of its settings with each call."""

    def __init__(self, command, workdir, model_dir=""):
        from .companion.ears import Stt
        self.s = {"stt_language": "", "stt_options": {}, "stt_hint_as": "", "stt_pad_s": 0, "stt_model_dir": model_dir}
        self.stt = Stt(self.s, workdir, cmd=list(command))

    def transcribe(self, b):
        from .companion.config import CompanionError
        self.s.update(stt_language=b.get("language") or "", stt_options=b.get("options") or {}, stt_hint_as=b.get("hint_as") or "")
        try:
            return self.stt.transcribe(base64.b64decode(b.get("pcm") or ""), int(b.get("rate") or 16000), b.get("prompt") or "",
                                       bool(b.get("early")), b.get("keywords") or "", float(b.get("pad_s") or 0))
        except CompanionError as e:
            raise Refused(e.status if e.code != "stt_replaced" else 409, e.code + ": " + str(e)) from None

    def cancel(self):
        self.stt.drop_early()

    def stop(self):
        with self.stt.lock:
            self.stt.stop()

    def running(self):
        return self.stt.alive()


def app_of(kind, part, token):
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse, Response

    app = FastAPI(title=f"hearthside-part ({kind})", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def bearer(request: Request, call_next):
        got = request.headers.get("authorization", "")
        if not (got.startswith("Bearer ") and hmac.compare_digest(got[7:].strip().encode(), token.encode())):
            return JSONResponse({"error": {"code": "unauthorized", "message": "a token is needed"}}, status_code=401)
        try:
            return await call_next(request)
        except Refused as e:
            return JSONResponse({"error": {"code": "refused", "message": str(e)}}, status_code=e.status)

    def run(f, *a):
        try:
            return f(*a)
        except Refused as e:
            return JSONResponse({"error": {"code": "refused", "message": str(e)}}, status_code=e.status)

    @app.get("/v1/health")
    def health():
        return {"kind": kind, "version": __version__, "running": part.running()}

    if kind == "tts":
        @app.post("/v1/tts/start")
        async def start(request: Request):
            return run(part.start, (await request.json()).get("settings") or {})

        @app.post("/v1/tts/load")
        def load():
            return run(part.load)

        @app.post("/v1/tts/character")
        async def character(request: Request):
            return run(part.character, await request.json())

        @app.post("/v1/tts/speak")
        async def speak(request: Request):
            got = run(part.speak, await request.json())
            if isinstance(got, JSONResponse):
                return got
            r, wav = got
            if not r.get("ok"):
                return JSONResponse({"error": {"code": "tts_failed", "message": r.get("error") or "the voice worker failed"}}, status_code=502)
            return Response(wav, media_type="audio/wav", headers={"X-Part": json.dumps({k: v for k, v in r.items() if k != "out"})})
    else:
        @app.post("/v1/stt/transcribe")
        async def transcribe(request: Request):
            return run(part.transcribe, await request.json())

        @app.post("/v1/stt/cancel")
        def cancel():
            part.cancel()
            return {"ok": True}

    @app.post(f"/v1/{kind}/stop")
    def stop():
        part.stop()
        return {"ok": True}

    return app


def read_token(path):
    st = os.stat(path)
    if st.st_mode & 0o077:
        raise SystemExit(f"{path}: the token file is for its owner only (chmod 600)")
    with open(path, encoding="utf-8") as f:
        token = f.read().strip()
    if len(token) < 16:
        raise SystemExit(f"{path}: the token is too short")
    return token


def write_token(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(secrets.token_urlsafe(32) + "\n")
    print(f"{path}: written (600). Give the same file to the server ([parts.<name>] token_file)")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hearthside-part", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="kind", required=True)
    sub.add_parser("token").add_argument("file")
    for kind in ("tts", "stt"):
        p = sub.add_parser(kind)
        p.add_argument("--command", nargs=argparse.REMAINDER, required=True, help="the worker's command (the rest of the line)")
        p.add_argument("--listen", default=LISTEN, help=f"host:port (default {LISTEN}; 0.0.0.0 only if you mean it)")
        p.add_argument("--token-file", default=os.path.expanduser(f"~/.config/hearthside/part-{kind}.token"))
        p.add_argument("--dir", default="", help="where the worker's files stay (default: a new folder of 700 under the temp dir)")
        if kind == "stt":
            p.add_argument("--model-dir", default="")
    a = ap.parse_args(argv)
    if a.kind == "token":
        return write_token(a.file)
    token = read_token(a.token_file)
    workdir = a.dir or tempfile.mkdtemp(prefix=f"hearthside-part-{a.kind}-")
    os.makedirs(workdir, mode=0o700, exist_ok=True)
    part = VoicePart(a.command, workdir) if a.kind == "tts" else EarsPart(a.command, workdir, a.model_dir)
    host, _, port = a.listen.rpartition(":")
    import uvicorn
    print(f"hearthside-part {a.kind} {__version__} on {host}:{port}", file=sys.stderr)
    uvicorn.run(app_of(a.kind, part, token), host=host or "127.0.0.1", port=int(port), log_level="warning", proxy_headers=False)
    part.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
