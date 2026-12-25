"""hearthside's server on fakes, for trying it out and for the through test (docs/testing.md): the nothing
gate, a fake head (an OpenAI-compatible server that streams a fixed reply), a fake voice and fake ears (their workers' lines), and the
PC app's routes (hearthside/desk.py) on a web server of its own over real HTTP. No GPU, no model; it listens on 127.0.0.1 only.

  python server/tests/fake_server.py [--port N]    (N: a free port when left out; stop with Ctrl-C)

The token of every client is a fake word (tests/fake_house.py Auth): "good" for the PC app ("good-private" with private voices),
"good-owner" for the owner's screen, "good-page" and "good-worker"."""
import argparse
import json
import os
import shutil
import signal
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_house as H  # noqa: E402
from hearthside import api as A, companion as C, desk as D, web  # noqa: E402

TOKEN, TOKEN_PRIVATE, TOKEN_OWNER = "good", "good-private", "good-owner"
SETTINGS = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True}


ApiError = web.ApiError


class FakeHearthside:
    """The companion and its desk routes over HTTP, on a house of fakes. `.url` is the address; `.stop()` puts it all away."""

    def __init__(self, port=0, data=None, sections=None):
        import uvicorn
        from fastapi import FastAPI
        self.own_data = data is None
        self.data = data or tempfile.mkdtemp(prefix="hearthside-fake-")
        self.head = H.Head()
        self.log = []
        places = H.Places(self.data, dict(SETTINGS), head=self.head.url)
        places.sections.update(sections or {})  # [parts], [use]: a table of the house's own
        self.house = H.house(self.data, places=places, auth=H.Auth())
        self.comp = C.Companion(self.house, self.log.append, stt_cmd=H.EARS)
        self.desk = D.Desk(self.house, self.comp, self.log.append)
        self.app = app = FastAPI(title="hearthside (fake parts)")

        web.errors(app)

        def save_recording(request, d):
            return web.save_recording(request, d)
        D.routes(app, self.house.auth, lambda: self.desk, save_recording, ApiError)
        A.routes(app, self.house.auth, lambda: self.desk, save_recording, ApiError)
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        t0 = time.time()
        while not self.server.started and time.time() - t0 < 30:
            time.sleep(0.05)
        if not self.server.started:
            self.stop()
            raise RuntimeError("the fake server did not start")
        self.over = threading.Event()  # the fake voice says the words of each timer as it is set (the real one makes them in the background)
        threading.Thread(target=self._say_the_timers, daemon=True).start()
        self.port = self.server.servers[0].sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"

    def _say_the_timers(self):
        while not self.over.wait(0.1):
            for x in self.comp.quick.unspoken():
                p = os.path.join(self.data, f"timer-{x['id']}.wav")
                with open(p, "wb") as f:
                    f.write(H.WAV)
                self.comp.quick.spoken(x["id"], p)

    def make_a_fixed_line(self):
        """A fixed line the voice 'made' (a silent clip, as the fake voice makes them), so that the PC app finds one to ask for."""
        p = self.desk.clips._where(D.LINES["ack"][0], True)
        os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        with open(p, "wb") as f:
            f.write(H.WAV)
        return p

    def stop(self):
        self.over.set()
        D.EXIT.set()
        self.server.should_exit = True
        self.thread.join(timeout=20)
        D.EXIT.clear()
        self.comp.stop("fake server over")
        self.head.stop()
        if self.own_data:
            shutil.rmtree(self.data, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="hearthside on fake parts (127.0.0.1 only)")
    ap.add_argument("--port", type=int, default=0, help="a free port when left out")
    args = ap.parse_args()
    fake = FakeHearthside(args.port)
    done = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: done.set())
    print(json.dumps({"url": fake.url, "token": TOKEN, "note": "fake parts: no GPU, no model; Authorization: Bearer " + TOKEN}), flush=True)
    done.wait()
    fake.stop()


if __name__ == "__main__":
    main()
