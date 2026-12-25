"""What the companion answers by rule (quick.py, weather.py): lines made up here, a small list of places and a forecast
in the form of JMA's JSON; no network. Run: cd server && ../.venv/bin/python -m unittest tests.test_quick (or discover)."""
import datetime as dt
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hearthside import quick, weather  # noqa: E402
from hearthside.testing.quick import AREA, NOW, QuickHouse, area, forecast  # noqa: E402,F401


class Quick(QuickHouse, unittest.TestCase):
    def test_conversation_is_left_alone(self):
        for t in ("昨日の天気よかったね。", "今日はいい天気だね。", "天気がいいから散歩に行こうかな。", "天気の子って映画、見た？", "雨の日は好き？", "明日晴れるといいね。", "明日も寒いのかな。", "天気予報って当たらないよね？",
                  "会議は何時からだっけ？", "何時に起きたの？", "昨日は何時に寝た？", "3分で食べたよ。", "体重を測ってる。", "タイマーが鳴らなかったんだ。", "10分後に出かけるんだ。", "もう十分だよ。", "母が七時に起こしてくれた。",
                  "誕生日は何日？", "雨が降ってきた。", "傘を忘れちゃった。", "時間がないんだ。", "あと少しだね。", "天気が悪いと頭が痛くなるの、なんでかな？", "昨日、雨降ったかな？", "福岡は人が多いね。", "明日、軽井沢に行くんだ。",
                  "五分だけ話そう。", "締め切りは何日だっけ？", "明日何時に起きようかな。", "週末は何しようかな？", "明日は雨みたいだね。", "熱を測ってみたら、38度だった。", "最近、天気どう思う？", "ただいま。", "うん、お願い。", "",
                  "来週の軽井沢の宿、調べておいて。", "タイマーって便利だよね。", "三時間も待ったんだよ。", "あと何分？"):
            self.assertIsNone(self.q.reply(t), t)
        self.assertEqual(self.got, [])  # nothing left the server

    def test_clock(self):
        for t, want in (("今何時？", "今は、午後9時35分だよ。"), ("ねえ、いま何時かな。", "今は、午後9時35分だよ。"), ("今日は何曜日だっけ？", "今日は、12月15日、火曜日だよ。"), ("明日って何日？", "明日は、12月16日、水曜日だよ。"),
                        ("十二月二十五日は何曜日？", "12月25日は、金曜日だよ。"), ("今日疲れたよ。今何時？", "今は、午後9時35分だよ。")):
            self.assertEqual(self.q.reply(t), want, t)

    def test_timers(self):
        for t, s in (("三分測って。", 180), ("10分後に教えて。", 600), ("五分のタイマーかけて。", 300), ("タイマー3分。", 180), ("カップ麺作るから3分計って。", 180), ("二十秒測って", 20), ("一時間半のタイマーをお願い。", 5400), ("三分たったら教えて。", 180)):
            self.q._timers = []
            self.assertIn(quick.RINGS, self.q.reply(t), t)
            self.assertEqual([x["seconds"] for x in self.q.timers()], [s], t)
        self.assertIn("スマホ", self.q.reply("二時間測って。"))
        self.q._timers = []
        self.assertIn("何分", self.q.reply("タイマーかけて。"))
        self.q.reply("七分。")
        self.t += 60
        self.assertEqual(self.q.reply("あと何分？"), "7分のタイマーは、あと6分だよ。")
        x = self.new().timers()[0]  # kept over a restart
        self.assertEqual((x["seconds"], x["left"], x["state"], x["audio"]), (420, 360, "on", None))
        self.t += 360 + quick.LATE_S + 1
        self.assertEqual(self.q.timers()[0]["state"], "missed")
        self.q.end_timer(x["id"], "rung")
        self.assertEqual(self.q.timers(), [])
        self.assertIn("動いているタイマーはない", self.q.reply("タイマー止めて。"))
        self.q.reply("3分測って。")
        self.assertIn("止めた", self.q.reply("タイマー止めて。"))
        self.assertEqual(self.q.timers(), [])
        self.assertEqual(oct(os.stat(self.q.path).st_mode & 0o777), "0o600")

    def test_a_word_before_the_question_is_no_place(self):
        """「了解、明日の天気ってわかる？」 was answered 「了解」の予報は、見つからなかった."""
        self.q.place = "福岡"
        for t in ("了解、明日の天気ってわかる？", "もしもし、明日の天気ってわかる？", "ありがとう、明日の天気は？", "はい、明日の天気って分かる？", "すごい、明日の天気って分かる？", "ええと、明日の天気は？", "ねえねえ、明日の天気は？"):
            r = self.q.reply(t)
            self.assertIn("明日の福岡市は", r or "", t)
            self.assertNotIn("見つからなかった", r, t)
        self.q = self.new()  # no usual place, no place spoken of lately
        self.assertIn("どこの天気", self.q.reply("もしもし、明日の天気ってわかる？"))  # no usual place: it asks, as for 「明日の天気は？」
        for t in ("パリの天気は？", "明日の架空ヶ丘の天気は？", "架空市、明日の天気は？"):  # a place that is not there is still said so (before a comma: a word that looks like a place)
            self.assertIn("見つからなかった", self.new().reply(t), t)
        self.assertEqual(quick.LEAD.sub("", "よしだの天気は？"), "よしだの天気は？")  # a name that begins with an opener is not cut
        self.assertEqual(quick.LEAD.sub("", "はい、3分測って。"), "3分測って。")
        self.assertIn("測るよ", self.new().reply("了解、3分測って。") or "")

    def test_the_servers_own_state_is_answered_through_the_status_port(self):
        class Disk:
            """A Status port (companion_ports.Status) that knows one question: how much disk is free."""
            def __init__(self, state):
                self.state, self.asked = state, []

            def __call__(self):
                self.asked.append(1)
                return self.state

            def kind(self, text):
                return "disk" if "ディスクの空き" in text else None

            def answer(self, kind, state):
                return f"ディスクは、{state['free']}ギガが空いてるよ。"
        st = Disk({"free": 412})
        q = quick.Quick(self.tmp.name, self.w, lambda: self.t, status=st)
        self.assertEqual(q.reply("サーバーのディスクの空き容量"), "ディスクは、412ギガが空いてるよ。")
        self.assertTrue(q.takes("サーバーのディスクの空き容量は？"))
        n = len(st.asked)
        for t in ("メモリはどれくらい？", "スマホの容量がいっぱいなんだ。", "今何時？"):
            r = q.reply(t)  # the time is answered, but the status is not read for it either
            if "何時" not in t:
                self.assertIsNone(r, t)
        self.assertEqual(len(st.asked), n)  # a line about something else never reads the status
        self.assertIsNone(self.q.reply("サーバーのディスクの空き容量は？"))  # no status: the conversation answers (an errand)
        st.state = None  # cannot be read
        self.assertIn("サーバーの様子を読めなかった", q.reply("サーバーのディスクの空き容量は？"))
        broken = Disk(None)
        broken.__class__ = type("Broken", (Disk,), {"__call__": lambda self: 1 / 0})
        self.assertIn("読めなかった", quick.Quick(self.tmp.name, self.w, lambda: self.t, status=broken).reply("サーバーのディスクの空き容量は？"))

    def test_takes_changes_nothing(self):
        for t, want in (("今何時？", True), ("三分測って。", True), ("タイマー止めて。", True), ("明日の軽井沢の天気は？", True), ("昨日の天気よかったね。", False), ("今日は疲れたよ。", False), ("週末は何しようかな？", False)):
            self.assertEqual(self.q.takes(t), want, t)
        self.assertEqual((self.q.timers(), self.got), ([], []))

    def test_waking_is_left_to_the_phone(self):
        for t in ("七時に起こして。", "明日の朝6時に起こしてくれる？", "30分後に起こして。", "3時になったら教えて。", "アラームかけて。"):
            self.assertEqual(self.q.reply(t), quick.PHONE, t)
        self.assertEqual(self.q.timers(), [])

    def test_weather(self):
        r = self.q.reply
        self.assertEqual(r("明日の軽井沢の天気は？"), "明日の軽井沢町は、くもり一時雨。気温は佐久で、最高11度、最低4度。雨の確率は60パーセントだよ。")
        self.assertIn("金曜の軽井沢町は、晴れ時々くもり。", r("金曜は？"))
        self.assertIn("20日の福岡市は、くもり時々晴れ。気温は最高9度、最低6度。", r("二十日の福岡、雨降るかな？"))
        self.assertIn("傘はあったほうがいい", r("明日、福岡で傘いるかな？"))
        self.assertIn("明日の軽井沢町は", r("軽井沢。"))  # a bare place, or day, right after a forecast
        self.assertIn("金曜の軽井沢町は", r("金曜日。"))
        self.assertIsNone(r("軽井沢行きたい。"))
        self.assertIn("作らない", self.q.note("楽しみだな。"))  # the model is told not to make one up, for a while
        self.assertIn("まだ出ていない", r("来月の軽井沢の天気は？"))
        self.assertIn("22日の火曜まで", r("クリスマスの軽井沢の天気は？"))
        self.assertIn("その先は、まだ出ていない", r("来週の軽井沢の天気、調べておいて。"))  # never an errand
        self.assertIn("見つからなかった", r("パリの天気は？"))
        self.assertEqual(sum("data/forecast" in p for p in self.got), 1)
        self.assertEqual({p for p in self.got if "data/forecast" in p}, {"forecast/data/forecast/140000.json"})  # only the office's number goes out

    def test_the_place(self):
        r = self.q.reply
        self.assertIn("どこの天気？", r("明日の天気は？"))
        self.assertIn("明日の福岡市は", r("福岡。"))
        self.q.last_place = (0, None)
        r("明日の天気は？")
        self.assertIsNone(r("そういえば、お腹すいたな。"))  # the question is dropped
        self.assertIsNone(r("福岡。"))
        with self.assertRaises(ValueError):
            self.q.set_place("パリ")
        with self.assertRaises(ValueError):
            self.q.set_place("府中")
        self.q.set_place("軽井沢")
        self.assertIn("今日の軽井沢町は、くもり。", self.new().reply("今日の天気は？"))
        self.assertIn("今日の福岡市は", r("福岡の天気は？"))
        self.assertIn("明日の福岡市は", r("明日は？"))  # going on from it
        self.assertIn("今日の軽井沢町は", r("今日の天気は？"))  # the usual place again
        self.assertIn("東京都と広島県", r("府中の天気は？"))
        self.assertEqual(self.w.places().find("東京の府中"), [("府中市", "130000", "130010")])
        self.q.set_place("")
        self.assertEqual(self.q.view()["place"], "")

    def test_note_and_warm(self):
        self.assertEqual((self.q.note("ただいま。"), self.q.note("今日は何時に寝ようかな。")), ("", ""))
        self.assertIn("作らない", self.q.note("昨日の天気よかったね。"))
        self.q.set_place("軽井沢")
        self.q.warm()
        n = len(self.got)
        self.assertIn("軽井沢町", self.q.reply("今日の天気は？"))
        self.assertEqual(len(self.got), n)  # ready before it was asked
        self.assertEqual((quick.degrees(-4), quick.degrees(0)), ("マイナス4度", "0度"))

    def test_forecast_for_the_conversation(self):
        n = self.q.note
        self.q.reply("明日の軽井沢の天気は？")
        self.assertRegex(n("福岡に出張なんだけど、寒いかな"), "福岡市。今日はくもり、気温は出ていない、雨の確率20パーセント。明日はくもり一時雨、最高10度、最低6度、雨の確率60パーセント。")
        for t in ("何着ていけばいいと思う？", "じゃあ何時ごろがいいかな。"):  # goes on with the place just spoken of
            self.assertIsNone(self.q.reply(t))
            self.assertIn("福岡市。今日は", n(t))
        self.assertRegex(n("軽井沢のほうが雨降りそうだよね"), "軽井沢町。.*（佐久の気温）")
        for t in ("今日はいい天気だね。", "昨日は寒かったね。", "お昼は何食べようかな。", "楽しみだな。"):  # no numbers for small talk
            self.assertNotIn("パーセント", n(t), t)
            self.assertIn("作らない", n(t), t)
        self.t += quick.FOLLOW_S + 1
        self.assertNotIn("パーセント", n("何時ごろがいいかな。"))
        self.assertIn("軽井沢町", n("洗濯物、外に干しても大丈夫かな"))
        self.t += quick.PLACE_S + 1
        self.assertEqual(n("何時ごろがいいかな。"), "")
        self.assertEqual({p for p in self.got if "data/forecast" in p}, {"forecast/data/forecast/140000.json"})

    def test_a_bare_place_goes_on_with_the_weather(self):
        r = self.q.reply
        for t in ("福岡は？", "ふくおか？"):
            self.assertIsNone(r(t))  # not out of the blue
        r("明日の軽井沢の天気は？")
        self.assertIsNone(r("そうなんだ、ありがとう。"))
        for t in ("福岡は？", "じゃあ福岡は？", "ふくおか？", "じゃあ、ふくおかは？", "福岡", "福岡のほうは？", "福岡はどう？"):
            self.assertTrue(self.q.takes(t), t)
            self.assertIn("明日の福岡市は", r(t), t)
        self.assertIn("明後日の福岡市は", r("あさっては？"))
        self.assertIn("明後日の軽井沢町は", r("軽井沢は？"))
        for t in ("福岡の友達は？", "お母さんは？"):
            r("明日の軽井沢の天気は？")
            self.assertIsNone(r(t), t)
        for other in ("今日お寿司食べたんだ。", "新しいゲーム買ったよ。", "今何時？"):  # the talk has moved on
            r("明日の軽井沢の天気は？")
            r(other)
            self.assertFalse(self.q.takes("福岡は？"))
            self.assertIsNone(r("福岡は？"), other)
        r("明日の軽井沢の天気は？")
        self.t += quick.FOLLOW_S + 1
        self.assertIsNone(r("福岡は？"))
        self.q = self.new()  # after a forecast the model spoke of, too; in the evening with no day said, tomorrow
        self.assertIsNone(self.q.reply("軽井沢に出張なんだけど、寒いかな"))
        self.q.note("軽井沢に出張なんだけど、寒いかな")
        self.assertIn("明日の福岡市は", self.q.reply("福岡は？"))

    def test_stations(self):
        r = self.q.reply
        self.q.set_place("軽井沢")
        want = "明日の長堀橋のあたりは、くもり一時雨。気温は福岡で、最高10度、最低6度。雨の確率は60パーセントだよ。"
        for t in ("明日の長堀橋の天気は？", "長堀橋の明日の天気は？", "ながほりばしの明日の天気は？", "明日の長堀橋駅の天気は？"):
            self.assertEqual(r(t), want, t)
        r("明日の軽井沢の天気は？")
        self.assertEqual(r("長堀橋は？"), want)
        self.assertIn("長堀橋のあたり。明日は", self.q.note("明日の長堀橋、寒いかな"))
        self.assertIn("見つからなかった", r("明日の架空ヶ丘の天気は？"))  # never the usual place in its stead
        self.assertIn("明日の軽井沢町は", r("明日の朝の天気は？"))

    def test_forecast_days_and_places(self):
        n = self.q.note
        self.assertIn("どこの？", n("明日も寒いのかな"))  # not いの町
        self.assertIn("どこの？", n("何時ごろがいいかな"))
        self.assertIn("福岡市。明日は", n("福岡だよ"))
        self.q = self.new()
        self.assertEqual(self.q.note("週末、軽井沢に旅行なんだ"), "")
        self.assertRegex(self.q.note("寒いかな"), "軽井沢町。今日は.*明日は.*19日の土曜は.*20日の日曜は")
        self.assertRegex(self.q.note("来月の福岡は寒いかな"), "福岡市の来月の分は、まだ出ていない。.*作らない")
        self.assertRegex(self.q.note("府中は寒いかな"), "東京都、広島県.*聞き返す")
        self.q = self.new()
        self.q.set_place("軽井沢")
        self.assertIn("軽井沢町。明日は", self.q.note("明日、外で走ろうと思うんだ。寒いかな"))


    def test_which_lines_a_forecast_helps(self):
        for t in ("明日、外で走ろうと思うんだ。", "コートいるかな？", "寒かったらどうしよう、大丈夫かな", "昨日より寒くなるかな？", "週末ピクニックに行きたいんだ。", "明日は雨みたいだね。", "沖縄ってこの時期あったかいのかな"):
            self.assertTrue(quick.about_weather(t), t)
        for t in ("今日は寒いね。", "雨の日は好き？", "部屋が寒いんだけどどうしよう", "天気がいいから散歩に行こうかな。", "散歩行ってきたよ", "傘を忘れちゃった。", "服買っちゃった", "外食したいな", "天気が悪いと頭が痛くなるの、なんでかな？",
                  "天気予報って当たらないよね？", "明日の会議、どうしようかな"):
            self.assertFalse(quick.about_weather(t), t)

    def test_forecast_does_not_hold_the_answer_up(self):
        self.q.note("明日の軽井沢は寒いかな")
        k, (at, raw) = next(iter(self.w._cache.items()))
        self.w._cache[k] = (at - weather.FRESH_S - 1, raw)
        gate, get = threading.Event(), self.w.get
        self.w.get = lambda p: (gate.wait(5), get(p))[1]
        self.assertIn("パーセント", self.q.note("傘いるかな"))  # the old one, while a new one is on its way
        gate.set()
        for _ in range(100):
            if self.w._cache[k][0] > at - 1:
                break
            time.sleep(0.01)
        self.assertGreater(self.w._cache[k][0], at - 1)
        self.w._cache.clear()
        gate.clear()
        with mock.patch.object(weather, "TIMEOUT", 0.05):
            self.assertIn("調べられなかった", self.q.note("明日の軽井沢は寒いかな"))
        gate.set()
        self.down = True
        self.q, self.w._cache = self.new(), {}
        self.assertRegex(self.q.note("明日の軽井沢は寒いかな"), "調べられなかった.*作らない|パーセント")

    def test_no_line(self):
        self.down = True
        self.assertEqual(self.q.reply("明日の軽井沢の天気は？"), quick.Quick.NO_LINE)
        self.down = False
        self.assertIn("軽井沢町", self.q.reply("明日の軽井沢の天気は？"))

    def test_every_code_is_spoken(self):
        for c in weather.TELOPS:
            self.assertNotRegex(weather.spoken(c), r"曇|晴(?!れ)|後")
        self.assertRaises(weather.Unavailable, weather.spoken, 999)


