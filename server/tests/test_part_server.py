"""The voice and the ears on a machine of their own (P4, configuration b): hearthside-part (part_server.py) runs the worker and
answers over real HTTP with a token; the companion's parts of engine "http" (companion/remote.py) call it. With the head
elsewhere too, the server takes no GPU; with the house's head, a holder stands in the gate's line for it alone."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
import test_serve as S  # noqa: E402
import hearthside  # noqa: E402
from hearthside import companion as C, part_server as P  # noqa: E402
from test_parts import RecordingGate  # noqa: E402

TOKEN = "t-" + "x" * 30


class Parts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="hearthside-part-")
        cls.addClassCleanup(shutil.rmtree, cls.d, True)
        cls.token_file = os.path.join(cls.d, "part.token")
        with os.fdopen(os.open(cls.token_file, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
            f.write(TOKEN + "\n")
        cls.tts_dir, cls.stt_dir = (os.path.join(cls.d, n) for n in ("tts", "stt"))
        os.makedirs(cls.tts_dir), os.makedirs(cls.stt_dir)
        cls.voice = P.VoicePart(H.VOICE, cls.tts_dir)
        cls.ears = P.EarsPart(H.EARS, cls.stt_dir)
        cls.tts_url, stop = S.on_http(P.app_of("tts", cls.voice, TOKEN))
        cls.addClassCleanup(stop)
        cls.stt_url, stop = S.on_http(P.app_of("stt", cls.ears, TOKEN))
        cls.addClassCleanup(stop)
        cls.addClassCleanup(cls.voice.stop)
        cls.addClassCleanup(cls.ears.stop)

    def parts(self, head_url=None):
        far = {"kind": "llm", "engine": "openai", "url": head_url, "model": "far"} if head_url else {"kind": "llm", "engine": "house"}
        return ({"head": far,
                 "far-voice": {"kind": "tts", "engine": "http", "url": self.tts_url, "token_file": self.token_file},
                 "far-ears": {"kind": "stt", "engine": "http", "url": self.stt_url, "token_file": self.token_file}},
                {"front": ["head"], "tts": ["far-voice"], "stt": ["far-ears"]})

    def companion(self, parts, use):
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": False, "tasks": False}
        places = H.Places(data, s)
        places.sections.update(parts=parts, use=use)
        self.gate = RecordingGate()
        comp = C.Companion(H.house(data, places=places, gate=self.gate), lambda *a: None)
        self.addCleanup(comp.stop, "test over")
        return comp

    def ready(self, comp):
        comp.start()
        t0 = time.time()
        while comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(comp.state, "ready", comp.error)

    def test_the_part_answers_only_with_its_token(self):
        for url in (self.tts_url, self.stt_url):
            self.assertEqual(S.call(url + "/v1/health")[0], 401)
            self.assertEqual(S.call(url + "/v1/health", token="wrong-" + "y" * 30)[0], 401)
            st, x = S.call(url + "/v1/health", token=TOKEN)
            self.assertEqual((st, x["version"]), (200, hearthside.__version__))
        self.assertEqual(S.call(self.tts_url + "/v1/stt/transcribe", "POST", TOKEN, {})[0], 404)  # a voice part has no ears

    def test_with_everything_elsewhere_the_server_takes_no_gpu_and_talks(self):
        head = H.Head(reply=["うん、", "いい日だね。"])
        self.addCleanup(head.stop)
        comp = self.companion(*self.parts(head.url))
        self.ready(comp)
        self.assertEqual((self.gate.wrapped, self.gate.loaded), ([], []))
        self.assertTrue(self.voice.running())
        events = []
        comp.turn("こんにちは", events.append, voice=True)
        self.assertIn("いい日だね", str(events))
        with open(os.path.join(self.tts_dir, "msgs.log"), encoding="utf-8") as f:
            self.assertTrue(f.read().strip())  # the part's worker read the sentences
        clips = [n for n in os.listdir(comp.history.dir) if n.endswith(".wav") and not n.startswith("voice-")]
        self.assertTrue(clips or "audio" in str(events), os.listdir(comp.history.dir))
        self.assertEqual([n for n in os.listdir(self.tts_dir) if n.startswith("clip-")], [])  # the part keeps no clips
        got = comp.stt.transcribe(b"\x01\x00" * 16000, pad_s=0)  # 1 s at 16 kHz: the fake ears count the samples
        self.assertEqual(got["text"], "こんにちは、16000サンプル。")
        comp.stop("test over")
        self.assertFalse(self.voice.running())  # the part's worker was let go with the session

    def test_with_the_houses_head_a_holder_takes_the_gpu_for_it_alone(self):
        comp = self.companion(*self.parts())
        self.ready(comp)
        self.assertEqual(self.gate.wrapped, [("llm",)])  # not the voice's: it is elsewhere
        self.assertEqual(self.gate.loaded, [C.DEFAULTS["model"]])
        holder = comp.voice.holder
        self.assertIsNotNone(holder)
        self.assertIsNone(holder.poll())
        comp.stop("test over")
        self.assertIsNotNone(holder.poll())  # the GPU let go


class TokenFile(unittest.TestCase):
    def test_a_token_is_written_for_its_owner_only_and_read_back(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        f = os.path.join(d, "t")
        P.write_token(f)
        self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)
        self.assertGreater(len(P.read_token(f)), 30)
        os.chmod(f, 0o644)
        with self.assertRaises(SystemExit):
            P.read_token(f)


if __name__ == "__main__":
    unittest.main()
