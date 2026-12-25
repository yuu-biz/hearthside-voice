"""The through test (docs/testing.md): the real server on fake parts (a fake head, voice and ears) and the real client core of the
PC app (clients/desktop/src/core/api.mjs) on a real HTTP line, no GPU. The client calls each path of the contract that this repository
serves; what went over the line is looked at here: every one of those paths (and none outside the contract) was called, and answered 2xx.
A path named in test_contract.PENDING (none now) is left out until it is served here.

Run: cd server && python -m unittest discover -s tests/layers -p 'test_through.py'   (needs node)"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
CLIENT = os.path.join(REPO, "clients", "desktop", "test", "through-client.mjs")
NEAR = os.path.join(REPO, "clients", "desktop", "test", "through-near.mjs")

import fake_house as H  # noqa: E402
import fake_server  # noqa: E402
import test_contract as K  # noqa: E402
import test_serve as S  # noqa: E402
from hearthside import part_server as P  # noqa: E402


def template(path):
    """/api/v1/timers/{tid}/audio -> a regular expression for the paths a client really calls."""
    return re.compile("^" + re.sub(r"\\\{\w+\\\}", r"[^/]+", re.escape(path)) + "$")


@unittest.skipUnless(shutil.which("node"), "node is needed for the client's core")
class Through(unittest.TestCase):
    def test_the_client_calls_each_path_the_server_serves(self):
        data = tempfile.mkdtemp(prefix="hearthside-through-")
        self.addCleanup(shutil.rmtree, data, True)
        wav = H.voiced_wav(os.path.join(data, "said.wav"))
        fake = fake_server.FakeHearthside(data=os.path.join(data, "home"))
        self.addCleanup(fake.stop)
        fake.make_a_fixed_line()
        fake.comp.history.add_turn("おはよう", "おはよう。", {})  # something to put aside and bring back (memory.clear, memory.restore)
        fake.comp.errands._add({"text": "下書きを作る", "heard": "下書きを作って"})  # an errand for the worker's paths (errands.*)
        r = subprocess.run(["node", CLIENT, fake.url, wav], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        calls = json.loads(r.stdout.strip().splitlines()[-1])
        contract = K.load()
        served = [x for x in contract["routes"] if x["id"] not in K.PENDING]
        self.assertTrue(served)
        for x in served:
            with self.subTest(x["id"]):
                rx = template(x["path"])
                hits = [c for c in calls if c["method"] == x["method"] and rx.match(c["path"])]
                self.assertTrue(hits, "the client did not call it")
                self.assertTrue(all(200 <= c["status"] < 300 for c in hits), hits)
        # nothing outside the contract was called
        known = [(x["method"], template(x["path"])) for x in contract["routes"]]
        for c in calls:
            with self.subTest(f"{c['method']} {c['path']}"):
                self.assertTrue(any(m == c["method"] and rx.match(c["path"]) for m, rx in known), "the client called a path that is not in the contract")


    def test_the_pc_hears_with_its_own_ears(self):
        """P5a/P5b: the server's table has ears at the client; the PC app's core runs a real hearthside-part stt as this PC's ears:
        the server gets the text (/device/heard, /conversation/heard), never the audio, until those ears cannot be reached."""
        data = tempfile.mkdtemp(prefix="hearthside-through-near-")
        self.addCleanup(shutil.rmtree, data, True)
        wav = H.voiced_wav(os.path.join(data, "said.wav"))
        os.makedirs(os.path.join(data, "part"))
        ears = P.EarsPart(H.EARS, os.path.join(data, "part"))
        self.addCleanup(ears.stop)
        token = "p-" + "q" * 30
        part_url, stop = S.on_http(P.app_of("stt", ears, token))
        self.addCleanup(stop)
        fake = fake_server.FakeHearthside(data=os.path.join(data, "home"), sections={
            "parts": {"head": {"kind": "llm", "engine": "house"}, "voice": {"kind": "tts", "engine": "worker"},
                      "ears": {"kind": "stt", "engine": "worker"}, "app-ears": {"kind": "stt", "engine": "http", "at": "client", "url": "http://127.0.0.1:8401"}},
            "use": {"front": ["head"], "tts": ["voice"], "stt": ["app-ears", "ears"]}})
        self.addCleanup(fake.stop)
        r = subprocess.run(["node", NEAR, fake.url, part_url, token, wav], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        said = [(c["to"], c["method"], c["path"], c["status"]) for c in out["calls"]]
        self.assertEqual(said[:5], [("server", "POST", "/api/v1/device/parts", 200),
                                    ("part", "POST", "/v1/stt/transcribe", 200), ("server", "POST", "/api/v1/device/heard", 200),
                                    ("part", "POST", "/v1/stt/transcribe", 200), ("server", "POST", "/api/v1/conversation/heard", 200)])
        self.assertEqual(out["woke"], {"wake": False})
        self.assertIn("こんにちは", out["heard"])
        # the ears that cannot be reached: the server is told this PC runs none, and its own ears hear the audio
        self.assertIn(("server", "POST", "/api/v1/conversation/listen", 200), said[5:])
        self.assertIn("こんにちは", out["back"])


if __name__ == "__main__":
    unittest.main()
