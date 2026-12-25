"""The parts at the client (P5a): a client says which of the table's parts at = "client" it runs (POST /api/v1/device/parts)
and does that role itself where such a part comes first in the role's use (at_client); with its own ears it sends the text
of an utterance (POST /api/v1/conversation/heard, /api/v1/device/heard), judged as the audio of /listen and /device/wake is."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_serve as S  # noqa: E402
from hearthside import config_file as F, testing, tokens as T  # noqa: E402
from hearthside.companion.parts import Table  # noqa: E402

SETTINGS = {"model": "m", "rewrite_url": "", "rewrite_timeout_seconds": 30, "tts_worker": [], **{f"stt_{k}": "" for k in ("exe", "model", "device", "threads")}}
PARTS = {"head": {"kind": "llm", "engine": "house"},
         "voice": {"kind": "tts", "engine": "worker"},
         "app-voice": {"kind": "tts", "engine": "http", "at": "client", "url": "http://127.0.0.1:8401"},
         "ears": {"kind": "stt", "engine": "worker"},
         "app-ears": {"kind": "stt", "engine": "http", "at": "client", "url": "http://127.0.0.1:8401"}}


class AtTheClient(unittest.TestCase):
    def table(self, stt, tts=("voice",)):
        return Table(SETTINGS, PARTS, {"front": ["head"], "tts": list(tts), "stt": list(stt)})

    def test_the_client_does_a_role_where_its_part_comes_first(self):
        t = self.table(["app-ears", "ears"], ["app-voice", "voice"])
        self.assertEqual((t["stt"].name, t["tts"].name), ("ears", "voice"))  # the server's own choice stays its own part
        self.assertEqual(t.at_client({"app-ears", "app-voice"}), {"stt": "app-ears", "tts": "app-voice"})
        self.assertEqual(t.at_client({"app-ears"}), {"stt": "app-ears"})
        self.assertEqual(t.at_client(set()), {})  # a client that runs none (a page)
        self.assertEqual(self.table(["ears", "app-ears"]).at_client({"app-ears"}), {})  # the server's part comes first
        self.assertEqual(t.changed(down={"app-ears"}).at_client({"app-ears"}), {})  # taken as down

    def test_a_role_still_needs_a_part_the_server_calls(self):
        with self.assertRaisesRegex(ValueError, "stt"):
            self.table(["app-ears"])
        self.assertEqual(self.table(["ears"]).client_parts(), {"app-ears", "app-voice"})


class Paths(unittest.TestCase):
    def setUp(self):
        from hearthside import serve
        d = tempfile.mkdtemp(prefix="hearthside-client-parts-")
        self.addCleanup(shutil.rmtree, d, True)
        cfg = F.Config(S.write(d, f"""
