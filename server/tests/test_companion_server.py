"""The companion as a server on a house of fakes: the nothing gate, a fake head (an OpenAI-
compatible server), a fake voice and fake ears (their workers' lines), the PC app's routes (desk.py) on a web server of
its own over real HTTP. One round: called, woken up, a line heard and answered aloud, back to rest. Nothing of the host.

Run: cd server && ../.venv/bin/python -m unittest discover -s tests -v"""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_house as H  # noqa: E402
from hearthside import companion as C, desk as D  # noqa: E402


class ApiError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


class Server:
    """FastAPI with the desk's routes and the companion's errors, under uvicorn on 127.0.0.1."""

    def __init__(self, desk, auth):
        import uvicorn
        from fastapi import FastAPI
        from fastapi.responses import JSONResponse
        app = FastAPI()

        @app.exception_handler(ApiError)
        async def api_error(request, e):
            return JSONResponse({"error": {"code": e.code, "message": str(e)}}, status_code=e.status)

        @app.exception_handler(C.CompanionError)
        async def companion_error(request, e):
            return JSONResponse({"error": {"code": e.code, "message": str(e)}}, status_code=e.status)

        async def save_recording(request, d):
            os.makedirs(d, mode=0o700, exist_ok=True)
            fd, src = tempfile.mkstemp(dir=d, suffix=".audio")
            with os.fdopen(fd, "wb") as f:
                f.write(await request.body())
            return src
        D.routes(app, auth, lambda: desk, save_recording, ApiError)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        t0 = time.time()
        while not self.server.started and time.time() - t0 < 20:
            time.sleep(0.05)

    def call(self, method, path, body=None, raw=None, token="good"):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/v1/companion/desk{path}", data=data, method=method,
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def first_event(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/v1/companion/desk/events", headers={"Authorization": "Bearer good"})
        with urllib.request.urlopen(req, timeout=30) as r:
            for line in r:
                if line.startswith(b"data: "):
                    return json.loads(line[6:])

    def stop(self):
        D.EXIT.set()
        self.server.should_exit = True
        self.thread.join(timeout=20)
        D.EXIT.clear()


class OneRound(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data, True)
        self.head = H.Head()
        self.addCleanup(self.head.stop)
        # the voice's worker is the house's (places.voice_worker): the fake one, run as a child (the bundled launcher)
        settings = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True}
        self.house = H.house(self.data, settings, head=self.head.url, auth=H.Auth())
        self.log = []
        self.comp = C.Companion(self.house, self.log.append, stt_cmd=H.EARS)
        self.addCleanup(self.comp.stop, "test over")
        self.desk = D.Desk(self.house, self.comp, self.log.append)
        self.server = Server(self.desk, self.house.auth)
        self.addCleanup(self.server.stop)

    def wait(self, state, secs=20):
        t0 = time.time()
        while self.comp.state != state and time.time() - t0 < secs:
            time.sleep(0.05)
        self.assertEqual(self.comp.state, state, self.comp.error)

    def test_called_woken_heard_answered_and_put_down(self):
        s = self.server
        self.assertEqual(s.call("GET", "", token="bad")[0], 401)  # the house's auth says who may
        st, v = s.call("GET", "")
        self.assertEqual((st, v["name"], v["state"]), (200, "ルナ", "stopped"))
        self.assertEqual(s.first_event()["state"], "stopped")
        # a line heard while waiting: the ears (a fake worker) write it, and it is no call
        wav = H.voiced_wav(os.path.join(self.data, "said.wav"))
        with open(wav, "rb") as f:
            st, v = s.call("POST", "/wake", raw=f.read())
        self.assertEqual((st, v), (200, {"wake": False}))
        # called: the nothing gate lets it start at once; the head's model is the head's own (nothing to load)
        st, v = s.call("POST", "/summon", {})
        self.assertEqual((st, v["state"]), (200, "starting"))
        self.wait("ready")
        self.assertIsNone(self.comp.gate.holder())
        self.assertEqual(s.first_event()["state"], "ready")
        # one line heard and answered aloud: the ears, the head, the voice
        heard = self.comp.listen(wav)
        self.assertEqual((heard["action"], heard["text"]), ("send", "こんにちは、16000サンプル。"))
        events = []
        self.comp.turn(heard["text"], events.append, voice=True)
        kinds = [e["type"] for e in events]
        self.assertIn("sentence", kinds)
        self.assertIn("audio", kinds)
        done = [e for e in events if e["type"] == "done"][0]
        self.assertEqual(done["reply"], "".join(H.REPLY))
        asked = [m for m in self.head.chats[0]["messages"] if m["role"] == "user"]
        self.assertIn("こんにちは、16000サンプル。", asked[-1]["content"])  # what was heard went to the head
        audio = [e for e in events if e["type"] == "audio"][0]
        self.assertTrue(os.path.isfile(self.comp.audio_path(audio["url"].split("?")[0].rsplit("/", 1)[-1])))
        self.assertEqual(self.comp.history.state["turns"], 1)
        # nobody listens any more: put down at once, the GPU (of nobody) given back
        st, v = s.call("POST", "/rest", {"now": True})
        self.assertEqual((st, v), (200, {"rested": True}))
        self.wait("stopped")
        self.assertIn("companion stopped (the desk client rests)", self.log)


if __name__ == "__main__":
    unittest.main()
