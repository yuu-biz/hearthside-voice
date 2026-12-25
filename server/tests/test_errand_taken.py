"""What she said and what is written down agree (errand_taken.decide, 2026-12-24: 「〇〇を作って、送る前に確かめて」 was answered
「やっておくね」 and nothing was written). Every way to ask is tried with every way to take it on, and with the replies that do not."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C, errand_taken as T, errands as E  # noqa: E402

ASKS = (  # something to do outside the talk, most with a condition; the things and the verbs are deliberately of all kinds
    "買い物リストを作って、送る前に確かめて。", "旅行のしおりを作って、送る前に見せて。", "猫の絵を作って、できたら見せてね。", "お礼の文を書いて、送る前に確認させて。",
    "町内会のお知らせを作って、出す前に一回見せてくれる？", "写真を整理しておいて。", "来月の予定表を作っといてくれない？", "引っ越しの段取りを組んでおいてほしいな。",
    "会議の議事録を清書して、配る前に確かめてね。", "部屋の寸法を図に起こしてもらえる？", "レシピを三つ選んで、表にしておいて。", "名刺のデザインを考えて、印刷する前に見せて。",
    "歌詞カードを直しておいてくれる？", "この前の写真をアルバムにして、送る前に確認して。", "自己紹介の文、整えといて。", "招待状をこしらえて、出す前に声をかけて。",
    "動画に字幕を付けておいて。", "お弁当の献立を一週間分組んで。", "猫の絵、お願い。", "壁紙を用意してくれると、あ、用意しておいて。", "古い日記をデータに起こしといて。",
    "請求書のひな形を作ってください。", "プレゼンの資料を仕上げて、送る前に確かめて。", "読書会の案内を作って送って。でも送る前に確かめて。", "お店の候補を五つ挙げておいて。",
    "母に送る手紙の下書きを作って、送る前に読ませて。", "庭の手入れの計画を立てておいてくれるかな。", "じゃあ、しおりのほう頼むね。", "スライドを作って、出す前に確かめてくれたら助かる。", "写真の整理、任せた。", "チラシ、作れる？送る前に確かめてほしい。")
TAKES = ("やっておくね。", "うん、やっておくね。できたら知らせるね。", "わかった、作っておくね。送る前に確かめてもらうね。", "了解！作っとくね。", "任せて、用意しておくね。", "うん、進めておくよ。",
         "オッケー、やっとくね。", "いいよ、仕上げておくから、待っててね。", "うん、やってくるね。", "了解。できたら見せるね。", "わかった、作るね。送る前に確認するね。", "任せて！", "うん、いいよ。できたら知らせるね。",
         "はーい、整えておきますね。", "うん、作ってくるね。", "もちろん。終わったら声をかけるね。", "わかった、まずは下書きを作っておくね。")
NOT_TAKES = ("ごめん、それはできないんだ。", "どんな感じがいい？", "いつまでに要るのかな？", "もう少しくわしく教えてくれる？", "何色がいいか教えてくれたら、作っておくね。")


class Decide(unittest.TestCase):
    def test_every_way_to_take_it_on_is_written(self):
        self.assertGreaterEqual(len(ASKS), 20)
        for line in ASKS:
            for reply in TAKES:
                with self.subTest(line=line, reply=reply):
                    self.assertEqual(T.decide(line, reply), "go")

    def test_a_refusal_or_a_question_is_not(self):
        for line in ASKS:
            for reply in NOT_TAKES:
                with self.subTest(line=line, reply=reply):
                    self.assertIsNone(T.decide(line, reply))

    def test_asked_first_waits_for_the_yes(self):
        for line in ASKS:
            with self.subTest(line=line):
                self.assertEqual(T.decide(line, "それを送る、だね。進めておこうか？"), "ask")

    def test_another_one_while_the_first_is_under_way(self):
        """「鳥の絵もお願い」 right after 「猫の絵を作って」 was taken for a word about the first, and lost."""
        for line in ASKS + ("鳥の絵もお願い。", "あと、しおりも頼むね。", "それと、招待状もお願いね。"):
            with self.subTest(line=line):
                self.assertEqual(T.decide(line, "うん、やっておくね。", live_taken=True), "go")
        for line in ("なるほど、案内人って誰？どこにいるの？", "花火大会っていつ？", "駅前のパン屋ってどこにあるの？", "この曲、誰が歌ってるの？", "映画はいつまでやってるの？"):
            with self.subTest(line=line):  # a question with a thing of its own, promised to be looked up
                self.assertEqual(T.decide(line, "調べてくるね。分かったら知らせるね。", live_taken=True), "go")
        for line in ("よろしくね。", "うん、お願い。", "ありがとう、助かる。", "楽しみにしてるね。", "それでお願い。", "誰がやるの？", "いつごろ終わる？", "任せた。",
                     "それって誰が調べてくれるの？", "結果はどこで見られる？"):
            with self.subTest(line=line):
                self.assertIsNone(T.decide(line, "うん、やっておくね。", live_taken=True))

    def test_what_is_said_of_the_talk_itself_promises_nothing(self):
        for line, reply in (("明日、面接なんだ。", "応援してるね。ずっと待ってるね。"), ("好きな色は青だよ。覚えておいて。", "青だね、覚えておくね。"), ("ちょっと待ってて。", "うん、待ってるね。"),
                            ("昨日のことは内緒にしておいて。", "うん、内緒にしておくね。"), ("何か話してくれる？", "うん、じゃあ昨日のことを話してみるね。"), ("これからははるって呼んで。", "わかった、はるって呼ぶね。"),
                            ("聞いて、いいことあったんだ。", "いいよ、聞かせて。"), ("見て、雪だよ。", "わあ、きれいだね。"), ("カレーを作って食べたよ。", "いいね、おいしそうだね。"), ("なんだか眠いな。", "少し休んだら元気になってくるよ。"),
                            ("冬の詩を作って。", "うん、作ってみるね。雪の朝、息が白い。"), ("やめておいて。", "わかった、やめておくね。"), ("がんばって。", "うん、頑張ってみるよ。"), ("わたしの名前、覚えてる？", "もちろん、覚えてるよ。"),
                            ("今日は寒いね。短く返事して。", "本当だね、今日は冷え込む気がするよ。温かい飲み物を飲んだほうがいいよ。"),
                            ("これからここって言ったら、駅の北側って理解してくれる？", "うん、分かったよ。北側のことだね。"), ("今日は寒いね。", "あたたかくしてね。")):
            with self.subTest(line=line):
                self.assertIsNone(T.decide(line, reply))

    def test_done_in_the_reply_itself_is_no_errand(self):
        self.assertIsNone(T.decide("買い物リストを作って。", "うん、いいよ。卵と牛乳、それから食パンだね。玉ねぎも足しておくといいかも。"))
        self.assertIsNone(T.decide("自己紹介の文を短く書いて。", "いいよ。「はじめまして、本が好きな会社員です。」でどうかな？"))

    def test_a_promise_to_a_line_that_asked_nothing_is_read_again(self):
        self.assertEqual(T.decide("明日の資料、まだできてないんだよね。", "じゃあ、構成を用意しておくね。"), "go")  # by TAKEN's verbs
        self.assertEqual(T.decide("明日の資料、まだできてないんだよね。", "じゃあ、構成を並べておくね。"), "maybe")
        self.assertEqual(T.decide("その件、代わりの道具でやるように", "了解、そうするように係に伝えておくね。"), "maybe")  # nobody asked for it plainly: read again

    def test_a_longer_yes_to_the_question(self):
        line = "うん、それでいいよ、でも送る前に一回だけわたしにも読ませてほしいかな"
        self.assertEqual(T.decide(line, "わかった、送る前に見せるね。", pending=True), "go")
        self.assertIsNone(T.decide("ところで、明日は雪かな。", "そうかもね。", pending=True))

    def test_where_the_promise_ends(self):
        self.assertEqual(T.promise_end("うん、やっておくね。ほかに"), len("うん、やっておくね。"))
        self.assertEqual(T.promise_end("うん、調べてくるね。何を"), len("うん、調べてくるね。"))
        self.assertIsNone(T.promise_end("うん、やっておくね"))
        self.assertIsNone(T.promise_end("うん、覚えておくね。"))


class Conversation(unittest.TestCase):
    """The same through a turn: a fake head says the reply, and the errand is on the list (or she says that it cannot be)."""
    def make(self, reply, back=None, **settings):
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        self.head = H.Head(reply=reply, back=back)
        self.addCleanup(self.head.stop)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True, "rewrite": bool(back), **settings}
        c = self.comp = C.Companion(H.house(data, s, head=self.head.url), lambda *a: None, voice_cmd=H.VOICE, stt_cmd=H.EARS)
        self.addCleanup(c.stop, "test over")
        c.start()
        t0 = time.time()
        while c.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(c.state, "ready", c.error)
        c.errands.worker_at = time.time()
        return c

    def say(self, line):
        self.comp.turn(line, lambda e: None, voice=True, tasks_ok=True)
        if self.comp.errand_thread:
            self.comp.errand_thread.join(10)

    def test_each_way_to_ask_is_on_the_list(self):
        c = self.make(["うん、", "やっておくね。"])
        for line in ASKS:
            with self.subTest(line=line):
                c.errands.items, c.errands._taken, c.errands._pending = [], None, None
                self.say(line)
                self.assertEqual([t["heard"] for t in c.errands.items], [line])

    BACK = '{"kind": "%s", "task": "%s", "sure": %s, "say": "", "ask": "%s"}'

    def test_the_back_stage_may_say_a_promise_was_none(self):
        c = self.make(["じゃあ、", "並べておくね。"], self.BACK % ("なし", "", "true", ""))
        self.say("本棚がいっぱいなんだよね。")
        self.assertEqual((c.errands.items, c.errands.taken), ([], None))
        self.say("本棚の写真を並べておいて。")  # asked for: what she said is kept, whatever the back stage makes of it
        self.assertEqual(len(c.errands.items), 1)

    def test_a_question_nobody_answers_does_not_lose_it(self):
        c = self.make(["うん、", "やっておくね。"], self.BACK % ("頼み", "こもれび珈琲のチラシを作る", "false", "こもれび珈琲のことだよね？"))
        self.say("こもれび古備のチラシを作っておいて。")
        self.assertEqual(c.errands.items, [])
        c.reading_until = 0.0
        c.tell_news(lambda e: None)  # asked
        e = c.errands
        self.assertIsNone(e.reply("今日は寒いね。"))
        self.assertIsNone(e.reply("雪も降りそう。"))
        self.assertEqual([t["text"] for t in e.items], ["こもれび珈琲のチラシを作る"])

    def test_nor_when_nothing_is_said_after_it(self):
        c = self.make(["うん、", "やっておくね。"], self.BACK % ("頼み", "こもれび珈琲のチラシを作る", "false", "こもれび珈琲のことだよね？"))
        self.say("こもれび古備のチラシを作っておいて。")
        c.errands._pending["t"] -= E.PENDING_S + 1
        c.errands.news()
        self.assertEqual([t["text"] for t in c.errands.items], ["こもれび珈琲のチラシを作る"])

    def test_what_the_house_cannot_do_is_taken_back(self):
        c = self.make(["うん、", "やっておくね。"], worker=False, worker_can=[])
        self.say("母にメールを送っておいて。")
        self.assertEqual(c.errands.items, [])
        self.assertEqual([n["text"] for n in c.errands.news()], [T.CANNOT])


if __name__ == "__main__":
    unittest.main()
