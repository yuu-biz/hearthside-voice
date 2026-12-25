"""The summary between turns (2026-12-21): it is written outside the turn lock and gives the one slot to a line that
comes meanwhile (that line is answered at once; the summary is tried again after it), it is not run when folding cannot bring
the conversation back under summarize_at_tokens, and news is read ahead (prime) for the next line. A fake head answers."""
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C  # noqa: E402

LONG = "- ユーザーの友だちはさくら。紅茶が好き。犬を飼っている。"


class Summary(unittest.TestCase):
    def make(self, turns, summary_delay=0.0, **settings):
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data, True)
        self.head = H.Head(once=LONG, summary_delay=summary_delay)
        self.addCleanup(self.head.stop)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": False, "tasks": False,
             "summarize_at_tokens": 10 ** 6, "keep_recent_turns": 1, **settings}
        self.log = []
        self.comp = C.Companion(H.house(self.data, s, head=self.head.url), self.log.append, voice_cmd=H.VOICE, stt_cmd=H.EARS)
        self.addCleanup(self.comp.stop, "test over")
        self.comp.start()
        t0 = time.time()
        while self.comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(self.comp.state, "ready", self.comp.error)
        h = self.comp.history
        for u, a in turns:
            h.state["messages"] += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
        h.state["context_tokens"] = 0  # the estimate counts
        return self.comp

    def in_thread(self, f):
        out = []
        th = threading.Thread(target=lambda: out.append(f()), daemon=True)
        th.start()
        t0 = time.time()
        while not (self.comp.summarizing and self.head.summaries) and time.time() - t0 < 5:
            time.sleep(0.01)
        self.assertTrue(self.comp.summarizing)
        return th, out

    def test_it_folds_and_is_streamed(self):
        c = self.make([("あ" * 50, "い" * 50), ("う", "え")])
        events = []
        self.assertTrue(c._summarize(events.append))
        self.assertEqual(c.history.state["summary"], LONG)
        self.assertEqual([m["content"] for m in c.history.state["messages"]], ["う", "え"])
        self.assertEqual([e["type"] for e in events], ["summarizing", "summary"])
        self.assertTrue([b for b in self.head.chats if "記録係" in b["messages"][0]["content"]][0]["stream"])

    def test_a_line_meanwhile_stops_it_and_is_answered_at_once(self):
        c = self.make([("あ" * 50, "い" * 50), ("う", "え")], summary_delay=0.3)  # 9 pieces: about 3 s
        sev = []
        th, out = self.in_thread(lambda: c._summarize(sev.append))
        t0, events = time.time(), []
        c.turn("ねえ", lambda e: events.append((time.time() - t0, e)))
        done = [t for t, e in events if e["type"] == "done"]
        self.assertTrue(done)
        self.assertLess(done[0], 1.5)  # not after the summary (3 s)
        th.join(5)
        self.assertEqual(out, [False])
        self.assertEqual(c.summary_stops, 1)
        self.assertIn("summary_stopped", [e["type"] for e in sev])
        self.assertEqual(c.history.state["summary"], "")  # nothing folded by the one stopped
        self.head.summary_delay = 0.0
        self.assertTrue(c._summarize())  # again after the line: now it folds
        self.assertEqual(c.history.state["summary"], LONG)

    def test_a_reset_meanwhile_is_not_undone(self):
        c = self.make([("あ" * 50, "い" * 50), ("う", "え")], summary_delay=0.1)
        th, out = self.in_thread(c._summarize)
        c.reset()
        th.join(5)
        self.assertEqual(out, [False])
        self.assertEqual((c.history.state["summary"], c.history.state["messages"]), ("", []))
        self.assertTrue(any("changed meanwhile" in x for x in self.log))

    def test_not_run_when_folding_cannot_bring_it_under(self):
        c = self.make([("あ", "い"), ("う" * 200, "え" * 200)], summary_max_chars=300)
        c.s["summarize_at_tokens"] = c.history.estimate(c.character) - 1
        self.assertFalse(c.maybe_summarize())
        self.assertFalse(c.maybe_summarize())
        self.assertEqual(self.head.summaries, 0)
        self.assertEqual(sum("summary skipped" in x for x in self.log), 1)  # said once, not after every turn
        self.assertGreaterEqual(c.summary_skip, c.s["summarize_at_tokens"])
        # with less kept and a shorter summary it does fold
        c.history.state["messages"][:0] = [{"role": "user", "content": "お" * 400}, {"role": "assistant", "content": "か" * 400}]
        c.s.update(summary_max_chars=30, summarize_at_tokens=c.history.estimate(c.character) - 1)
        self.assertTrue(c.maybe_summarize(), self.log)
        self.assertIsNone(c.summary_skip)

    def test_news_is_read_ahead_for_the_next_line(self):
        c = self.make([("う", "え")])
        primed = []
        c.prime = primed.append
        c.last_voice = True
        c.errands.say("駅の裏のこもれび珈琲のこと、調べてくるね。")
        c.reading_until = 0.0
        events = []
        c.tell_news(events.append)
        t0 = time.time()
        while not primed and time.time() - t0 < 3:
            time.sleep(0.02)
        self.assertEqual(primed, [True])
        self.assertEqual(c.history.state["messages"][-1]["content"], "駅の裏のこもれび珈琲のこと、調べてくるね。")

    def test_no_prime_while_summarizing(self):
        c = self.make([("う", "え")])
        c.s["prime"] = True
        c.summarizing = True
        reads = []
        c._read_ahead = lambda *a, **k: reads.append(a)
        c.prime(True)
        self.assertEqual(reads, [])
        c.summarizing = False
        c.prime(True)
        self.assertEqual(len(reads), 1)

    def test_the_first_request_is_measured(self):
        c = self.make([("う", "え")])
        events = []
        c.turn("ねえ", events.append)
        st = [e for e in events if e["type"] == "done"][0]["stats"]
        self.assertEqual(st["first_prompt"], {"prompt_n": 20, "cache_n": 80, "prompt_ms": 15.0})
        self.assertGreaterEqual(st["waited_slot_s"], 0)
        self.assertGreaterEqual(st["waited_lock_s"], 0)
        self.assertTrue([b for b in self.head.chats if b["messages"][-1]["content"].endswith("ねえ")][0]["timings_per_token"])


if __name__ == "__main__":
    unittest.main()
