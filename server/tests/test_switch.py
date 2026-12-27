"""Changing the parts while the companion runs (P4b, companion/switch.py), over real HTTP with hearthside-part: the voice moves
to another part from the next reply (a reply at work keeps its own, so nothing is said twice), the new part is ready before the
old one stops, one that cannot be made ready leaves the old one going, one that goes away in use gives its role to the next of
its use, and 30 changes leave no threads or files open behind them. The paths: GET /api/v1/parts, PUT /api/v1/parts/use."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
import test_serve as S  # noqa: E402
from hearthside import companion as C, companion_ports as ports, config_file as F, part_server as P, testing, tokens as T  # noqa: E402

TOKEN = "t-" + "z" * 30


def sentences(d):
    p = os.path.join(d, "msgs.log")
    return len(open(p, encoding="utf-8").read().splitlines()) if os.path.exists(p) else 0


class Switching(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hearthside-switch-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.token_file = os.path.join(self.d, "part.token")
        with os.fdopen(os.open(self.token_file, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
            f.write(TOKEN)
        self.dirs, self.urls, self.stops = {}, {}, {}
        for n in ("a", "b"):
            self.dirs[n] = os.path.join(self.d, n)
            os.makedirs(self.dirs[n])
            part = P.VoicePart(H.VOICE, self.dirs[n])
            self.urls[n], self.stops[n] = S.on_http(P.app_of("tts", part, TOKEN))
            self.addCleanup(self.stops[n])
            self.addCleanup(part.stop)
        self.head = H.Head(reply=["うん、", "いい日だね。"])
        self.addCleanup(self.head.stop)

    def table(self, tts):
        voice = lambda n: {"kind": "tts", "engine": "http", "url": self.urls[n], "token_file": self.token_file}  # noqa: E731
        return ({"head": {"kind": "llm", "engine": "openai", "url": self.head.url, "model": "far"},
                 "a": voice("a"), "b": voice("b"), "dead": {"kind": "tts", "engine": "http", "url": "http://127.0.0.1:1", "token_file": self.token_file},
                 "here": {"kind": "tts", "engine": "worker", "command": list(H.VOICE), "gpu": False},
                 "ears": {"kind": "stt", "engine": "worker"}},
                {"front": ["head"], "tts": tts, "stt": ["ears"], "presets": {"home": {"tts": ["here"]}, "far": {"tts": ["b"]}}})

    def companion(self, tts):
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        places = H.Places(data, {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": False, "tasks": False})
        parts, use = self.table(tts)
        places.sections.update(parts=parts, use=use)
        comp = C.Companion(H.house(data, places=places), lambda *a: None, stt_cmd=H.EARS)
        self.addCleanup(comp.stop, "test over")
        comp.start()
        t0 = time.time()
        while comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(comp.state, "ready", comp.error)
        return comp

    def talk(self, comp):
        events = []
        comp.turn("こんにちは", events.append, voice=True)
        return events

    def test_the_voice_moves_from_the_next_reply_and_the_old_part_stops(self):
        comp = self.companion(["a"])
        self.talk(comp)
        a0 = sentences(self.dirs["a"])
        self.assertGreater(a0, 0)
        comp.turn_lock.acquire()  # a reply at work
        moved = threading.Thread(target=comp.use_parts, kwargs={"use": {"tts": ["b"]}})
        moved.start()
        time.sleep(0.3)
        self.assertEqual(comp.voice.part.name, "a")  # not halfway through a reply
        comp.turn_lock.release()
        moved.join(10)
        self.assertEqual((comp.voice.part.name, comp.parts["tts"].name), ("b", "b"))
        self.assertIn("tts → b", comp.parts_view()["note"])
        self.talk(comp)
        self.assertEqual(sentences(self.dirs["a"]), a0)  # nothing more said by the old one
        self.assertEqual(sentences(self.dirs["b"]), a0)  # the next reply, each sentence once, by the new one
        st, x = S.call(self.urls["a"] + "/v1/health", token=TOKEN)
        self.assertFalse(x["running"])  # the old part's worker was let go
        comp.use_parts(preset="home")
        self.assertEqual(comp.parts["tts"].name, "here")
        self.talk(comp)
        self.assertEqual(sentences(self.dirs["b"]), a0)

    def test_what_cannot_be_is_refused_and_the_old_part_goes_on(self):
        comp = self.companion(["a"])
        for kw in ({"preset": "nope"}, {"use": {"tts": ["ears"]}}, {"use": {"tts": ["nobody"]}}):
            with self.subTest(kw), self.assertRaises(C.CompanionError) as e:
                comp.use_parts(**kw)
            self.assertEqual(e.exception.status, 400)
        with self.assertRaises(C.CompanionError) as e:
            comp.use_parts(use={"tts": ["dead"]})
        self.assertEqual((e.exception.code, e.exception.status), ("part_failed", 409))
        self.assertEqual((comp.parts["tts"].name, comp.voice.part.name), ("a", "a"))
        self.talk(comp)
        self.assertGreater(sentences(self.dirs["a"]), 0)

    def test_a_part_gone_in_use_gives_its_role_to_the_next(self):
        comp = self.companion(["a", "here"])
        self.stops["a"]()  # the machine of a goes away
        events = self.talk(comp)
        self.assertIn("tts_error", str(events))  # that reply's sentences have no voice; the text is still there
        t0 = time.time()
        while not comp.parts_view()["note"] and time.time() - t0 < 10:  # after the reply, in a thread of its own
            time.sleep(0.05)
        self.assertEqual(comp.parts["tts"].name, "here")
        self.assertEqual(comp.parts.down, {"a"})
        self.assertIn("a につながらないので、here に替えました", comp.parts_view()["note"])
        self.assertNotIn("tts_error", str(self.talk(comp)))

    def test_thirty_changes_leave_nothing_open(self):
        comp = self.companion(["a"])
        self.talk(comp)
        threads, fds = threading.active_count(), len(os.listdir("/proc/self/fd"))
        for k in range(30):
            comp.use_parts(use={"tts": ["b" if k % 2 == 0 else "a"]})
        self.talk(comp)
        time.sleep(0.5)
        self.assertLessEqual(threading.active_count(), threads + 3)
        self.assertLessEqual(len(os.listdir("/proc/self/fd")), fds + 6)


class LineGate(ports.NothingGate):
    """A gate with a line (or, guard None, one that only says that someone waits). holds: each time the GPU was asked for."""

    def __init__(self, line=True):
        self.someone, self.holds = False, []
        self.guard = self if line else None

    def someone_waits(self):
        return self.someone

    def view(self):
        return None

    def can_preempt(self):
        return False, None

    def waiting(self):
        return self.someone

    def wrap(self, command, job, wait, parts):
        if parts:
            self.holds.append((wait > 0, parts))
        return list(command)


class SomeoneWaits(unittest.TestCase):
    """Two voices on the server's GPU: moving from one to the other lets the GPU go and stands in line again. Not while a job
    waits for it: that job would go first, and no reply could be made until it ends."""

    def companion(self, gate):
        data = tempfile.mkdtemp(prefix="hearthside-line-")
        self.addCleanup(shutil.rmtree, data, True)
        head = H.Head()
        self.addCleanup(head.stop)
        voice = lambda gpu: {"kind": "tts", "engine": "worker", "command": list(H.VOICE), "gpu": gpu}  # noqa: E731
        places = H.Places(data, {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": False, "tasks": False})
        places.sections.update(parts={"head": {"kind": "llm", "engine": "openai", "url": head.url, "model": "far"}, "a": voice(True), "b": voice(True),
                                      "light": voice(False), "ears": {"kind": "stt", "engine": "worker"}, "ears-2": {"kind": "stt", "engine": "worker"}},
                               use={"front": ["head"], "tts": ["a"], "stt": ["ears"]})
        comp = C.Companion(H.house(data, places=places, gate=gate), lambda *a: None, stt_cmd=H.EARS)
        self.addCleanup(comp.stop, "test over")
        comp.start()
        t0 = time.time()
        while comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(comp.state, "ready", comp.error)
        return comp

    def refused(self, comp, **use):
        with self.assertRaises(C.CompanionError) as e:
            comp.use_parts(use=use)
        self.assertEqual((e.exception.code, e.exception.status), ("part_failed", 409))
        self.assertIn("GPU を待っている仕事", str(e.exception))

    def test_the_voice_stays_while_a_job_waits_and_moves_when_none_does(self):
        for line in (True, False):
            with self.subTest(line=line):
                gate = LineGate(line)
                comp = self.companion(gate)
                was, gate.someone = comp.voice, True
                self.refused(comp, tts=["b"])
                self.assertIs(comp.voice, was)  # never let go
                self.assertEqual((comp.parts["tts"].name, len(gate.holds)), ("a", 1))
                events = []
                comp.turn("こんにちは", events.append, voice=True)
                self.assertIn("audio", {e["type"] for e in events})
                gate.someone = False
                comp.use_parts(use={"tts": ["b"]})
                self.assertEqual((comp.parts["tts"].name, gate.holds[1:]), ("b", [(True, ("tts",))]))

    def test_a_job_that_comes_while_a_reply_is_made(self):
        gate = LineGate()
        comp = self.companion(gate)
        was, model, out = comp.voice, comp.model, []
        comp.turn_lock.acquire()  # a reply at work

        def move():
            try:
                comp.use_parts(use={"tts": ["b"], "stt": ["ears-2"]})
            except C.CompanionError as e:
                out.append(e.code)
        t = threading.Thread(target=move)
        t.start()
        t0 = time.time()
        while comp.parts["stt"].name != "ears-2" and time.time() - t0 < 5:  # asked when nobody waited
            time.sleep(0.02)
        gate.someone = True
        comp.turn_lock.release()
        t.join(10)
        self.assertEqual(out, ["part_failed"])
        self.assertIs(comp.voice, was)
        self.assertIs(comp.model, model)
        self.assertEqual((comp.parts["tts"].name, comp.parts["stt"].name), ("a", "ears"))
        self.assertIn("サンプル", comp.stt.transcribe(b"\0\0" * 16000)["text"])  # the ears are there again

    def test_what_does_not_stand_in_line_again_is_moved(self):
        gate = LineGate()
        comp = self.companion(gate)
        gate.someone = True
        comp.use_parts(use={"tts": ["light"]})  # lets the GPU go, and needs it no more
        self.assertEqual((comp.parts["tts"].name, len(gate.holds)), ("light", 1))


class Paths(unittest.TestCase):
    def test_the_parts_are_read_and_moved_by_the_talking_client(self):
        from hearthside import serve
        d = tempfile.mkdtemp(prefix="hearthside-parts-api-")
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
gpu = true
[parts.cpu-voice]
kind = "tts"
engine = "worker"
gpu = false
[parts.ears]
kind = "stt"
engine = "worker"
[use]
front = ["head"]
tts = ["voice"]
stt = ["ears"]
[use.presets.quiet]
tts = ["cpu-voice"]
"""))
        tokens = T.TokenFile(cfg.tokens)
        t = {r: tokens.add(f"t-{r}", r) for r in T.ROLES}
        server = serve.Server(cfg, logf=lambda m: None)
        url, stop = S.on_http(server.app)
        self.addCleanup(stop)
        st, x = S.call(url + "/api/v1/parts", token=t["client"])
        self.assertEqual((st, x["chosen"]["tts"], x["gpu"], sorted(x["presets"]), x["preset"]), (200, "voice", ["tts", "llm"], ["home", "quiet"], "home"))
        self.assertEqual(S.call(url + "/api/v1/parts", token=t["worker"])[0], 403)  # who carries out errands does not move parts
        self.assertEqual(S.call(url + "/api/v1/parts/use", "PUT", t["client"], {"preset": "nope"})[0], 400)
        st, x = S.call(url + "/api/v1/parts/use", "PUT", t["client"], {"preset": "quiet"})
        self.assertEqual((st, x["chosen"]["tts"], x["gpu"]), (200, "cpu-voice", ["llm"]))
        self.assertEqual(x["preset"], "quiet")
        st, x = S.call(url + "/api/v1/parts/use", "PUT", t["client"], {"preset": "home"})  # back to the house's own [use]
        self.assertEqual((st, x["chosen"]["tts"], x["preset"]), (200, "voice", "home"))
        st, x = S.call(url + "/api/v1/parts/use", "PUT", t["client"], {"use": {"tts": ["cpu-voice"]}})
        self.assertEqual((st, x["preset"]), (200, ""))  # moved one by one: no preset


if __name__ == "__main__":
    unittest.main()