class Places(unittest.TestCase):
    """The same place said in different ways (「大阪梅田かな」 was not found, 「大阪梅波だよ」 misheard). The
    stations' and wards' tables are the real ones (stations.tsv, wards.tsv); JMA's list is a small one with their towns."""

    def setUp(self):
        more = {"1320600": area(name="府中市", parent="t"), "1410012": area(name="福岡市南部", kana="ふくおかしなんぶ", parent="y")}
        with mock.patch.dict(AREA["class20s"], more):
            Quick.setUp(self)
            self.w.places()  # read while the larger list is there

    new = Quick.new

    def test_the_end_of_a_spoken_line_is_no_part_of_the_name(self):
        for t in ("大阪梅田", "大阪梅田かな", "大阪梅田だよ", "大阪梅田かも", "大阪梅田です", "大阪梅田だと思う", "大阪梅田駅", "大阪梅田駅かな", "大阪梅田のあたりかな", "おおさかうめだ",
                  "天王寺区", "天王寺区かな", "天王寺区だよ", "大阪市天王寺区", "大阪の天王寺区だよ", "大阪かな", "大阪だよね"):
            q = self.new()
            self.assertIn("どこの天気", q.reply("明日の天気は？"))
            r = q.reply(t)
            self.assertRegex(r or "", r"^明日の(?:大阪梅田のあたり|大阪市天王寺区|大阪市)は、", t)

    def test_asked_with_the_place_in_it(self):
        for t in ("大阪梅田の天気は？", "大阪梅田の明日の天気は？", "明日の大阪梅田の天気は？", "大阪梅田駅の天気、教えて", "天王寺区の天気は？", "明日の天王寺区の天気は？", "大阪市天王寺区の天気は？",
                  "大阪梅田って明日雨降る？", "大阪梅田は明日、傘いる？"):
            r = self.new().reply(t)
            self.assertRegex(r or "", r"(?:大阪梅田のあたり|大阪市天王寺区|大阪市)は、", t)
            self.assertNotIn("見つからなかった", r, t)

    def test_a_name_heard_a_letter_wrong(self):
        q = self.new()
        q.reply("明日の天気は？")
        r = q.reply("大阪梅波だよ")  # 大阪市 (the city) is in it; 大阪梅田 and 大阪難波 are a letter apart: it asks
        self.assertIn("どっちかな", r)
        for n in ("大阪市", "大阪梅田", "大阪難波"):
            self.assertIn(n, r)
        self.assertRegex(q.reply("大阪梅田だよ") or "", r"^明日の大阪梅田のあたりは、")
        q = self.new()
        q.reply("明日の天気は？")
        q.reply("大阪梅波だよ")
        self.assertRegex(q.reply("大阪難波の方") or "", r"^明日の大阪難波のあたりは、")  # not 大阪市, which is in it
        q = self.new()
        q.place = "大阪梅田"  # the usual place: the one a letter apart is taken for it
        self.assertRegex(q.reply("明日の大阪梅波の天気は？") or "", r"^明日の大阪梅田のあたりは、")
        q.place = ""
        q.last_place = (self.t, ("大阪梅田のあたり", "140000", "140010"))  # or the one just spoken of
        self.assertRegex(q.reply("大阪梅波の天気は？") or "", r"大阪梅田のあたりは、")
        self.assertRegex(self.new().reply("福岡市内の天気は？") or "", r"福岡市は、")  # a name with more after it, and nothing a letter apart: as before

    def test_names_that_end_like_a_spoken_line(self):
        q = self.new()
        q.reply("明日の天気は？")
        self.assertRegex(q.reply("ふくおか") or "", r"^明日の福岡市は、")
        q = self.new()
        q.reply("明日の天気は？")
        self.assertEqual(q.reply("架空ヶ丘かな"), "「架空ヶ丘」がどこか、分からなかった。市や町の名前で言ってみて。")  # said without the かな

    def test_the_question_again_is_no_place(self):
        """「明日の天気を教えて」, said again after 「どこの天気？」, was looked up whole as a place."""
        q = self.new()
        for _ in range(2):
            self.assertIn("どこの天気", q.reply("明日の天気を教えて"))
        self.assertRegex(q.reply("大阪梅田") or "", r"^明日の大阪梅田のあたりは、")

    def test_here_is_the_owner_s_place(self):
        """「ここの周辺の天気」 got 「分からない」 and 「この周辺の天気」 was looked up as 「周辺」."""
        q = self.new()
        self.assertRegex(q.reply("この周辺の天気は？") or "", r"「ここ」がどこか、まだ知らない")
        self.assertRegex(q.reply("大阪梅田") or "", r"^今日の大阪梅田のあたりは、")  # what the place asked for is answered with
        q.set_place("大阪梅田")
        for line in ("ここの周辺の天気", "この周辺の天気は？", "この辺の明日の天気は？", "近くの天気を教えて", "家の周りの天気どう？", "こっちの明日の天気は？", "この近くは明日雨降る？"):
            with self.subTest(line=line):
                self.assertRegex(q.reply(line) or "", r"大阪梅田のあたりは、")
        q.reply("福岡の天気は？")  # the last one spoken of is not 「ここ」
        self.assertRegex(q.reply("ここの天気は？") or "", r"大阪梅田のあたりは、")
        self.assertRegex(q.reply("大阪梅田の近くの天気は？") or "", r"大阪梅田のあたりは、")

    def test_where_one_lives_is_asked_to_be_the_usual_place(self):
        """「大阪梅田に住んでいる。『ここの周辺』は大阪梅田のこと」 got 「分かった」 from the model, and nothing was kept."""
        q = self.new()
        self.assertEqual(q.reply("大阪梅田に住んでいる。これから「ここの周辺」と言ったら大阪梅田のことと理解して"), "大阪梅田に住んでるんだね。天気の場所を大阪梅田にしておこうか？")
        self.assertEqual(q.home, "大阪梅田")
        self.assertIn("大阪梅田にしたよ", q.reply("うん、お願い"))
        self.assertEqual((q.place, q.home), ("大阪梅田", ""))
        self.assertRegex(q.reply("この周辺の天気は？") or "", r"大阪梅田のあたりは、")
        self.assertIn("天気の場所も大阪梅田", q.reply("ここは大阪梅田だよ"))
        # said and not answered: kept, and 「ここ」 is there while nothing is set on the screen
        q = self.new()
        q.set_place("")  # the same folder: nothing set on the screen this time
        self.assertIn("天王寺区に住んでるんだね", q.reply("今は天王寺区に住んでるんだ"))
        self.assertIsNone(q.reply("それより、お腹すいたな"))
        self.assertRegex(q.reply("ここの天気は？") or "", r"大阪市天王寺区は、")
        self.assertEqual(self.new().home, "天王寺区")  # kept in quick.json (the server only)
        # a no forgets it
        q = self.new()
        q.reply("家は大阪梅田の近くなんだ")
        self.assertIn("そのまま", q.reply("いや、いいよ"))
        self.assertEqual((q.place, q.home), ("", ""))
        # not where the owner lives
        q = self.new()
        for line in ("友達が福岡に住んでる", "前は福岡に住んでた", "福岡に住みたいな", "どこに住んでるの？", "ここは寒いね", "ルナちゃんはどこに住んでるの？"):
            with self.subTest(line=line):
                self.assertIsNone(q.reply(line))
                self.assertEqual(q.home, "")

    def test_the_usual_place_may_be_a_station_or_a_ward(self):
        self.assertEqual(self.q.set_place("大阪梅田")["place"], "大阪梅田")
        self.assertRegex(self.q.reply("明日の天気は？") or "", r"^明日の大阪梅田のあたりは、")
        self.q.set_place("天王寺区")
        self.assertRegex(self.q.reply("明日の天気は？") or "", r"^明日の大阪市天王寺区は、")
        with self.assertRaises(ValueError):
            self.q.set_place("架空ヶ丘")

    def test_casual_weather_questions_without_question_mark(self):
        """A casual weather question with no ？ is still the weather's (it used to fall through to the LLM)."""
        q = self.new()
        self.assertIn("まだ知らない", q.reply("明日のこのあたりの天気わかるかな") or "")
        q.set_place("大阪梅田")
        for line in ("明日のこのあたりの天気わかるかな", "このあたりの天気ってどうだっけ", "明日の天気わかる", "今日の天気分かる",
                     "明日の天気ってどうかな", "今日の天気なんだろう", "今日の天気知ってる"):
            with self.subTest(line=line):
                self.assertRegex(q.reply(line) or "", r"大阪梅田のあたりは、")
        # 「そして。」 (STT for 「そうして。」) is accepted for setting the usual place
        q = self.new()
        q.set_place("")
        self.assertIn("にしておこうか", q.reply("住んでるのは大阪梅田だよ") or "")
        self.assertIn("大阪梅田にしたよ", q.reply("そして。") or "")
        # asking about weather capability is not a weather query
        self.assertIsNone(q.reply("ルナもタイマーとか天気って使えるの？"))



if __name__ == "__main__":
    unittest.main()
