"""A light voice of a character (companion/light.py, [companion] light_voices): in the list only when its files are there and only for its
character, chosen and left without the usual voice stopping, and the usual voice's clip instead of silence when it fails. The worker
here is a stand-in with the same lines; the real one's own code (companion_tts_chibi.py) runs over a stand-in of chibi-tts."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C, voice_worker  # noqa: E402
from hearthside.companion.light import read_lights, ref_key  # noqa: E402

WORKER = '''import json, os, sys, time
v = json.load(open(sys.argv[1], encoding="utf-8")); d = v["model"]
say = lambda x: print(json.dumps(x), flush=True)
def log(x):
    with open(os.path.join(d, "said.log"), "a", encoding="utf-8") as f: f.write(json.dumps(x, ensure_ascii=False) + "\\n")
say({"holding": True})
sys.stdin.readline()
if os.path.exists(os.path.join(d, "broken")): sys.exit(1)
log({"loaded": os.getpid()})
say({"ready": True, "load_s": 0.1, "voice_s": None, "device": "cpu"})
for line in sys.stdin:
    m = json.loads(line)
    log(m)
    if os.path.exists(os.path.join(d, "refuse")): say({"ok": False, "error": "no"}); continue
    if os.path.exists(os.path.join(d, "die")): sys.exit(1)
    open(m["out"], "wb").write(open(os.path.join(d, "clip.wav"), "rb").read())
    say({"ok": True, "out": m["out"], "seconds": 0.5, "synth_s": 0.01})
'''


def alive(pid):
    try:
        os.kill(pid, 0)
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except ProcessLookupError:
        return False
    except OSError:  # no /proc here: it answers, so it is there
        return True


class LightVoice(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hearthside-light-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.model, self.yomi = os.path.join(self.d, "model"), os.path.join(self.d, "yomi")
        for p in (self.model, self.yomi):
            os.makedirs(p)
            for f in ("model.safetensors", "config.json"):
                open(os.path.join(p, f), "w").close()
        with wave.open(os.path.join(self.model, "clip.wav"), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
            w.writeframes(b"\0\0" * 12000)
        self.worker = os.path.join(self.d, "worker.py")
        with open(self.worker, "w", encoding="utf-8") as f:
            f.write(WORKER)
        self.head = H.Head(reply=["うん、", "いい日だね。"])
        self.addCleanup(self.head.stop)

    def light(self, **more):
        return {"label": "ルナ (速い)", "character": "luna", "command": [sys.executable, self.worker], "model": self.model, "yomi": self.yomi, **more}

    def companion(self, data=None, lights=None, start=True, **settings):
        if data is None:
            data = tempfile.mkdtemp(dir=self.d)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": False, "tasks": False, **settings}
        if lights is not None:
            s["light_voices"] = lights
        self.logs = []
        comp = C.Companion(H.house(data, places=H.Places(data, s, head=self.head.url)), lambda *a: self.logs.append(" ".join(map(str, a))), voice_cmd=H.VOICE, stt_cmd=H.EARS)
        self.addCleanup(comp.stop, "test over")
        if start:
            comp.start()
            t0 = time.time()
            while comp.state != "ready":
                self.assertLess(time.time() - t0, 20, comp.error)
                self.assertNotEqual(comp.state, "error", comp.error)
                time.sleep(0.02)
        return comp

    def said(self):
        p = os.path.join(self.model, "said.log")
        if not os.path.exists(p):
            return []
        with open(p, encoding="utf-8") as f:
            return [json.loads(x) for x in f]

    def usual(self, comp):
        p = os.path.join(comp.history.dir, "msgs.log")
        if not os.path.exists(p):
            return 0
        with open(p, encoding="utf-8") as f:
            return len(f.readlines())

    def talk(self, comp):
        events = []
        comp.turn("こんにちは", events.append, voice=True)
        return events

    def test_without_the_setting_nothing_is_there(self):
        comp = self.companion()
        self.assertEqual(type(comp.voice), C.Voice)
        self.assertFalse([v for v in comp.voice_list(True) if v["source"] == "light" or "style" in v])
        self.assertEqual(set(comp.voice_view(True)), {"name", "used", "missing"})
        self.assertEqual(comp.view()["character"]["voice_caption"], comp.character["voice_caption"])

    def test_it_is_listed_and_not_chosen_by_itself(self):
        comp = self.companion(lights={"luna-fast": self.light()})
        v = next(v for v in comp.voice_list(False) if v["name"] == "luna-fast")
        self.assertEqual((v["label"], v["style"], v["private"]), ("ルナ (速い)", False, False))
        self.assertIn("効きません", v["note"])
        self.talk(comp)
        self.assertEqual((comp.voice_view(True)["name"], self.said()), ("", []))
        self.assertGreater(self.usual(comp), 0)

    def test_there_and_back_and_both_go_on(self):
        comp = self.companion(lights={"luna-fast": self.light()})
        for k in range(3):
            n = self.usual(comp)
            view = comp.set_voice("luna-fast", True)
            self.assertEqual((view["used"], view["style"]), ("luna-fast", False))
            self.assertIn("ルナ (速い)", comp.view()["character"]["voice_caption"])
            m = len([x for x in self.said() if "text" in x])
            ev = self.talk(comp)
            self.assertFalse([e for e in ev if e.get("type") == "error"], ev)
            self.assertGreater(len([x for x in self.said() if "text" in x]), m)
            self.assertEqual(self.usual(comp), n)
            self.assertNotIn("style", comp.set_voice("", True))
            m = len(self.said())
            self.talk(comp)
            self.assertGreater(self.usual(comp), n)
            self.assertEqual(len(self.said()), m)
        self.assertEqual(len([x for x in self.said() if "loaded" in x]), 1)  # kept, not loaded each time
        for x in self.said():  # what only the usual voice takes is not sent
            self.assertFalse({"ref", "reading", "num_steps"} & set(x))
        pid = self.said()[0]["loaded"]
        self.assertTrue(alive(pid))
        comp.stop("done")
        self.assertFalse(alive(pid))

    def test_the_choice_is_kept_and_goes_when_the_files_go(self):
        data = tempfile.mkdtemp(dir=self.d)
        first = self.companion(data, {"luna-fast": self.light()})
        first.set_voice("luna-fast", True)
        first.stop("again")
        again = self.companion(data, {"luna-fast": self.light()})
        self.assertEqual(again.voice_name, "luna-fast")
        self.assertEqual(len([x for x in self.said() if "loaded" in x]), 2)  # ready before the first line
        os.unlink(os.path.join(self.model, "model.safetensors"))  # in use
        self.assertEqual(again.voice_ref(True), (None, ""))
        self.talk(again)
        self.assertGreater(self.usual(again), 0)
        again.stop("again")
        for lights in ({"luna-fast": self.light()}, None):
            comp = self.companion(data, lights)
            self.assertEqual((comp.voice_name, comp.voice_view(True)["missing"]), ("", False))
            self.assertFalse([v for v in comp.voice_list(True) if v["source"] == "light"])
            with self.assertRaises(C.CompanionError) as e:
                comp.set_voice("luna-fast", True)
            self.assertEqual(e.exception.status, 404)
            comp.stop("again")

    def test_it_is_one_character_s(self):
        comp = self.companion(lights={"luna-fast": self.light()})
        comp.set_voice("luna-fast", True)
        self.talk(comp)
        pid = self.said()[0]["loaded"]
        comp.choose("mio")
        self.assertFalse([v for v in comp.voice_list(True) if v["source"] == "light"])
        self.assertFalse(alive(pid))
        with self.assertRaises(C.CompanionError):
            comp.set_voice("luna-fast", True)
        n = len(self.said())
        self.talk(comp)
        self.assertEqual(len(self.said()), n)
        comp.choose("luna")
        self.assertEqual(comp.voice_name, "luna-fast")

    def test_one_that_cannot_start_is_not_chosen(self):
        comp = self.companion(lights={"luna-fast": self.light()})
        open(os.path.join(self.model, "broken"), "w").close()
        with self.assertRaises(C.CompanionError) as e:
            comp.set_voice("luna-fast", True)
        self.assertEqual((e.exception.code, e.exception.status, comp.voice_name), ("part_failed", 409, ""))
        self.assertTrue([e for e in self.talk(comp) if e.get("type") == "audio" or e.get("url")])

    def test_what_it_cannot_say_the_usual_voice_says(self):
        for how in ("refuse", "die"):
            with self.subTest(how):
                comp = self.companion(lights={"luna-fast": self.light()})
                comp.set_voice("luna-fast", True)
                flag = os.path.join(self.model, how)
                open(flag, "w").close()
                ev = self.talk(comp)
                self.assertFalse([e for e in ev if e.get("type") == "error"], ev)
                self.assertGreater(self.usual(comp), 0)
                self.assertIn("the usual voice says it", "\n".join(self.logs))
                os.unlink(flag)
                n = self.usual(comp)
                self.talk(comp)  # and it comes back by itself
                self.assertEqual(self.usual(comp), n)
                comp.stop("next")

    def test_a_clip_is_kept_under_the_model_and_the_words(self):
        one, two = (read_lights({"light_voices": {"x": self.light(**kw)}}, "/")["x"] for kw in ({}, {"words": {"語": "ゴ"}}))
        self.assertNotEqual(ref_key(None, one.ref()), ref_key(None, two.ref()))
        self.assertEqual(ref_key(types.SimpleNamespace(key=lambda r: "k:" + r), "a.wav"), "k:a.wav")

    def test_a_wrong_setting_is_said_at_the_start(self):
        for bad in ({"modle": "x"}, {"label": ""}, {"command": "python"}, {"words": ["語"]}):
            with self.subTest(bad), self.assertRaises(ValueError):
                read_lights({"light_voices": {"x": self.light(**bad)}}, "/")
        x = read_lights({"light_voices": {"x": {"label": "x", "character": "luna", "python": "env/bin/python", "model": "m", "yomi": "/y"}}}, "/house")["x"]
        self.assertEqual((x.command, x.model, x.yomi), (("/house/env/bin/python", voice_worker.TTS_CHIBI), "/house/m", "/y"))
        self.assertFalse(x.there())
        x = read_lights({"light_voices": {"x": self.light(command=[sys.executable, "-X", "dev", "{TTS_CHIBI}"])}}, "/")["x"]
        self.assertEqual((x.command, x.there()), ((os.path.normpath(sys.executable), "-X", "dev", voice_worker.TTS_CHIBI), True))
        self.assertFalse(read_lights({"light_voices": {"x": self.light(command=[sys.executable, "/no/python", "{TTS_CHIBI}"])}}, "/")["x"].there())


STAND_IN = {
    "torch.py": "class Tensor: pass\ndef set_num_threads(n): pass\n",
    "soundfile.py": '''import wave
def write(p, x, rate, subtype=None):
    with wave.open(p, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes((x * 32767).astype("<i2").tobytes())
''',
    "chibi_tts/__init__.py": "from .infer import load, speak\n",
    "chibi_tts/infer.py": '''import types
import numpy as np
print("a library talks on stdout")
class NothingToSay(ValueError): pass
def load(folder, device): return types.SimpleNamespace(config=types.SimpleNamespace(sample_rate=24000, voices=["luna"]))
def speak(model, reader, text, voice, speed=1.0, seed=0):
    open(reader.log, "a", encoding="utf-8").write(f"{text}|{speed:.2f}|{voice}\\n")
    if not text: raise NothingToSay()
    if "壊" in text: raise RuntimeError("broken")
    x = np.sin(np.arange(int(12000 / speed)) / 20).astype("f4") * 0.5
    return types.SimpleNamespace(numpy=lambda: x), []
''',
    "chibi_tts/text.py": '''import os
class Reader:
    def __init__(self, folder): self.log = os.path.join(folder, "read.log")
    def add_word(self, word, kana):
        if not kana.isascii(): return
        raise ValueError("not katakana")
def reader(folder, words, device): return Reader(folder)
''',
}


class ChibiWorker(unittest.TestCase):
    def test_the_lines_and_what_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            for name, src in STAND_IN.items():
                os.makedirs(os.path.dirname(os.path.join(d, "lib", name)), exist_ok=True)
                with open(os.path.join(d, "lib", name), "w", encoding="utf-8") as f:
                    f.write(src)
            for name, x in (("v.json", {"model": d, "yomi": d, "words": {"受付の方": "ウケツケノカタ'", "だめ": "abc"}}), ("s.json", {})):
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    json.dump(x, f)
            out = os.path.join(d, "a.wav")
            asks = [{"cmd": "load"}, {"cmd": "speak", "text": "[warm]担当の方だよ。", "out": out, "seed": 1, "ref": "/none.pt", "num_steps": 9, "reading": {}},
                    {"cmd": "speak", "text": "受付の方だよ。", "out": out, "seed": 1, "duration_scale": 1.25}, {"cmd": "character"},
                    {"cmd": "speak", "text": "[laughs]", "out": out}, {"cmd": "speak", "text": "壊れる", "out": out}]
            r = subprocess.run([sys.executable, voice_worker.TTS_CHIBI, os.path.join(d, "v.json"), os.path.join(d, "s.json")], input="".join(json.dumps(a) + "\n" for a in asks),
                               capture_output=True, text=True, timeout=60, env={**os.environ, "PYTHONPATH": os.path.join(d, "lib")})
            got = [json.loads(x) for x in r.stdout.splitlines()]  # nothing but the protocol
            self.assertEqual([g.get("holding") or g.get("ready") or g["ok"] for g in got], [True, True, True, True, True, True, False], r.stderr)
            self.assertGreater(got[3]["seconds"], got[2]["seconds"])
            with open(os.path.join(d, "read.log"), encoding="utf-8") as f:
                self.assertEqual(f.read().splitlines()[2:], ["担当のかただよ。|1.00|luna", "受付の方だよ。|0.80|luna", "|1.00|luna", "壊れる|1.00|luna"])
            self.assertIn("だめ", r.stderr)
            self.assertTrue(os.path.exists(out))
            self.assertFalse([f for f in os.listdir(d) if f.startswith(".warm")])


if __name__ == "__main__":
    unittest.main()
