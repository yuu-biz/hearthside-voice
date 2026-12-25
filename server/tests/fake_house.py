"""A house of fakes for the companion's own tests (hearthside/companion_ports.py): places in a folder of the test's, the
nothing gate, workers as children, no reference voices, and a fake head (an OpenAI-compatible server that streams a
fixed reply). Nothing of the host is read: these tests run with the host's modules out of reach (test_companion_ports)."""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from hearthside import companion_ports as ports, testing  # noqa: E402

REPO = os.path.dirname(os.path.dirname(HERE))  # the profiles of the tests are read as they are (data, not code)
PROFILES = os.path.join("server", "tests", "fixtures", "profiles")  # made-up characters: luna and mio
VOICE = [sys.executable, testing.SILENT]  # the voice worker's lines, silent clips
EARS = [sys.executable, testing.EARS]  # the recognizer's lines: 「こんにちは、<n>サンプル。」
REPLY = ["こんにちは。", "今日も", "いい日だね。"]
WAV = testing.WAV


class Places:
    def __init__(self, data, settings=None, desk=None, head="http://127.0.0.1:9", root=REPO, profiles=PROFILES):
        self.root, self.profiles, self._data = root, profiles, data
        self.sections = {"companion": {"profile": "luna", **(settings or {})}, "desk": dict(desk or {})}  # the tests' made-up luna (the default id is luna too: the bundled one)
        self.head = head

    def data(self):
        return self._data

    def settings(self, section):
        return self.sections.setdefault(section, {})

    def llm(self):
        return {"url": self.head, "load_timeout_seconds": 10}

    def voice(self):
        return {"irodori_repo": "", "irodori_checkpoint": "", "irodori_env": {}}

    def voice_worker(self):
        return list(VOICE)


class Auth:
    """Fake words for tokens (Authorization: Bearer <word>), each a client of its own:
    good: the PC app (scope companion); good-private: the same with private voices; good-owner: the owner's own screen (every
    scope, private voices); good-page: a page with a token of its own (generate, private voices); good-worker: who carries the
    errands out (tasks); good-answers: the owner's own PC app, its token marked to answer what an errand asks (companion,
    answers)."""
    CLIENTS = {"good": ("pc", {"companion"}, False, False), "good-private": ("pc", {"companion"}, True, False),
               "good-owner": ("owner", {"generate", "companion", "tasks"}, True, True), "good-page": ("page", {"generate"}, True, False),
               "good-worker": ("worker", {"tasks"}, False, False), "good-answers": ("pc-mine", {"companion", "answers"}, False, False)}

    def __init__(self):
        from fastapi import Header, HTTPException

        def who(authorization):
            token = authorization.removeprefix("Bearer ")
            if token not in self.CLIENTS:
                raise HTTPException(401, "who are you")
            name, scopes, private, owner = self.CLIENTS[token]
            return type("Client", (), {"name": name, "private_voices": private, "scopes": set(scopes), "owner": owner})()

        def client(authorization: str = Header("")):
            c = who(authorization)
            if not c.scopes & {"companion"}:
                raise HTTPException(403, "not for this client")
            return c

        def need(*scopes):
            def dep(authorization: str = Header("")):
                c = who(authorization)
                if not c.scopes & set(scopes):
                    raise HTTPException(403, f"needs scope {' or '.join(scopes)}")
                return c
            dep.scopes = scopes
            return dep
        self.client, self.need = client, need
        self.owner = lambda c: bool(getattr(c, "owner", False))  # "good-owner": the owner's own screen


def house(data, settings=None, **ports_):
    """A House on fakes: what is not given is the bundled one (nothing gate, children, no voices)."""
    places = ports_.pop("places", None) or Places(data, settings, head=ports_.pop("head", "http://127.0.0.1:9"))
    return ports.House(places, **ports_)


# ---------- the head ----------

