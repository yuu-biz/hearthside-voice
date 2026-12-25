"""頼みごとの見分けの規則（server/hearthside/errand_rules.py）の試験を型ごとに分けたもの。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hearthside import errand_rules as R, errand_taken as T  # noqa: E402


class AnswerRules(unittest.TestCase):
    """確認への同意・拒否（answer_of）。"""

    def test_yes(self):
        cases = (
            "うん、お願い。", "はい。", "調べて。", "やって。", "任せた。", "しといて。",
            "進めて。", "やっといて。", "うん、任せるよ。", "お願いしてもいい？",
            "そうして。", "そして。", "買っておいて。", "いいよ。",
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(R.answer_of(text), "yes")

    def test_no(self):
        cases = ("いや、いいや。", "やっぱりやめとく。", "大丈夫。", "うん、でもやっぱりやめとく。", "しなくていいよ。", "違うよ。", "いいや。")
        for text in cases:
            with self.subTest(text=text):
                self.assertEqual(R.answer_of(text), "no")

    def test_neither(self):
        cases = (
            "ところで明日は早いんだ。", "うん、どこに残るの？", "そういえばさ、昨日ね。",
            "そうなんだ。", "やってもだめかな。", "調べても出てこないんだよ。",
            "誰がやるの？", "そして明日も行こう",
        )
        for text in cases:
            with self.subTest(text=text):
                self.assertIsNone(R.answer_of(text))


class TakeBackRules(unittest.TestCase):
    """すぐ引き受けた頼みごとの取りやめ・訂正（is_take_back）。"""

    def test_explicit_cancel(self):
        for text in ("あ、やっぱりいいや。", "やっぱりやめて。", "さっきのはキャンセル。", "もういらない。", "調べなくていいよ。", "あ、やっぱりそれ、なしで。", "やっぱり今のはやめとく。"):
            with self.subTest(text=text):
                self.assertTrue(R.is_take_back(text, lines=0))

    def test_wrong_only_within_two_lines(self):
        self.assertTrue(R.is_take_back("違う違う、植物園の休みを調べて。", lines=0))
        self.assertTrue(R.is_take_back("いや、違う。", lines=1))
        self.assertFalse(R.is_take_back("いや、違う。", lines=2))

    def test_non_cancel_and_long_lines(self):
        self.assertFalse(R.is_take_back("やっぱりいいよね、晴れの日は。", lines=0))
        self.assertFalse(R.is_take_back("やっぱりいいや。" + "あ" * 60, lines=0))


class AlarmRules(unittest.TestCase):
    """アラーム・タイマーの拒否（ALARM）。"""

    def test_alarm_requests(self):
        for text in ("七時に起こしてくれる？", "五分のタイマーかけて。", "アラームお願い。", "三分後に教えて。", "明日、起こしてほしいな。"):
            with self.subTest(text=text):
                self.assertTrue(R.ALARM.search(text))

    def test_not_alarm(self):
        for text in ("明日の朝なんだけど、早く起きたいんだ。", "今朝、アラームが鳴らなかったんだ。", "問題を起こしてしまった。", "母が七時に起こしてくれた。"):
            with self.subTest(text=text):
                self.assertFalse(R.ALARM.search(text))


class RiskyRules(unittest.TestCase):
    """外に出る・戻せない操作（RISKY -> NOTE_RISKY）。"""

    def test_risky_requests(self):
        for text in ("切手を買っておいて。", "来週で予約しておいて。", "母にメールを送っといてくれる？", "古い写真、消しといて。", "音量の設定を変えてほしい。", "ホテルの予約、お願い。", "安いのを調べて予約しといて。"):
            with self.subTest(text=text):
                self.assertTrue(R.RISKY.search(text))
                note, status = R.classify_note(text)
                self.assertEqual((note, status), (R.NOTE_RISKY, True))

    def test_safe_requests(self):
        for text in ("買う前に値段を調べておいて。", "予約の取り方を調べて。", "送り方をまとめておいて。", "メールの下書き、作っといて。", "母に写真を送ってあげたら喜んでくれた。", "傘を買ってきたよ。", "部屋の模様替えで棚の場所を変えたんだ。"):
            with self.subTest(text=text):
                self.assertFalse(R.RISKY.search(text))


class LookupAndPreludeRules(unittest.TestCase):
    """調べもの（LOOKUP / BARE_LOOKUP）と予告（PRELUDE）。"""

    def test_direct_lookup(self):
        self.assertEqual(R.classify_note("京都の宿を調べて。"), (R.NOTE_GO, True))
        self.assertEqual(R.classify_note("草津までの行き方を調べておいてほしいな。"), (R.NOTE_GO, True))

    def test_bare_lookup_uses_previous_topic(self):
        for text in ("ちょっと調べてみてくれる？", "じゃあ、それ調べて。", "調べといて。"):
            with self.subTest(text=text):
                note, status = R.classify_note(text)
                self.assertEqual((note, status), (R.NOTE_GO + R.NOTE_BARE, True))
        note, _ = R.classify_note("桜の見ごろ、調べて。")
        self.assertNotIn(R.NOTE_BARE, note)

    def test_prelude_does_not_take_on_immediately(self):
        note, status = R.classify_note("ゲームの攻略をちょっと調べてもらおうと思ってて。")
        self.assertEqual((note, status), (R.NOTE_PRELUDE, True))
        self.assertNotIn(R.NOTE_GO, note)


class FreshAndFactRules(unittest.TestCase):
    """最新情報（fresh -> NOTE_FRESH）、外の具体的事実（FACT_LOOK -> NOTE_FACT）、普通の質問（PLAIN_ASK -> NOTE_KNOW）。"""

    def test_fresh_queries(self):
        for text in ("最近の宇宙開発のニュースで面白そうなの一つ挙げて。", "今日のニュースは？", "昨日のニュース教えて。", "最近のおすすめの映画ある？", "最新のスマホって何？", "今週の新作ゲーム、何かある？", "宇宙関連で最近何かあった？", "最近の宇宙開発の動向を教えて。"):
            with self.subTest(text=text):
                self.assertTrue(R.fresh(text))
                self.assertEqual(R.classify_note(text), (R.NOTE_FRESH, True))

    def test_not_fresh(self):
        for text in ("最近忙しいんだよね。", "最近どう？", "ニュース見た？", "今日は疲れたな。", "しりとりしよう。", "昨日のニュースで言ってたんだけど、猫が可愛かった。", "お話を聞かせて。", "カレーの作り方を教えて。", "最近何かあった？", "最近、仕事関連で疲れてる？"):
            with self.subTest(text=text):
                self.assertFalse(R.fresh(text))

    def test_external_fact_note(self):
        note, status = R.classify_note("市営キャンプ場の利用許可ってどこで入手できるか、詳しく手順を教えて。")
        self.assertEqual((note, status), (R.NOTE_FACT, False))

    def test_plain_question_note(self):
        self.assertEqual(R.classify_note("あの店、何時までかな。"), (R.NOTE_KNOW, False))
        self.assertEqual(R.classify_note("カレーの作り方を教えて。"), ("", True))


class PlayAndMetaRules(unittest.TestCase):
    """その場の創作・遊び（PLAY / MAKE_HERE）と、場所・能力・確認への返事。"""

    def test_play_stays_in_reply(self):
        for text in ("海の底の話が聞きたい。", "羊の話、作って。"):
            with self.subTest(text=text):
                self.assertEqual(R.classify_note(text), (R.NOTE_HERE, False))

    def test_where_and_can_look(self):
        self.assertIn(R.NOTE_WHERE, R.classify_note("頼みごとってどこに残るの？")[0])
        self.assertIn(R.NOTE_WHERE, R.classify_note("調べた結果はどこで見られる？")[0])
        self.assertIn(R.NOTE_CAN_LOOK, R.classify_note("ルナって調べものできるの？")[0])
        self.assertIn(R.NOTE_CAN_LOOK, R.classify_note("自分で調べられる？")[0])

    def test_files_where(self):
        """2026-12-21: 「画像はこのチャットに出る」と、無い道を作って答えた。"""
        for text in ("画像ができたらどこに出るの？", "作った絵はここに表示される？", "ファイルってどこで見られる？", "動画も送られてくる？"):
            with self.subTest(text=text):
                self.assertIn(R.NOTE_FILES_WHERE, R.classify_note(text)[0])
        for text in ("図書館はどこ？", "写真を撮るのが好き。", "今日は絵を描いた。"):
            with self.subTest(text=text):
                self.assertNotIn(R.NOTE_FILES_WHERE, R.classify_note(text)[0])

    def test_asks_how_forms(self):
        """2026-12-21: 「頼んでたこと」が当たらず、終わった頼みを動いているように答えた。"""
        for text in ("頼んでたことってどうなった？", "頼んでることある？", "前に頼んでいた件は？", "他に何か頼んでたっけ？", "他にも頼みごとあった？"):
            with self.subTest(text=text):
                self.assertTrue(R.ASKS_HOW.search(text))
        self.assertFalse(R.ASKS_HOW.search("今日は寒いね。"))

    def test_offer_agreement_notes(self):
        self.assertEqual(R.classify_note("そして。", "ごめん、それは分からないや。調べてこようか？"), (R.NOTE_AGREE_LOOKUP, True))
        self.assertEqual(R.classify_note("そうして。", "ごめん、それは分からないや。調べてこようか？"), (R.NOTE_AGREE_LOOKUP, True))
        self.assertEqual(R.classify_note("そして。", "何かお話しようか？"), (R.NOTE_AGREE_OFFER, True))
        self.assertEqual(R.classify_note("そして。", "今日はいい天気だね。"), ("", True))

    def test_worker_away_and_asked_and_dropped(self):
        self.assertEqual(R.classify_note("京都の宿を調べて。", worker_near=False), (R.NOTE_AWAY, True))
        self.assertEqual(R.classify_note("今日のニュースは？", worker_near=False), (R.NOTE_AWAY, True))
        self.assertEqual(R.classify_note("今日は寒いね。", worker_near=False), ("", True))
        self.assertEqual(R.classify_note("うーん、どうかな。", asked=True), (R.NOTE_ASKED, True))
        self.assertIn("取りやめた", R.classify_note("今日は寒いね。", dropped="宿を調べる")[0])


class ModelOfferRules(unittest.TestCase):
    """モデルの返事が引き受けか確認かの判定（errand_taken.decide / alike / read）。"""

    def test_taken_and_offer_patterns(self):
        for reply in ("京都の宿を調べてくるね。", "うん、まとめておくね。できたら知らせるね。", "お知らせの下書き、作っておくね。", "空き容量、見てくるね。", "鶴の折り方、書き留めておくね。"):
            with self.subTest(reply=reply):
                self.assertEqual(T.decide("調べて。", reply), "go")
        for reply in ("切手を買う、だね。進めておこうか？", "頼みごとに書いておこうか？"):
            with self.subTest(reply=reply):
                self.assertEqual(T.decide("切手を買っておいて。", reply), "ask")
        for reply in ("裏の係に渡して、一覧に残るよ。終わったら声で知らせるね。", "調べてみたらおもしろそうだね。", "それは分からないや。", "ずっと待ってるね。"):
            with self.subTest(reply=reply):
                self.assertIsNone(T.decide("なるほど。", reply))

    def test_an_offer_first_is_not_taken_on(self):
        # 「調べてこようか？…教えてくれたら探してくるよ」 offered (the yes to it is wanted's); an offer after a take-on does not undo it
        self.assertIsNone(T.decide("行き先は、あとで調べてもらおうと思ってるんだ。", "行き先、調べてこようか？どんな場所がいいか教えてくれたら、探してくるよ。"))
        self.assertEqual(T.decide("こもれび珈琲を調べといて。", "うん、調べてくるね。ついでに近くのお店も調べてこようか？"), "go")

    def test_make_here_and_thanks_suppressed(self):
        self.assertIsNone(T.decide("冬の朝をテーマに、詩を作って読んでみて。", "よし、わたしが作ってみるよ。"))
        self.assertEqual(T.decide("冬の詩の名作を調べて", "冬の詩の名作を調べてくるね。"), "go")
        self.assertIsNone(T.decide("了解", "了解だよ。調べてくるから、ちょっと待っててね。", live_taken=True))
        self.assertEqual(T.decide("うん", "今日の円の値段を調べてくるね。", live_taken=False), "go")

    def test_the_same_errand_said_again(self):
        """同じ頼みの言い直しは同じ、数の違いは別、1 字違い・足した物・することの違いは言葉だけでは決めない（モデルに聞く）。"""
        for a, b in (("猫の絵を作る", "猫の絵を作る"), ("猫の絵を作る", "猫の絵を作成する"), ("お知らせの下書きを作る", "お知らせの下書きを書く"),
                     ("近くの本屋さんを調べる", "大阪梅田の近くの本屋さんを探す"), ("来週の京都の天気を調べる", "京都の天気を調べる"),
                     ("近くのお菓子のお店を調べる", "大阪梅田の近くのお菓子屋さんを探す")):
            with self.subTest(a=a, b=b):
                self.assertIs(R.same_errand(a, b), True)
                self.assertIs(R.same_errand(b, a), True)
        for a, b in (("新しいスマホ16の値段を調べる", "新しいスマホ17の値段を調べる"), ("京都の天気を調べる", "桜の見ごろを調べる"), ("京都の天気を調べる", "東京の天気を調べる")):
            with self.subTest(a=a, b=b):
                self.assertIs(R.same_errand(a, b), False)
        for a, b in (("猫の絵を作る", "鳥の絵を作る"), ("鳥の絵を作成する", "犬の絵を作成する"), ("猫の絵を作る", "猫と鳥の絵を作る"), ("猫の絵を作る", "猫の絵本を作る"),
                     ("東京の宿を調べる", "東京の宿を予約する"), ("来週の土曜日の京都の天気を調べる", "来週の土曜日の東京の天気を調べる"),
                     ("駅前ののんびり食堂の営業時間を調べる", "駅前ののんびり植頭の営業時間を調べる"), ("明日の京都の天気を調べる", "京都の明日の天気を調べる")):
            with self.subTest(a=a, b=b):
                self.assertIsNone(R.same_errand(a, b))
                self.assertIsNone(R.same_errand(b, a))

    def test_the_models_word_on_the_same_errand(self):
        for text, same in (("同じ", True), ("「同じ」", True), (" 同じ。", True), ("別", False), ("「別」", False), ("", False), ("同じではない", False), ("別（同じではない）", False)):
            with self.subTest(text=text):
                self.assertIs(R.read_same(text), same)
        asked = R.same_request("猫の絵を作る", "鳥の絵を作る")[-1]["content"]
        self.assertIn("前の頼み: 猫の絵を作る", asked)
        self.assertIn("今の頼み: 鳥の絵を作る", asked)

    def test_alike_and_read(self):
        self.assertTrue(R.alike("近くの本屋さんを調べる", "大阪梅田の近くの本屋さんを探す"))
        self.assertFalse(R.alike("京都の天気を調べる", "桜の見ごろを調べる"))
        self.assertIsNone(R.read("なし", ""))
        self.assertEqual(R.read("「来週の京都の天気を調べる」。", ""), "来週の京都の天気を調べる")


if __name__ == "__main__":
    unittest.main()
