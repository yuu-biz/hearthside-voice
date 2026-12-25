"""What every implementation of a port of companion_ports.py does (docs/plugins.md 「適合試験」):
mixins for unittest.TestCase. A house runs them against its own parts the way hearthside runs them against the bundled ones and
its fakes (server/tests/test_companion_ports.py):

    class MyGate(GateContract, unittest.TestCase):
        def gate(self):
            return MyHouseGate(...)
"""
import os
import subprocess
import sys
import tempfile
import wave


class GateContract:
    def gate(self):
        raise NotImplementedError

    def test_gate(self):
        g = self.gate()
        self.assertTrue(issubclass(g.Busy, Exception))
        e = g.Busy({"owner": "x", "since": "2026-12-18T10:00:00"})
        self.assertIn("x", str(e))
        self.assertEqual(e.holder["owner"], "x")
        h = g.holder()
        self.assertTrue(h is None or isinstance(h, dict))
        self.assertFalse(g.waiting())  # nobody stands in line here
        self.assertIs(g.ours(None), False)
        self.assertIsInstance(g.who({"owner": "some-job"}), str)
        self.assertTrue(g.who({"owner": "some-job"}))
        b = g.busy()
        self.assertTrue(b is None or isinstance(b, str))
        with g.before_start():
            pass
        self.assertEqual(g.wrap(["worker", "settings.json"], "luna", 0, ()), ["worker", "settings.json"])  # no part on the GPU: as it is
        self.assertEqual(g.wrap(["worker", "settings.json"], "luna", 3600, ("tts", "llm"))[-2:], ["worker", "settings.json"])
        g.factor(True, 1_800_000_000.0)
        g.factor(False)
        self.assertIsInstance(g.running() or [], list)
        g.load("m")
        g.unload("m")
        self.assertIsNone(g.at_work("m"))  # nothing else writes here
        if g.guard is not None:
            self.assertIsInstance(g.guard.someone_waits(), bool)
            self.assertEqual(len(g.guard.can_preempt()), 2)


class PlacesContract:
    def places(self, data):
        raise NotImplementedError

    def test_places(self):
        with tempfile.TemporaryDirectory() as d:
            p = self.places(d)
            self.assertEqual(p.data(), d)
            self.assertTrue(os.path.isdir(os.path.join(p.root, p.profiles)), "the profiles' folder is there")
            s = p.settings("companion")
            self.assertIsInstance(s, dict)
            s["_mark"] = 1  # the settings as written: what is put there is read again (talk_eval sets its own)
            self.assertIs(p.settings("companion").get("_mark"), 1)
            s.pop("_mark")
            self.assertIsInstance(p.settings("desk"), dict)
            self.assertFalse(hasattr(p, "defaults"), "the defaults are the companion's own (companion/defaults.py), not the house's")
            self.assertTrue({"url", "load_timeout_seconds"} <= set(p.llm()))
            self.assertTrue(p.llm()["url"].startswith("http"))
            v = p.voice()
            self.assertIsInstance(v.get("irodori_env", {}), dict)
            self.assertTrue(p.voice_worker() and all(isinstance(x, str) for x in p.voice_worker()))


class VoicesContract:
    def voices(self, d):
        raise NotImplementedError

    def test_voices(self):
        with tempfile.TemporaryDirectory() as d:
            v = self.voices(d)
            for x in v.list(True, latent=True):
                self.assertTrue({"name", "source", "private"} <= set(x), x)
            self.assertEqual([x for x in v.list(False) if x["private"]], [])
            self.assertIsNone(v.info("nobody-here"))
            self.assertFalse(v.path("nobody-here"))
            pt = os.path.join(d, "own.pt")
            open(pt, "wb").close()
            lat = v.latent(pt, {"cfg_guidance_mode": "independent"})
            self.assertEqual(str(lat), pt)
            self.assertEqual(lat.reading, {"cfg_guidance_mode": "independent"})
            self.assertIsInstance(v.key(lat), str)
            self.assertNotEqual(v.key(lat), v.key(v.latent(pt, {})))  # read another way: another clip
            self.assertIsInstance(v.file_key(pt), str)
            self.assertEqual(v.check_eq([]), [])
            self.assertEqual(v.check_eq([{"type": "peak", "freq": 4000, "gain_db": -4}]), [("peak", 4000.0, -4.0, 0.7)])
            for bad in ("x", [{"type": "lowpass", "freq": 1, "gain_db": 0}]):
                with self.assertRaises(ValueError):
                    v.check_eq(bad)
            self.assertEqual(v.check_reading(None), {})
            with self.assertRaises(ValueError):
                v.check_reading({"what": 1})
            a, b, out = (os.path.join(d, n) for n in ("a.wav", "b.wav", "ab.wav"))
            for p, n in ((a, 100), (b, 200)):
                with wave.open(p, "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(48000)
                    w.writeframes(b"\1\0" * n)
            v.join([a, b], out, 250)
            with wave.open(out) as w:
                self.assertEqual(w.getnframes(), 100 + 12000 + 200)  # 250 ms between them


class LauncherContract:
    def launcher(self):
        raise NotImplementedError

    def test_launcher(self):
        la = self.launcher()
        for part in ("voice", "ears"):
            cmd = la.command(part, [sys.executable, "-c", "pass"], label="a test", env={"A": "1"}, memory="1G", cpu_weight=100)
            self.assertEqual(cmd[-3:], [sys.executable, "-c", "pass"])
            p = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
            p.wait()
            la.stop(part, p)  # stopping what has ended already is nothing
            la.stop(part)
