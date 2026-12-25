"""The back stage of an errand (the setting rewrite, 2026-12-20): the reply takes it on in a few words, the back stage reads it
again from the talk before it (a fake head answers for it), and its second bubble is told at the next pause, as news."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C, errand_rules as R  # noqa: E402

BEFORE = [("ねえ、駅の裏にできた「こもれび珈琲」って知ってる？", "ううん、知らないや。新しいお店なのかな。")]


def answer(**kw):
    return json.dumps({"kind": "頼み", "task": "駅の裏のこもれび珈琲の営業時間や場所を調べる", "sure": True, "say": "こもれび珈琲のこと、調べてくるね。", "ask": "", **kw}, ensure_ascii=False)


class BackStage(unittest.TestCase):
    def make(self, reply, back, before=None, **settings):
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data, True)
        self.head = H.Head(reply=reply, back=back, back_delay=settings.pop("back_delay", 0.0))
        self.addCleanup(self.head.stop)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True, "rewrite": True, **settings}
        self.comp = C.Companion(H.house(self.data, s, head=self.head.url), lambda *a: None, voice_cmd=H.VOICE, stt_cmd=H.EARS)
        self.addCleanup(self.comp.stop, "test over")
        self.comp.start()
        t0 = time.time()
        while self.comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(self.comp.state, "ready", self.comp.error)
        self.comp.errands.worker_at = time.time()  # someone carries the errands out
        h = self.comp.history
        for u, a in before or BEFORE:
            h.state["messages"] += [{"role": "user", "content": u, "voice": True}, {"role": "assistant", "content": a}]
        return self.comp

    def say(self, text):
        c, events = self.comp, []
        c.turn(text, events.append, voice=True, tasks_ok=True)
        if c.errand_thread:
            c.errand_thread.join(10)
        return [e for e in events if e["type"] == "done"][-1]["reply"]

    def tell(self):
        events = []
        self.comp.reading_until = 0.0  # the reply was heard to its end
        self.comp.tell_news(events.append)
        return [e for e in events if e["type"] == "done"][-1]["reply"]

    def test_the_reply_takes_it_on_short_and_the_second_bubble_says_what(self):
        c = self.make(["うん、", "調べてくるね。"], answer())
        self.say("んー、ちょっと調べてみてよ。")
        front = [b for b in self.head.chats if "の裏方" not in b["messages"][0]["content"]][0]
        self.assertIn(R.NOTE_GO_SHORT, front["messages"][-1]["content"])  # the reply is told to take it on in a few words
        back = [b for b in self.head.chats if "の裏方" in b["messages"][0]["content"]][0]
        self.assertFalse(back["chat_template_kwargs"]["enable_thinking"])  # off by default (no better, 9 times slower)
        self.assertIn("こもれび珈琲", back["messages"][1]["content"])  # the talk before the line goes to the back stage
        t = c.errands.items[-1]
        self.assertEqual((t["text"], t["state"]), ("駅の裏のこもれび珈琲の営業時間や場所を調べる", "written"))
        news = c.errands.news()
        self.assertEqual([(n["state"], n["text"]) for n in news], [("say", "こもれび珈琲のこと、調べてくるね。")])
        self.assertEqual(self.tell(), "こもれび珈琲のこと、調べてくるね。")
        self.assertEqual(c.errands.news(), [])  # said once
        rec = [x for x in c.history.record(None, 10)["turns"]][0]
        self.assertTrue(rec["hidden"])  # the second bubble is the companion's own turn, as news is

    def test_the_reply_ends_where_it_takes_it_on(self):
        # 「うん、調べてくるね。何を調べてほしいか教えてくれる？」: the question after it is not said (the second bubble says what)
        c = self.make(["うん、", "調べてくるね。何を", "調べてほしいか教えてくれる？"], answer())
        self.assertEqual(self.say("んー、ちょっと調べてみてよ。"), "うん、調べてくるね。")
        self.assertEqual(c.history.state["messages"][-1]["content"], "うん、調べてくるね。")
        self.assertEqual(c.errands.items[-1]["state"], "written")
        # a line that does not ask for an errand is not cut
        self.make(["調べてくるね。それとね、", "駅の話も聞かせて。"], answer())
        self.assertEqual(self.say("今日は雨だったよ。"), "調べてくるね。それとね、駅の話も聞かせて。")

    def test_no_second_bubble_when_the_reply_said_it(self):
        c = self.make(["こもれび珈琲のことだね、", "調べてくるね。"], answer())
        self.say("んー、ちょっと調べてみてよ。")
        self.assertEqual(c.errands.items[-1]["state"], "written")
        self.assertEqual(c.errands.news(), [])  # 「こもれび珈琲のこと、調べてくるね。」 again would only repeat it
        self.assertTrue(R.said_already("高尾山の週末の混み具合、調べてくるね。", "うん、高尾山の週末の混み具合だね、調べてくるね。分かったら知らせるね。"))
        self.assertFalse(R.said_already("ルミナスゲートのことだね、調べてくるね。", "ルミナス芸都のことだね、調べてくるね。"))  # put right: said
        self.assertFalse(R.said_already("のんびり食堂について調べてくるね。", "うん、調べてくるね。"))

    def test_unsure_the_errand_holds_the_name_asked_about(self):
        c = self.make(["うん、", "調べてくるね。"], answer(task="こもれび古備の場所を調べる", sure=False, ask="こもれび珈琲のことだよね？"))
        self.say("こもれび古備の場所、調べといて。")
        self.assertEqual(c.errands.pending["text"], "こもれび珈琲の場所を調べる")
        self.assertEqual(R.by_ask("のんびり植頭について調べる", "のんびり食堂のことかな？"), "のんびり食堂について調べる")
        self.assertEqual(R.by_ask("ほしくず霊さーについて調べる", "ほしくずレーサーのことかな？"), "ほしくずレーサーについて調べる")
        for task, ask in (("水族館の休館日を調べる", "どこの水族館のことかな？"), ("駅前のパン屋の定休日を調べる", "あおぞら書店のことかな？")):
            self.assertEqual(R.by_ask(task, ask), task)  # nothing near it: as it was

    def test_unsure_of_the_name_as_heard_it_asks_the_one_the_reply_said(self):
        # the reply put it right (「のんびり食堂を調べてくるね。」, a name of the talk before); the back stage asks the heard one
        c = self.make(["のんびり食堂を", "調べてくるね。"], answer(task="のんびり植頭について調べる", sure=False, ask="のんびり植頭のことだよね？"),
                      before=[("のんびり食堂って知ってる", "聞いたことあるよ。ごはんの番組かな？")])
        self.say("のんびり植頭を調べて")
        self.assertEqual(c.errands.pending["text"], "のんびり食堂について調べる")
        self.assertEqual(c.errands.news()[0]["text"], "のんびり食堂のことだよね？")
        self.assertIsNone(R.heard_right("のんびり食堂のことかな？", "のんびり植頭を調べてくるね。", "のんびり食堂って知ってる"))

    def test_which_one_of_a_common_name_is_not_asked(self):
        c = self.make(["うん、", "調べてくるね。"], answer(task="図書館の場所を調べる", sure=False, ask="どの図書館のことかな？"))
        self.say("図書館の場所、調べといて。")
        self.assertEqual((c.errands.items[-1]["text"], c.errands.items[-1]["state"]), ("図書館の場所を調べる", "written"))
        self.assertIsNone(c.errands.pending)

    def test_a_story_told_here_is_not_given_the_short_note(self):
        note = R.classify_note("じゃあ桃太郎を、ほんの三分で短くまとめて話して。", short=True)[0]
        self.assertNotIn("調べてくる", note)

    def test_the_answer_to_what_is_an_errand_line(self):
        self.assertTrue(R.wanted("ほしくず霊さーだよ", "何を調べたらいいかな？"))
        self.assertFalse(R.wanted("やっぱりいいや", "何を調べたらいいかな？"))
        self.assertFalse(R.wanted("どういうこと？", "何を調べたらいいかな？"))
        self.assertFalse(R.wanted("ほしくず霊さーだよ", "いい名前だね。"))

    def test_unsure_it_asks_once_and_writes_on_the_yes(self):
        c = self.make(["うん、", "調べてくるね。"], answer(sure=False, ask="こもれび珈琲のことだよね？"))
        self.say("こもれび古備の場所、調べといて。")
        self.assertEqual(c.errands.items, [])  # nothing written before the yes
        self.assertIsNone(c.errands.reply("うん。"))  # the question has not been said yet: a yes now is to something else
        self.assertEqual(self.tell(), "こもれび珈琲のことだよね？")
        self.assertEqual(c.errands.reply("うん、そう。"), "うん、じゃあ調べてくるね。")
        self.assertEqual(c.errands.items[-1]["text"], "駅の裏のこもれび珈琲の営業時間や場所を調べる")

    def test_asked_back_what_the_line_still_asks_for_it(self):
        c = self.make(["何を調べたらいいかな？"], answer())
        self.say("んー、ちょっと調べてみてよ。")
        self.assertEqual(c.errands.items[-1]["text"], "駅の裏のこもれび珈琲の営業時間や場所を調べる")
        c2 = self.make(["何を調べたらいいかな？"], answer(kind="なし", task="", sure=False))
        self.say("ちょっと調べといて。")
        self.assertEqual(c2.errands.items, [])  # the back stage does not know what either: the question stands
        self.assertEqual(c2.errands.news(), [])

    def test_nothing_to_look_up_it_asks_what(self):
        c = self.make(["うん、", "調べてくるね。"], answer(kind="なし", task="", sure=False, ask="何を調べようか？"))
        self.say("ちょっと調べといて。")
        self.assertEqual((c.errands.items, c.errands.pending, c.errands.taken), ([], None, None))
        self.assertEqual(self.tell(), "何を調べようか？")

    def test_taken_back_while_it_is_read(self):
        c = self.make(["うん、", "調べてくるね。"], answer(), back_delay=0.6)
        events = []
        c.turn("んー、ちょっと調べてみてよ。", events.append, voice=True, tasks_ok=True)
        th = c.errand_thread
        time.sleep(0.1)
        c.turn("違う違う、ストップ。", events.append, voice=True, tasks_ok=True)
        th.join(10)
        self.assertEqual([t["state"] for t in c.errands.items], [])
        self.assertEqual(c.errands.news(), [])

    def test_a_turn_takes_the_slot_and_the_back_stage_goes_on_after(self):
        c = self.make(["うん、", "調べてくるね。"], answer(), back_delay=0.8)
        events = []
        c.turn("んー、ちょっと調べてみてよ。", events.append, voice=True, tasks_ok=True)
        th = c.errand_thread
        time.sleep(0.2)
        c.turn("ところで、今日は寒いね。", events.append, voice=True, tasks_ok=True)
        th.join(15)
        self.assertGreaterEqual(c.last_rewrite["stops"], 1)  # it gave way, and was asked again
        self.assertEqual(c.errands.items[-1]["text"], "駅の裏のこもれび珈琲の営業時間や場所を調べる")

    def twice(self, first, second, word):
        """Two errands taken on one after the other; word: the model's answer when it is asked whether they are the same one."""
        c = self.make(["うん、", "作ってくるね。"], answer(task=first, say=""))
        self.head.once = word
        self.say("絵を作っておいて。")
        self.head.back = answer(task=second, say="")
        self.say("絵を作っておいて。")
        self.asked = [b for b in self.head.chats if "同じ頼みか、別の頼みか" in b["messages"][0]["content"]]
        return [t["text"] for t in c.errands.items]

    def test_one_letter_apart_both_stay(self):
        """「猫の絵」 and then 「鳥の絵」 (2026-12-23: the second was lost)."""
        self.assertEqual(self.twice("猫の絵を作る", "鳥の絵を作る", "別"), ["猫の絵を作る", "鳥の絵を作る"])
        self.assertEqual(len(self.asked), 1)

    def test_no_answer_of_the_model_keeps_both(self):
        self.assertEqual(self.twice("猫の絵を作る", "鳥の絵を作る", ""), ["猫の絵を作る", "鳥の絵を作る"])

    def test_a_name_heard_wrong_is_not_taken_twice(self):
        self.assertEqual(self.twice("駅前ののんびり食堂の営業時間を調べる", "駅前ののんびり植頭の営業時間を調べる", "同じ"), ["駅前ののんびり食堂の営業時間を調べる"])

    def test_said_again_it_is_not_taken_twice_nor_asked_about(self):
        self.assertEqual(self.twice("猫の絵を作る", "猫の絵を作成する", "別"), ["猫の絵を作る"])
        self.assertEqual(self.asked, [])

    def test_after_half_an_hour_it_is_another_one(self):
        c = self.make(["うん、", "作ってくるね。"], answer(task="猫の絵を作る", say=""))
        e = c.errands
        e._add({"text": "猫の絵を作る", "heard": "x"})
        e.items[-1]["created"] -= 1801
        p = {"text": "猫の絵を作成する", "heard": "x"}
        e.put(p, lambda a, b: self.fail("not asked"))
        self.assertEqual(len(e.items), 2)
        self.assertEqual(p["id"], e.items[-1]["id"])

    def test_taken_back_while_the_model_is_asked(self):
        c = self.make(["うん、", "作ってくるね。"], answer(task="猫の絵を作る", say=""))
        e = c.errands
        e._add({"text": "猫の絵を作る", "heard": "x"})
        p = {"text": "鳥の絵を作る", "heard": "x"}
        e.put(p, lambda a, b: p.update(off=True) or False)
        self.assertEqual([t["text"] for t in e.items], ["猫の絵を作る"])

    def test_without_it_as_before(self):
        c = self.make(["うん、", "こもれび珈琲を調べてくるね。"], None, rewrite=False)
        self.say("んー、ちょっと調べてみてよ。")
        self.assertEqual(c.errands.news(), [])
        self.assertFalse(any("の裏方" in b["messages"][0]["content"] for b in self.head.chats))
        self.assertNotIn(R.NOTE_GO_SHORT, self.head.chats[0]["messages"][-1]["content"])


