"""/listen other_sound (2026-12-21): the client hears other sound playing (a video, the TV), and a long line that is
not said to the companion is dropped (reason not_to_me). Without other_sound nothing changes."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C  # noqa: E402
from hearthside.companion import judge as J  # noqa: E402

NARRATION = "続いては全国の天気です。北日本では夕方から雪が強まる見込みです。"


class Rule(unittest.TestCase):
    def test_a_long_line_not_said_to_her_is_the_other_sound(self):
        self.assertTrue(J.not_to_me(NARRATION, "今日はゆっくりできた。"))
        self.assertTrue(J.not_to_me("さあ、ここで決勝点が入りました。すごい試合になってきました。", ""))

    def test_what_is_kept(self):
        for text, last, called in (("ねえ、今日の夜って雪が降るのかな", "", False),  # asked
                                   ("全国の天気を教えてくれる、北のほうの", "", False),  # a request
                                   ("続いては全国の天気です、と言ってた", "", True),  # called by name
                                   ("北日本では夕方から雪が強まる見込みです。", "北日本は寒いらしいよ。", False),  # goes on from her reply
                                   ("それで、北日本では夕方から雪が強まるって", "どこに行くの？", False),  # an answer to her question
                                   ("雪が強まる見込み。", "", False)):  # short
            with self.subTest(text=text):
                self.assertFalse(J.not_to_me(text, last, called))


class Listen(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data, True)
        self.head = H.Head()
        self.addCleanup(self.head.stop)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": False, "tasks": False}
        self.comp = C.Companion(H.house(self.data, s, head=self.head.url), lambda *a: None, voice_cmd=H.VOICE, stt_cmd=H.EARS)
        self.addCleanup(self.comp.stop, "test over")
        self.comp.start()
        t0 = time.time()
        while self.comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(self.comp.state, "ready", self.comp.error)
        self.wav = H.voiced_wav(os.path.join(self.data, "said.wav"), seconds=2.0)

    def heard(self, text, other_sound, alike=None):
        self.comp.stt.transcribe = lambda pcm, **k: {"text": text, "stt_s": 0.01}
        return self.comp.listen(self.wav, other_sound=other_sound, alike=alike)

    def test_dropped_only_with_other_sound(self):
        r = self.heard(NARRATION, True)
        self.assertEqual((r["action"], r["reason"]), ("drop", "not_to_me"))
        self.assertTrue(r["message"])
        self.assertEqual(self.heard(NARRATION, False)["action"], "send")
        self.assertEqual(self.heard("ねえ、北日本って今日は雪が強まるのかな？", True)["action"], "send")

    def test_what_moves_as_the_pc_sound_is_the_pc_sound(self):
        """The client compared the two sounds: at other_same or more it is the video, however it is worded; under it, hers to answer."""
        asked = "ねえ、これってどう思う？"
        for text, alike, action in ((asked, 0.9, "drop"), ("すごいね。", 0.8, "drop"), (asked, 0.79, "send"), (NARRATION, 0.3, "send"), (NARRATION, None, "send"),
                                    (f"{self.comp.character['name']}、続きを教えて", 0.95, "send")):  # called by name: always hers
            with self.subTest(text=text, alike=alike):
                r = self.heard(text, False, alike)
                self.assertEqual((r["action"], r["reason"]), (action, "not_to_me" if action == "drop" else None))
                h = self.comp.heard_text(text, 2.0, alike=alike)
                self.assertEqual((h["action"], h["reason"]), (r["action"], r["reason"]))
        self.comp.s["other_same"] = 0
        self.assertEqual(self.heard(asked, False, 1.0)["action"], "send")


if __name__ == "__main__":
    unittest.main()
