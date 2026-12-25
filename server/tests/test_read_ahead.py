"""The errands under way are read ahead with the conversation (2026-12-24: the note about them was read with each line instead, and the
first word came 1.1 s later as long as one was under way): a line begins with exactly what was read ahead, whatever it says."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C  # noqa: E402


class ReadAhead(unittest.TestCase):
    def setUp(self):
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        self.head = H.Head(reply=["そうだね。"])
        self.addCleanup(self.head.stop)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True, "tell_time": True}
        c = self.comp = C.Companion(H.house(data, s, head=self.head.url), lambda *a: None, voice_cmd=H.VOICE, stt_cmd=H.EARS)
        self.addCleanup(c.stop, "test over")
        c.start()
        t0 = time.time()
        while c.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(c.state, "ready", c.error)
        c.errands.worker_at, c.last_voice, self.read = time.time(), True, []

        def upstream(model, path, body):
            if path == "/apply-template":
                return {"prompt": "\n".join(m["content"] for m in body["messages"]) + "\n<end>"}
            self.read.append(body["prompt"].split("\n")[-1])  # the beginning of the next line, as far as it is read
            return {}
        c.model.upstream = upstream
        c.s["prime"], c.primed_wait = True, ""  # as after the start: nothing under way

    def until(self, n):
        t0 = time.time()
        while len(self.read) < n and time.time() - t0 < 5:
            time.sleep(0.01)
        self.assertGreaterEqual(len(self.read), n)
        time.sleep(0.05)

    def said(self, line):
        self.comp.turn(line, lambda e: None, voice=True, tasks_ok=True)
        return next(b["messages"][-1]["content"] for b in reversed(self.head.chats) if b["messages"][-1]["role"] == "user")

    def test_a_line_begins_with_what_was_read(self):
        c = self.comp
        t = c.errands._add({"text": "猫の絵を作る", "heard": "x"})
        self.until(1)  # written: read again
        for line in ("今日は寒いね。", "何かお話を聞かせて。", "おすすめの本ってある？", "京都の宿を調べて。", "あの店、何時までかな。"):  # with a note of its own or without
            with self.subTest(line=line):
                n = len(self.read)
                ahead = self.read[-1]
                self.assertIn("「猫の絵を作る」", ahead)
                got = self.said(line)
                self.assertTrue(got.startswith(ahead), (ahead, got))
                self.assertTrue(got.endswith(line))
                self.assertEqual(got.count("まだ結果が来ていない"), 1)
                self.until(n + 1)  # and read again behind it
        self.assertEqual(t["state"], "written")

    def test_it_is_read_again_when_it_moves(self):
        c = self.comp
        t = c.errands._add({"text": "猫の絵を作る", "heard": "x"})
        self.until(1)
        claim = c.errands.update(t["id"], "running", None, None, "w")["claim"]
        self.until(2)
        self.assertIn("進めているところ", self.read[-1])
        c.errands.update(t["id"], "done", "できた", None, "w", claim=claim)
        self.until(3)
        self.assertNotIn("猫の絵", self.read[-1])  # over: nothing about it is read with the next line
        self.assertNotIn("まだ結果が来ていない", self.said("今日は寒いね。"))

    def test_asked_about_all_of_them_are_said_once(self):
        c = self.comp
        c.errands._add({"text": "猫の絵を作る", "heard": "x"})
        got = self.said("頼んでたの、どうなった？")
        self.assertNotIn("まだ結果が来ていない", got)
        self.assertIn("（頼みごと: 「猫の絵を作る」は", got)

    def test_not_while_a_turn_is_at_work(self):
        c = self.comp
        c.primed_wait = ""
        with c.turn_lock:
            c.errands._add({"text": "猫の絵を作る", "heard": "x"})
            time.sleep(0.1)
        self.assertEqual(self.read, [])  # read after the turn, with what it said


if __name__ == "__main__":
    unittest.main()
