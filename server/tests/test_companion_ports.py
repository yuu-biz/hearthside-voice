"""The companion's ports (hearthside/companion_ports.py; docs/plugins.md 「適合試験」): what every
implementation of a port must do (hearthside/testing/contracts.py, which a house runs on its own parts too), run against the
bundled ones and the fakes here; the worker lines the voice and the ears speak; and the companion's own tests with a host's
modules out of reach.

Run: cd server && ../.venv/bin/python -m unittest discover -s tests -v"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_house as H  # noqa: E402
from hearthside import companion_ports as ports  # noqa: E402
from hearthside.testing.contracts import GateContract, LauncherContract, PlacesContract, VoicesContract  # noqa: E402

# the companion's own tests: they read nothing of a host (the one it was split from: its package app, its tests)
OWN_TESTS = ("test_companion_core", "test_companion_ports", "test_companion_server", "test_companion_settings", "test_companion_tts",
             "test_errand_rules", "test_errands", "test_quick", "test_switching_core", "test_voiced")


class Bundled(GateContract, LauncherContract, VoicesContract, unittest.TestCase):
    gate = staticmethod(ports.NothingGate)
    launcher = staticmethod(ports.Children)

    def voices(self, d):
        return ports.NoVoices()

    def test_the_house_takes_what_is_bundled_for_what_is_not_given(self):
        h = ports.House(H.Places("/d"))
        self.assertIsInstance(h.gate, ports.NothingGate)
        self.assertIsInstance(h.launcher, ports.Children)
        self.assertIsInstance(h.voices, ports.NoVoices)
        self.assertIsNone(h.status)
        self.assertIsNone(h.auth)
        self.assertEqual(ports.House(H.Places("/d"), measure=len).measure("ab"), 2)  # what one part needs (talk_eval)
        self.assertEqual(ports.PORTS, ("places", "gate", "voices", "launcher", "status", "auth"))

    def test_children_are_stopped_by_a_signal(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
        ports.Children().stop("voice", p)
        self.assertNotEqual(p.wait(timeout=10), 0)


class FakePlaces(PlacesContract, unittest.TestCase):
    def places(self, data):
        return H.Places(data)


# ---------- the lines the workers speak ----------

class WorkerLines(unittest.TestCase):
    """What the voice's and the ears' workers say on stdout for what they read on stdin (docs/plugins.md):
    the fakes here keep to it, as every worker must."""

    def run_worker(self, cmd, lines, env=None):
        r = subprocess.run(cmd, input="".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), capture_output=True,
                           text=True, timeout=30, env={**os.environ, **(env or {})})
        return [json.loads(x) for x in r.stdout.splitlines()]

    def test_the_voice(self):
        with tempfile.TemporaryDirectory() as d:
            sf = os.path.join(d, "tts-settings.json")
            with open(sf, "w") as f:
                json.dump({"voice_caption": "落ち着いた声", "seed": 1}, f)
            out = os.path.join(d, "x-0.wav")
            got = self.run_worker([*H.VOICE, sf], [{"cmd": "load"}, {"cmd": "speak", "text": "こんにちは。", "out": out, "seed": 1},
                                                   {"cmd": "speak", "text": "失敗する文。", "out": out + "2", "seed": 2}])
            self.assertTrue(got[0].get("holding"))  # holds the GPU: the gate let it in
            self.assertTrue(got[1].get("ready"))
            self.assertEqual((got[2]["ok"], got[2]["out"]), (True, out))
            self.assertTrue(os.path.getsize(out) > 44)
            self.assertEqual(got[3]["ok"], False)
            self.assertTrue(got[3]["error"])

    def test_the_ears(self):
        import base64
        pcm = b"\0\0" * 16000
        got = self.run_worker(H.EARS, [{"type": "chunk", "id": "l1", "seq": 0, "pcm": base64.b64encode(pcm).decode()},
                                       {"type": "transcribe", "id": "l1", "sample_rate": 16000, "language": "ja"},
                                       {"type": "transcribe", "id": "l2", "sample_rate": 16000, "language": "en"}])
        self.assertEqual(got[0]["type"], "ready")
        end = [x for x in got if x.get("id") == "l1" and x["type"] == "end"]
        self.assertEqual(end[0]["text"], "こんにちは、16000サンプル。")
        self.assertEqual([x["type"] for x in got if x.get("id") == "l2"], ["error"])


# ---------- nothing of the host ----------

BLOCK = r"""
import importlib.abc, sys
class Away(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in ("app", "test_api", "test_companion", "test_desk"):
            raise ImportError(f"{name} is the host's: the companion's own tests do not read it")
        return None
sys.meta_path.insert(0, Away())
import unittest
sys.argv = ["unittest", *sys.argv[1:]]
unittest.main(module=None)
"""


class WithoutThePortal(unittest.TestCase):
    def test_the_companions_own_tests_pass_with_the_host_out_of_reach(self):
        """Every import of the host's package (app) fails; the companion's own tests pass all the same."""
        if os.environ.get("COMPANION_ALONE"):
            self.skipTest("this is the run without the host")
        r = subprocess.run([sys.executable, "-c", BLOCK, *OWN_TESTS], cwd=HERE, capture_output=True, text=True, timeout=600,
                           env={**os.environ, "COMPANION_ALONE": "1", "PYTHONPATH": HERE + os.pathsep + os.path.dirname(HERE)})
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        self.assertRegex(r.stderr, r"Ran [0-9]{2,} tests")
        self.assertNotIn("is the host's", r.stderr)


if __name__ == "__main__":
    unittest.main()