class _Head(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.server.head.calls.append(("GET", self.path))
        self.send(404, {})

    def do_POST(self):
        head = self.server.head
        body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
        head.calls.append(("POST", self.path))
        if self.path != "/v1/chat/completions":
            return self.send(404, {})  # llama-server's own endpoints (/upstream/...): this head has none
        head.chats.append(body)
        if head.back is not None and "の裏方" in body["messages"][0]["content"]:  # the back stage of an errand (rewrite)
            import time
            time.sleep(head.back_delay)
            chunks = [{"choices": [{"delta": {"content": head.back}}]}, {"choices": [], "timings": {"predicted_n": 7}}]
            data = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + "data: [DONE]\n\n"
            return self.send(200, data.encode(), "text/event-stream")
        if "あなたは会話の記録係です" in body["messages"][0]["content"]:  # a summary (streamed: a turn may stop it)
            head.summaries += 1
            pieces = [head.once[i:i + 3] for i in range(0, len(head.once), 3)] if body.get("stream") else []
            if not pieces:
                return self.send(200, {"choices": [{"message": {"content": head.once}}], "usage": {"prompt_tokens": 10, "completion_tokens": 2}})
            lines = [f"data: {json.dumps(c, ensure_ascii=False)}\n\n".encode() for c in [{"choices": [{"delta": {"content": x}}]} for x in pieces]
                     + [{"choices": [{"delta": {}, "finish_reason": "stop"}], "timings": {"predicted_n": len(pieces)}}]] + [b"data: [DONE]\n\n"]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(sum(map(len, lines))))
            self.end_headers()
            import time
            try:
                for x in lines:
                    self.wfile.write(x)
                    self.wfile.flush()
                    time.sleep(head.summary_delay)
            except OSError:  # the companion stopped reading it
                pass
            return None
        if body.get("stream") is False:  # the intent of a short line
            return self.send(200, {"choices": [{"message": {"content": head.once}}], "usage": {"prompt_tokens": 10, "completion_tokens": 2}})
        last = body["messages"][-1]  # an assistant message at the end: go on from there, as llama-server does
        pieces, said = [], last["content"] if last["role"] == "assistant" else ""
        for x in head.reply:
            k = min(len(x), len(said))
            said = said[k:]
            pieces += [x[k:]] if x[k:] else []
        per = {"prompt_n": 20, "cache_n": 80, "prompt_ms": 15.0, "predicted_ms": 5.0} if body.get("timings_per_token") else None
        chunks = [{"choices": [{"delta": {"content": x}}], **({"timings": per} if per else {})} for x in pieces]
        chunks.append({"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": len(head.reply)},
                       "timings": {"predicted_per_second": 50.0, "predicted_n": len(head.reply), "prompt_n": 100}})
        data = "".join(f"data: {json.dumps(c, ensure_ascii=False)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        self.send(200, data.encode(), "text/event-stream")


class Head:
    """An OpenAI-compatible /v1/chat/completions on 127.0.0.1 that streams `reply` (and answers `once` when not streamed)."""

    def __init__(self, reply=None, once="- 作りものの要約", back=None, back_delay=0.0, summary_delay=0.0):
        """back: the answer to the back stage of an errand (streamed after back_delay seconds); None: as any other request.
        once: the summary (streamed in pieces of 3 characters, summary_delay seconds apart) and the answer to what is not streamed."""
        self.reply, self.once, self.calls, self.chats = list(reply or REPLY), once, [], []
        self.summary_delay, self.summaries = summary_delay, 0
        self.back, self.back_delay = back, back_delay
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Head)
        self.httpd.head = self
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def voiced_wav(path, seconds=1.0, hz=140):
    """16 kHz mono speech-like sound (a buzz with its harmonics, as a vowel has): voiced.py takes it for a voice."""
    import array
    import math
    import wave
    n = int(16000 * seconds)
    a = array.array("h", [int(6000 * sum(math.sin(2 * math.pi * hz * k * i / 16000) / k for k in range(1, 6))) for i in range(n)])
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(a.tobytes())
    return path


