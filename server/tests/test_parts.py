"""The parts table (P3, hearthside/companion/parts.py): read from [parts]/[use], or made from the settings of a house without them
(the same settings, so the same run), the first part of each role that runs here chosen, and the GPU taken only for the server's
parts with gpu = true: with the head and the voice elsewhere, the companion starts, talks one turn and never asks the gate."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C, companion_ports as ports  # noqa: E402
from hearthside.companion.parts import Table, from_settings  # noqa: E402


class RecordingGate(ports.NothingGate):
    def __init__(self):
        self.wrapped, self.loaded = [], []

    def wrap(self, command, job, wait, parts):
        self.wrapped.append(tuple(parts))
        return list(command)

    def load(self, model):
        self.loaded.append(model)


def settings(**more):
    return {**C.DEFAULTS, **more}


class Reading(unittest.TestCase):
    def test_a_house_without_parts_runs_as_its_settings_say(self):
        for more in ({}, {"rewrite_url": "http://127.0.0.1:8181", "tts_worker": ["/x/python", "tts.py"]}):
            s = settings(**more)
            t = Table(s)
            self.assertFalse(t.written)
            self.assertEqual(t.overlay(s), s)  # nothing of the settings changes
            self.assertEqual((t["front"].name, t["tts"].name, t["stt"].name), ("head", "voice", "ears"))
            self.assertEqual(t["back"].name, "back" if more else "head")
            self.assertEqual(t.gpu_parts(), ("tts", "llm"))  # as before: the voice worker holds the GPU for both
            self.assertEqual(t.gpu_parts(with_llm=False), ("tts",))
            self.assertTrue(t.head_loads())
        self.assertEqual(from_settings(settings())[0]["head"].model, C.DEFAULTS["model"])

    def test_the_parts_a_house_writes(self):
        parts = {"far-head": {"kind": "llm", "engine": "openai", "url": "http://127.0.0.1:8181/", "model": "m", "timeout": 20},
                 "home-head": {"kind": "llm", "engine": "house", "model": "gemma"},
                 "cpu-voice": {"kind": "tts", "engine": "worker", "command": ["/x/python", "tts.py"], "gpu": False},
                 "other-ears": {"kind": "stt", "engine": "grpc", "url": "http://192.0.2.5:8401"},
                 "pc-ears": {"kind": "stt", "engine": "http", "at": "client", "url": "http://127.0.0.1:8401"},
                 "ears": {"kind": "stt", "engine": "worker", "threads": 2}}
        use = {"front": ["far-head", "home-head"], "back": ["home-head"], "tts": ["cpu-voice"], "stt": ["pc-ears", "other-ears", "ears"]}
        t = Table(settings(), parts, use)
        self.assertTrue(t.written)
        self.assertEqual({r: p.name for r, p in t.chosen.items()}, {"front": "far-head", "back": "home-head", "tts": "cpu-voice", "stt": "ears"})
        self.assertEqual(t.gpu_parts(), ())  # the head is elsewhere, the voice on the CPU: the GPU is not taken
        self.assertFalse(t.head_loads())
        self.assertTrue(t.parts["home-head"].gpu)  # a head of the house's gate takes the GPU unless it says not
        self.assertFalse(t.parts["pc-ears"].gpu)
        o = t.overlay(settings())
        self.assertEqual((o["model"], o["rewrite_url"], o["tts_worker"], o["stt_threads"]), ("m", "", ["/x/python", "tts.py"], 2))
        self.assertEqual(t.parts["far-head"].url, "http://127.0.0.1:8181")
        v = t.view()
        self.assertEqual(v["chosen"]["stt"], "ears")
        self.assertNotIn("command", str(v))  # a screen sees no commands
        self.assertEqual(Table(settings(), {"h": {"kind": "llm", "engine": "house"}, "v": {"kind": "tts", "engine": "worker"},
                                            "e": {"kind": "stt", "engine": "worker"}}, {"front": ["h"], "tts": ["v"], "stt": ["e"]})["back"].name, "h")

    def test_what_is_wrong_is_said(self):
        ok = {"h": {"kind": "llm", "engine": "house"}, "v": {"kind": "tts", "engine": "worker"}, "e": {"kind": "stt", "engine": "worker"}}
        use = {"front": ["h"], "tts": ["v"], "stt": ["e"]}
        for parts, u, word in (({**ok, "x": {"kind": "image", "engine": "worker"}}, use, "kind"),
                               ({**ok, "x": {"kind": "llm", "engine": "house", "port": 1}}, use, "unknown keys"),
                               ({**ok, "x": {"kind": "llm", "engine": "openai"}}, use, "needs a url"),
                               ({**ok, "x": {"kind": "llm", "engine": "house", "at": "phone"}}, use, "server or client"),
                               ({**ok, "x": {"kind": "tts", "engine": "worker", "gpu": "yes"}}, use, "true or false"),
                               (ok, {**use, "tts": ["nobody"]}, "no part named"),
                               (ok, {**use, "tts": ["e"]}, "not tts"),
                               ({**ok, "far": {"kind": "tts", "engine": "http"}}, use, "needs a url"),
                               ({**ok, "pc": {"kind": "tts", "engine": "http", "at": "client", "url": "http://127.0.0.1:1"}}, {**use, "tts": ["pc"]}, "calls"),
                               ({**ok, "x": {"kind": "stt", "engine": "grpc", "url": "http://192.0.2.5:1"}}, {**use, "stt": ["x"]}, "calls")):
            with self.subTest(word):
                with self.assertRaises(ValueError) as e:
                    Table(settings(), parts, u)
                self.assertIn(word, str(e.exception))


class Running(unittest.TestCase):
    def companion(self, parts=None, use=None):
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": False, "tasks": False}
        places = H.Places(data, s, head="http://127.0.0.1:9")  # the house's own head is out of reach
        if parts:
            places.sections.update(parts=parts, use=use)
        self.gate = RecordingGate()
        comp = C.Companion(H.house(data, places=places, gate=self.gate), lambda *a: None, stt_cmd=H.EARS)  # the voice through the gate's door
        self.addCleanup(comp.stop, "test over")
        return comp

    def start(self, comp):
        comp.start()
        t0 = time.time()
        while comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(comp.state, "ready", comp.error)

    def test_as_before_the_voice_holds_the_gpu_and_the_head_is_loaded(self):
        comp = self.companion()
        self.start(comp)
        self.assertEqual(self.gate.wrapped, [("tts", "llm")])
        self.assertEqual(self.gate.loaded, [C.DEFAULTS["model"]])

    def test_with_the_head_and_the_voice_elsewhere_the_gpu_is_not_asked_for(self):
        head = H.Head(reply=["うん、", "いい日だね。"])  # the head at a place of its own
        self.addCleanup(head.stop)
        parts = {"far-head": {"kind": "llm", "engine": "openai", "url": head.url, "model": "far"},
                 "cpu-voice": {"kind": "tts", "engine": "worker", "command": list(H.VOICE), "gpu": False},
                 "ears": {"kind": "stt", "engine": "worker"}}
        comp = self.companion(parts, {"front": ["far-head"], "tts": ["cpu-voice"], "stt": ["ears"]})
        self.assertEqual(comp.s["model"], "far")
        self.start(comp)
        self.assertEqual((self.gate.wrapped, self.gate.loaded), ([], []))  # never in the GPU's line, nothing loaded
        events = []
        comp.turn("こんにちは", events.append, voice=False)
        sent = [b for b in head.chats if b.get("stream")]
        self.assertTrue(sent)
        self.assertEqual(sent[-1]["model"], "far")  # the far head was asked, by its own model's name
        self.assertIn("いい日だね", str(events))


if __name__ == "__main__":
    unittest.main()