[server]
data = "home"
profiles = "{S.PROFILES}"
[llm]
url = "http://127.0.0.1:9"
[voice]
worker = ["{{python}}", "{testing.SILENT}"]
[ears]
worker = ["{{python}}", "{testing.EARS}"]
[parts.head]
kind = "llm"
engine = "house"
[parts.voice]
kind = "tts"
engine = "worker"
[parts.ears]
kind = "stt"
engine = "worker"
[parts.app-ears]
kind = "stt"
engine = "http"
at = "client"
url = "http://127.0.0.1:8401"
[use]
front = ["head"]
tts = ["voice"]
stt = ["app-ears", "ears"]
"""))
        tokens = T.TokenFile(cfg.tokens)
        self.t = {r: tokens.add(f"t-{r}", r) for r in T.ROLES}
        self.server = serve.Server(cfg, logf=lambda m: None)
        self.url, stop = S.on_http(self.server.app)
        self.addCleanup(stop)

    def call(self, path, body=None, method="POST", role="client"):
        return S.call(self.url + path, method if body is not None or method != "POST" else "GET", self.t[role], body)

    def test_the_client_says_what_it_runs_and_is_told_what_it_does(self):
        st, x = self.call("/api/v1/parts", method="GET")
        self.assertEqual((st, x["at_client"]), (200, {}))  # it has said nothing yet
        self.assertEqual(self.call("/api/v1/device/parts", {"parts": ["ears"]})[0], 400)  # a part of the server
        self.assertEqual(self.call("/api/v1/device/parts", {"parts": ["nope"]})[0], 400)
        st, x = self.call("/api/v1/device/parts", {"parts": ["app-ears"]})
        self.assertEqual((st, x["parts"], x["at_client"]), (200, ["app-ears"], {"stt": "app-ears"}))
        ears = x["ears"]  # what the ears at the client are given: the character's name and words, as the server's are
        self.assertEqual((ears["rate"], "pcm" in ears), (16000, False))
        self.assertIn("ルナ", ears["prompt"])
        self.assertEqual(self.call("/api/v1/parts", method="GET")[1]["at_client"], {"stt": "app-ears"})
        self.assertEqual(self.call("/api/v1/parts", method="GET", role="page")[1]["at_client"], {})  # another client: its own
        st, x = self.call("/api/v1/parts/use", {"use": {"stt": ["ears"]}}, "PUT")
        self.assertEqual((st, x["at_client"]), (200, {}))  # the server's ears first now
        self.assertEqual(self.call("/api/v1/device/parts", {"parts": []})[1], {"parts": [], "at_client": {}})
        self.assertEqual(self.call("/api/v1/device/parts", {"parts": ["app-ears"]}, role="worker")[0], 403)

    def test_the_text_of_the_clients_ears_is_judged_as_the_audio_is(self):
        st, x = self.call("/api/v1/conversation/heard", {"text": "こんにちは、今日はいい天気だね。", "seconds": 1.8, "level_db": -20})
        self.assertEqual((st, x["action"], x["ok"], x["ending"], x["audio_s"], x["level_db"]), (200, "send", True, "done", 1.8, -20))
        st, x = self.call("/api/v1/conversation/heard", {"text": "こんにちは", "seconds": 1.0, "level_db": -90})
        self.assertEqual((st, x["action"], x["reason"]), (200, "drop", "silent"))  # below stt_silence_db: as the server's ears drop it
        st, x = self.call("/api/v1/conversation/heard", {"text": " ", "seconds": 1.0})
        self.assertEqual((st, x["action"], x["reason"]), (200, "drop", "empty"))
        st, x = self.call("/api/v1/conversation/heard", {"text": "えーと", "seconds": 0.6})
        self.assertEqual((st, x["action"], x["reason"]), (200, "drop", "filler"))
        st, x = self.call("/api/v1/conversation/heard", {"text": "うん", "seconds": 0.5, "playing": True})
        self.assertEqual((st, x["action"], x["intent"]), (200, "continue", "aizuchi"))  # an aizuchi over the reading
        self.assertEqual(self.call("/api/v1/conversation/heard", {"text": "あ", "seconds": 0.1})[0], 400)  # too short
        self.assertEqual(self.call("/api/v1/conversation/heard", {"text": "あ", "seconds": 1}, role="worker")[0], 403)

    def test_a_call_written_by_the_client_wakes_it(self):
        st, x = self.call("/api/v1/device/heard", {"text": "ねえルナ、今日の天気は？", "seconds": 2.0})
        self.assertEqual((st, x["wake"], x["ending"]), (200, True, "done"))
        self.assertIn("天気", x["rest"])
        self.assertEqual(self.call("/api/v1/device/heard", {"text": "今日の天気は？", "seconds": 2.0})[1], {"wake": False})
        self.assertEqual(self.call("/api/v1/device/heard", {"text": "", "seconds": 1.0})[1], {"wake": False})
        st, x = self.call("/api/v1/device/heard", {"text": "明日の予定を教えて", "seconds": 1.5, "called": True})
        self.assertEqual((x["wake"], x["rest"]), (True, "明日の予定を教えて"))  # what followed a call heard before


if __name__ == "__main__":
    unittest.main()