class Rules(unittest.TestCase):
    def test_wanted(self):
        yes = ("んー、ちょっと調べてみてよ。", "じゃあ、調べといて。", "それ、いつまでやってるか調べといて。", "そこの営業時間、調べといて。", "調べてみてくれる？")
        self.assertEqual([x for x in yes if not R.wanted(x)], [])
        no = ("この前、行き方を調べてみたら、意外と近かったんだよね。", "行き先は、あとで調べてもらおうと思ってるんだ。", "調べたの？", "母に写真を送っといて。",
              "駅の裏の「こもれび珈琲」に行ってきたんだ。", "調べものってできる？", "なぞなぞ出して。")
        self.assertEqual([x for x in no if R.wanted(x)], [])
        self.assertTrue(R.wanted("うん。", "それは分からないや。調べてこようか？"))

    def test_read_rewrite(self):
        self.assertEqual(R.read_rewrite('考えた。\n{"kind": "頼み", "task": "「ゆらぎ食堂の定休日を調べる。」", "sure": "false", "say": "", "ask": "ゆらぎ食堂のことだよね？"}'),
                         {"kind": "頼み", "task": "ゆらぎ食堂の定休日を調べる", "sure": False, "say": "", "ask": "ゆらぎ食堂のことだよね？"})
        self.assertEqual(R.read_rewrite('{"kind": "なし"}')["kind"], "なし")
        r = R.read_rewrite('```json\n{"kind": "頼み", "task": 「ほしくずレーサー」について調べる", "sure": true, "say": 「ほしくずレーサー」のことだね。", "ask": "x」のことだよね？"}\n```')
        self.assertEqual((r["task"], r["say"], r["ask"]), ("ほしくずレーサーについて調べる", "ほしくずレーサーのことだね。", "xのことだよね？"))
        r = R.read_rewrite('{"kind": "頼み", "task": ほのぼのキッチンの人気の動画を調べる", "sure": true, "say": "ほのぼのキッチンの動画、調べてくるね。", "ask": ""}')
        self.assertEqual(r["task"], "ほのぼのキッチンの人気の動画を調べる")
        for bad in ("", "わからない", "{not json}", '{"kind": "頼み", "task": ""}', "[1, 2]"):
            self.assertIsNone(R.read_rewrite(bad), bad)
        m = R.rewrite_request("ルナ", "それ調べて。", "うん、調べてくるね。", [{"role": "user", "content": "海辺のオルゴールって映画"}, {"role": "assistant", "content": "きれいな題名だね"}])
        self.assertIn("ルナ", m[0]["content"])
        self.assertIn("オーナー: 海辺のオルゴールって映画\nルナ: きれいな題名だね\n", m[1]["content"])


if __name__ == "__main__":
    unittest.main()
