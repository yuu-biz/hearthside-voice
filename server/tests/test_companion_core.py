"""The companion's own parts on a house of fakes (fake_house.py): sentence splitting, what is read aloud, the history and
its summary, the profiles, how a line ends, the sound of listening. Nothing of the host is started or read.

Run: cd server && ../.venv/bin/python -m unittest discover -s tests -v
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C  # noqa: E402

class Text(unittest.TestCase):
    def test_sentences_come_out_as_soon_as_they_end(self):
        s = C.Sentences()
        self.assertEqual(s.feed("おかえり、今日も"), [])
        self.assertEqual(s.feed("お疲れさま。"), [])  # 。 at the end of the buffer: a 」 or ！ may still follow
        self.assertEqual(s.feed("温かいお茶"), ["おかえり、今日もお疲れさま。"])
        self.assertEqual(s.feed("を淹れるね！ "), ["温かいお茶を淹れるね！"])
        self.assertEqual(s.feed("ゆっくりしてて"), [])
        self.assertEqual(s.flush(), [" ゆっくりしてて"])

    def test_short_sentence_waits_for_the_next(self):
        s = C.Sentences()
        self.assertEqual(s.feed("うん。そうだね、わかるよ。で"), ["うん。そうだね、わかるよ。"])
        self.assertEqual(s.flush(), ["で"])

    def test_closing_bracket_stays_with_its_sentence(self):
        s = C.Sentences()
        self.assertEqual(s.feed("「また明日ね。」って言ったの。そ"), ["「また明日ね。」", "って言ったの。"])

    def test_first_piece_may_end_at_a_comma(self):
        s = C.Sentences()
        self.assertEqual(s.feed("短い、"), [])
        self.assertEqual(s.feed("けど明日のプレゼンのことを考えると、少し"), ["短い、けど明日のプレゼンのことを考えると、"])
        self.assertEqual(s.feed("緊張するね、ほんとに。そう"), ["少し緊張するね、ほんとに。"])  # only the first piece

    def test_first_piece_may_end_after_a_particle(self):
        s = C.Sentences(first_comma_chars=6, first_phrase_chars=8)
        out = []
        for ch in "今日は会社で会議が三つもあってちょっと疲れちゃった。でも晩ご飯は楽しみだよ。おわり":
            out += s.feed(ch)
        self.assertEqual(out, ["今日は会社で会議が", "三つもあってちょっと疲れちゃった。", "でも晩ご飯は楽しみだよ。"])  # only the first piece
        s = C.Sentences(first_comma_chars=6, first_phrase_chars=8)
        self.assertEqual(s.feed("おかえりなさい、今日はね"), ["おかえりなさい、"])  # a comma, once 6 long
        s = C.Sentences(first_comma_chars=6, first_phrase_chars=8)
        self.assertEqual(s.feed("それは本当によかったね。あ"), ["それは本当によかったね。"])  # a short sentence: no cut inside it
        s = C.Sentences(first_comma_chars=6, first_phrase_chars=8)
        self.assertEqual(s.feed("今日は会社で会議が三"), [])  # wait: a 、 or 。 may follow at once
        self.assertEqual(s.feed("つもあって"), ["今日は会社で会議が"])

    def test_one_piece_at_a_time(self):
        s, out = C.Sentences(), []
        for ch in "雨の日は少し苦手かな。でも、きみと一緒なら平気だよ！最後":
            out += s.feed(ch)
        self.assertEqual(out, ["雨の日は少し苦手かな。", "でも、きみと一緒なら平気だよ！"])

    def test_speakable_drops_marks(self):
        self.assertEqual(C.speakable("*にっこり笑う* おかえり😊"), "おかえり")
        self.assertEqual(C.speakable("（小声で）ないしょだよ。"), "ないしょだよ。")
        self.assertEqual(C.speakable("- **大事**なこと"), "大事なこと")
        self.assertEqual(C.speakable("😊！"), "")
        self.assertEqual(C.speakable("……。"), "")


class ReaderTest(unittest.TestCase):
    def test_text_in_speech_out(self):
        class FakeVoice:
            def __init__(self):
                self.said = []

            def speak(self, text, out, seed, ref=None, steps=None):
                self.said.append((text, os.path.basename(out), seed))
                self.steps = getattr(self, "steps", []) + [steps]
                if "だめ" in text:
                    raise C.CompanionError("tts_failed", "fake")
                return {"seconds": 1.0, "synth_s": 0.1}
        v, ev = FakeVoice(), []
        rd = C.Reader(v, "/nowhere", "x3", 10, ev.append)
        for piece in ["こんにちは、今日は", "いい天気ですね。😊", "だめな文です。", "*手を振る*", "またね"]:  # the last two: one sentence
            rd.feed(piece)
        r = rd.finish()
        self.assertEqual([x[0] for x in v.said], ["こんにちは、今日はいい天気ですね。", "だめな文です。", "またね"])
        self.assertEqual([(x[1], x[2]) for x in v.said], [("x3-0.wav", 10), ("x3-1.wav", 11), ("x3-2.wav", 12)])
        self.assertEqual([e["text"] for e in ev if e["type"] == "sentence"], ["こんにちは、今日はいい天気ですね。😊", "だめな文です。", "*手を振る*またね"])
        self.assertEqual([e["spoken"] for e in ev if e["type"] == "sentence"], [True, True, True])
        self.assertEqual([e["type"] for e in ev if e["type"] in ("audio", "tts_error")], ["audio", "tts_error", "audio"])
        self.assertEqual((r["sentences"], r["audio_seconds"]), (3, 2.0))
        self.assertEqual(v.steps, [None, None, None])
        v2 = FakeVoice()
        rd = C.Reader(v2, "/nowhere", "x4", 10, [].append, s={**C.DEFAULTS, "first_steps": 24})
        rd.feed("ひとつめ。ふたつめ。")
        rd.finish()
        self.assertEqual(v2.steps, [24, None])  # fewer steps for the first piece only
        self.assertIsNotNone(r["first_audio_s"])


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.h = C.History(self.tmp, "oldchar")
        self.c = {"id": "oldchar", "name": "はるか", "system": "あなたは「はるか」。", "max_tokens": 400}

    def test_turns_fold_and_reset(self):
        for i in range(4):
            self.h.add_turn(f"質問{i}", f"答え{i}", {"prompt_tokens": 100 * (i + 1), "completion_tokens": 10})
        self.assertEqual(self.h.state["context_tokens"], 410)
        self.assertEqual(len(self.h.foldable(1)), 6)
        self.assertEqual(self.h.foldable(4), [])
        self.h.fold(6, "- 友だちはさくら")
        self.assertEqual([m["content"] for m in self.h.state["messages"]], ["質問3", "答え3"])
        sysmsg = self.h.messages(self.c, "次")[0]["content"]
        self.assertIn("友だちはさくら", sysmsg)
        self.assertTrue(sysmsg.startswith("あなたは「はるか」。"))
        self.assertEqual(self.h.messages(self.c, "次")[-1], {"role": "user", "content": "次"})
        # a new History reads the same state; the log keeps everything, the summary too
        h2 = C.History(self.tmp, "oldchar")
        self.assertEqual(h2.state["summary"], "- 友だちはさくら")
        roles = [r["role"] for r in h2.tail()]
        self.assertEqual(roles.count("user"), 4)
        self.assertEqual(roles[-1], "summary")
        self.assertEqual(oct(os.stat(h2.path).st_mode & 0o777), "0o600")
        self.assertEqual(oct(os.stat(h2.dir).st_mode & 0o777), "0o700")
        h2.reset()
        self.assertEqual(h2.state["messages"], [])
        self.assertEqual(h2.state["summary"], "")
        self.assertEqual(h2.tail(), [])
        self.assertTrue(any(f.startswith("state-") for f in os.listdir(h2.dir)))

    def test_the_old_name_does_not_come_back(self):
        """Renamed: what the model reads says the name of today, the files stay as they were."""
        self.h.add_turn("はるか、おはよう", "おはよう。はるかだよ。", {})
        self.h.add_turn("うん", "はるかも元気だよ。", {}, voice=True)
        self.h.fold(2, "- はるかと散歩の約束をした")
        c = {**self.c, "name": "ルナ", "system": "あなたは「ルナ」。", "former_names": ["はるか"]}
        seen = json.dumps(self.h.messages(c, "ねえ") + C.summary_request(c, self.h, self.h.state["messages"], 600), ensure_ascii=False)
        self.assertNotIn("はるか", seen)
        self.assertIn("ルナと散歩の約束をした", seen)
        self.assertIn("ルナも元気だよ。", seen)
        with open(self.h.path, encoding="utf-8") as f:
            self.assertIn("はるかと散歩", f.read())

    def test_summary_request_and_cleaning(self):
        self.h.add_turn("友だちのさくらは紅茶が好き", "いいね", {})
        req = C.summary_request(self.c, self.h, self.h.state["messages"], 600)
        self.assertIn("ユーザー: 友だちのさくらは紅茶が好き", req[0]["content"])
        self.assertIn("はるか: いいね", req[0]["content"])
        self.assertIn("600 字以内", req[0]["content"])
        self.assertEqual(C.clean_summary("```\n- a\n\n- b\n```", 100), "- a\n- b")
        self.assertLessEqual(len(C.clean_summary("\n".join("- " + "あ" * 50 for _ in range(30)), 200)), 250)

    def test_a_former_id_s_folder_becomes_the_profile_s(self):
        """oldchar (a name meant for a while) -> luna. The folder is renamed whole, its files unopened, and the
        old path still reads the same files."""
        base = tempfile.mkdtemp(dir=self.tmp)
        old = os.path.join(base, "companion", "oldchar")
        os.makedirs(os.path.join(old, "audio"))
        with open(os.path.join(old, "log.jsonl"), "w") as f:
            f.write("{}\n")
        said = []
        c = {"id": "luna", "former_ids": ["oldchar"]}
        C.move_former(base, c, said.append)
        new = os.path.join(base, "companion", "luna")
        self.assertTrue(os.path.isfile(os.path.join(new, "log.jsonl")))
        self.assertEqual(os.readlink(old), "luna")
        self.assertTrue(os.path.isfile(os.path.join(old, "log.jsonl")))  # the former path reads the same files
        C.move_former(base, c, said.append)  # again: nothing to do
        self.assertEqual(len(said), 1)
        both = tempfile.mkdtemp(dir=self.tmp)
        for d in ("oldchar", "luna"):
            os.makedirs(os.path.join(both, "companion", d))
        C.move_former(both, c, said.append)  # both there: the profile's is used, the other left alone
        self.assertTrue(os.path.isdir(os.path.join(both, "companion", "oldchar")) and not os.path.islink(os.path.join(both, "companion", "oldchar")))
        self.assertIn("both there", said[-1])
        h = C.History(base, "luna")
        self.assertEqual(h.dir, new)

    def test_character_file(self):
        self.assertEqual(C.DEFAULTS["profile"], "luna")  # the bundled one (examples/house/profiles/luna); the tests talk with their fixture of that id
        c = C.load_character(C.profile_path({**C.DEFAULTS, "profile": "luna"}, H.Places(None)), H.REPO)
        self.assertEqual(c["id"], "luna")
        self.assertEqual(C.profile_path({"profile": "luna", "profile_file": ""}, H.Places(None)), "server/tests/fixtures/profiles/luna")  # the folder (A7)
        self.assertEqual(C.profile_path({"profile": "luna", "profile_file": ""}, H.Places(None, root="/nowhere")), "server/tests/fixtures/profiles/luna.yaml")  # no folder: the file of the years before
        self.assertEqual(C.profile_path({"profile": "luna", "profile_file": "etc/x.yaml"}, H.Places(None)), "etc/x.yaml")  # a path wins (talk-eval's --character)
        with self.assertRaises(ValueError):
            C.profile_path({"profile": "../x", "profile_file": ""}, H.Places(None))
        with self.assertRaises(ValueError) as e:  # the key before 2026-12-17 is refused, not ignored
            C.profile_path({"profile": "luna", "character": "etc/x.yaml"}, H.Places(None))
        self.assertIn("profile", str(e.exception))
        self.assertIn("1〜2 文", c["system"])
        self.assertTrue(c["voice_caption"])
        p = os.path.join(self.tmp, "bad.yaml")
        with open(p, "w") as f:
            f.write("id: ../x\nname: a\nsystem: b\n")
        with self.assertRaises(ValueError):
            C.load_character(p, H.REPO)


class Characters(unittest.TestCase):
    def test_the_profiles_there_are_and_what_each_may_set(self):
        self.assertEqual(C.profile_stems(H.Places(None)), ["luna", "mio"])
        luna = C.load_character("server/tests/fixtures/profiles/luna", H.REPO)
        mio = C.load_character("server/tests/fixtures/profiles/mio", H.REPO)
        self.assertEqual((luna["speed"], luna["eq"]), (1.0, []))  # nothing set: the voice is not touched
        self.assertEqual((mio["id"], mio["name"]), ("mio", "ミオ"))
        self.assertTrue(1.05 <= mio["speed"] <= 1.10)
        self.assertEqual([(b["type"], b["freq"], b["gain_db"]) for b in mio["eq"]], [("peak", 4000.0, -3.0), ("highshelf", 8000.0, 3.0)])
        self.assertIn("ミオ", mio["system"])
        self.assertNotIn("{name}", mio["system"])

    def test_a_bad_speed_or_eq_is_refused(self):
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        for extra in ("speed: 3", "speed: fast", "eq: [{type: peak, freq: 4000}]", "eq: [{type: lowpass, freq: 4000, gain_db: 1}]", "eq: x"):
            p = os.path.join(d, "x.yaml")
            with open(p, "w", encoding="utf-8") as f:
                f.write(f"id: x\nname: x\nsystem: x\n{extra}\n")
            with self.assertRaises(ValueError, msg=extra):
                C.load_character(p, H.REPO)

    def test_active_profile_is_kept_and_only_a_real_one(self):
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d, True)
        self.assertIsNone(C.active_profile(d, H.Places(None)))
        os.makedirs(os.path.join(d, "companion"))
        for text, want in (('{"profile": "mio"}', "mio"), ('{"profile": "nobody"}', None), ('{"profile": "../luna"}', None), ("not json", None)):
            with open(os.path.join(d, "companion", C.ACTIVE), "w") as f:
                f.write(text)
            self.assertEqual(C.active_profile(d, H.Places(None)), want)


class Sooner(unittest.TestCase):
    """2026-12-15: how a line ends, the sound of listening, taking back, errands."""

    def test_ending(self):
        for t, want in (("昨日さ、駅前で。", "open"), ("今日のお昼なんだけど。", "open"), ("えっと。", "open"), ("映画を見たから。", "open"),
                        ("高校の友達に会ったんだ。", "done"), ("ただいま。", "done"), ("何がいいと思う？", "done"), ("ちょっと待って。", "done"),
                        ("教えて。", "done"), ("こんにちは。", "done"), ("今日は寒いね。", "done"), ("カレー。", "unsure"), ("うん。", "unsure")):
            self.assertEqual(C.ending_of(t), want, t)

    def test_reaction_kind(self):
        for t, want in (("来週、友達と温泉に行くんだ。", ("hear", None)), ("お散歩はどこに行くのが好き？", ("think", None)), ("ただいま。", (None, "greeting")),
                        ("うん、そう。", (None, "short")), ("おばあちゃんが亡くなったんだ。", (None, "heavy")), ("最近あんまり眠れないんだよね。", (None, "heavy")),
                        ("今日はちょっと疲れちゃった。", (None, "heavy")), ("ちょっと待って。", (None, "stop")), ("カレー。", (None, "short")), ("カレーだよ。", ("hear", None))):
            self.assertEqual(C.reaction_kind(t), want, t)
        self.assertEqual(C.reaction_kind("カレーだよ。", 7), (None, "short"))

    def test_reaction_rules_and_reasons(self):
        comp, log = C.Companion.__new__(C.Companion), []
        comp.s, comp.state, comp.logf, comp.said = {**C.DEFAULTS}, "ready", log.append, []
        comp.reacted, comp.react_run, comp.react_why, comp.react_counts = (None, ""), 0, None, {}
        comp.voice_ref = lambda private, make=True: (None, "v")
        comp.call = C.Call("ルナ")
        comp.reacts = ("v", {"hear": [{"text": "うん。", "url": "a"}, {"text": "へえ。", "url": "b"}]})
        with tempfile.TemporaryDirectory() as d:
            comp.history, comp.errands, comp.quick = C.History(d, "x"), C.errands.Errands(d), C.quick.Quick(d)
            self.assertIsNone(comp.reaction_for("明日の京都の天気はどう？"))  # answered at once
            self.assertEqual(comp.react_why, "quick_reply")
            got = []
            for i in range(8):
                r = comp.reaction_for("友達と温泉に行くんだ。")
                got.append(r and r["text"])
                if r:
                    comp.reacted_with(r["text"])
                else:
                    self.assertEqual(comp.react_why, "run")
                    comp.react_run = 0  # as turn() does
                comp.history.add_turn("x", "y", {})
            self.assertEqual([bool(x) for x in got], [True, True, True, False] * 2)
            self.assertTrue(all(a != b for a, b in zip(got, got[1:])))
            self.assertIsNone(comp.reaction_for("友達と温泉に行くんだ。", playing=True))
            self.assertEqual(comp.react_why, "over_voice")
            self.assertIsNone(comp.reaction_for("どこに行くのが好き？"))
            self.assertEqual(comp.react_why, "not_made")
            comp.errands.pending = {"text": "x", "heard": "x", "t": time.time()}
            self.assertIsNone(comp.reaction_for("それでお願いしたいな。"))
            self.assertEqual(comp.react_why, "quick_reply")
            comp.reacted_with("うん。", "late")
        self.assertEqual(comp.react_counts, {"played": 6, "not_played_late": 1})
        self.assertFalse([x for x in log if "温泉" in x or "うん" in x])  # names of rules only

    def test_take_back(self):
        with tempfile.TemporaryDirectory() as d:
            h = C.History(d, "x")
            h.add_turn("ただいま。", "おかえり。", {})
            h.add_turn("昨日さ、駅前で。", "駅前？", {})
            self.assertFalse(h.take_back("ただいま。"))
            self.assertTrue(h.take_back("昨日さ、駅前で。"))
            self.assertEqual([m["content"] for m in h.state["messages"]], ["ただいま。", "おかえり。"])
            self.assertEqual([r["content"] for r in h.tail()], ["ただいま。", "おかえり。"])

    def test_echo_is_two_sentences_at_most(self):
        said = ["明日は晴れるといいね。", "わたしも会いたいな。", "寒いのは苦手かも。", "のんびりするのかな。"]
        self.assertGreaterEqual(C.echo_score("寒いのは苦手かも。のんびりする", said), 0.9)
        self.assertLess(C.echo_score("明日も寒いのかな", said), 0.6)  # bits of several sentences

    def test_ahead_reads_the_cut_reply(self):
        comp = C.Companion.__new__(C.Companion)
        from hearthside.companion.parts import Table
        comp.s, comp.with_llm, comp.state = {**C.DEFAULTS}, True, "ready"
        comp.parts = Table(comp.s)  # what the settings mean: the house's head, which reads ahead
        comp.over, comp.turn_id, comp.writing, comp.summarizing, comp.summary_stop = 0.0, "t1", False, False, None
        comp.live = [{"role": "user", "content": "季節は？"}, {"role": "assistant", "content": "春だよ。夏もいいね。"}]  # not in the history yet
        got, comp.turn_lock = [], threading.Lock()
        comp._read_ahead = lambda voice, ms=None: got.append(ms)
        with tempfile.TemporaryDirectory() as d:
            comp.history = C.History(d, "x")
            comp.history.add_turn("ただいま。", "おかえり。", {})
            comp.ahead(["春だよ。"])
            for _ in range(100):
                if got:
                    break
                time.sleep(0.01)
            self.assertEqual([m["content"] for m in got[0]], ["ただいま。", "おかえり。", "季節は？", "春だよ。"])
            self.assertTrue(got[0][-1]["cut"])
            self.assertEqual(len(comp.history.state["messages"]), 2)  # the conversation itself is as it was
            self.assertNotIn("cut", comp.history.state["messages"][-1])
            comp.prime(True)  # the turn given up ends: what was read ahead stays in the slot
            self.assertEqual(len(got), 1)
            comp.ahead(None)  # it was an aizuchi: the conversation as it is
            for _ in range(100):
                if len(got) > 1:
                    break
                time.sleep(0.01)
            self.assertEqual(got[1], None)

    def test_wait_gets_a_fixed_answer(self):
        for t, want in (("ちょっと待って。", "wait"), ("えーいえ、ちょっと待ってね。", "wait"), ("ちょっと待って、ごめんね。", "wait"), ("ちょっと待っててください。", "wait"),
                        ("少し静かにしててくれる？ 考えごとしたいから。", "quiet"), ("うーん、ちょっと考えさせて。", "think"),
                        ("三十分も待ってたのに来なくてさ。", None), ("待って、それって何の話？", None), ("電車を待ってるよ。", None), ("何を待ってるの？", None),
                        ("友だちに待ってって言われた。", None), ("一緒に献立を考えてくれる？", None)):
            self.assertEqual(C.hold_of(t), want, t)

    def test_a_stuck_reply_is_cut(self):
        self.assertEqual(C.unstick("しりとりだね。" + "ご、" * 8), "しりとりだね。ご、ご、")
        for x in ("うんうん、そうだね。", "わあああああああああああ"[:8], "ええと……………………", "すごーーーーーーーーーーい"):
            self.assertIsNone(C.unstick(x), x)

    def test_talk_eval_checks(self):
        from hearthside import talk_eval as E
        want = {"start": True, "min": 4}
        self.assertEqual(E.check(want, "いいよ。じゃあ始めるね。", "none"), ["前置きだけ"])
        self.assertEqual(E.check(want, "むかしね。猫がいたんだ。魚をとったよ。おしまい。", "none"), [])
        self.assertEqual(E.check({"max": 2, "ask": False}, "うん。どうしたの？", "none"), ["質問で終わる"])
        self.assertEqual(E.check({"errand": "pending"}, "分かったよ。", "none"), ["頼みごと:none"])
        want = {"errand": "written", "task": "ゆらぎ食堂", "task_none": "商道", "noask": True, "heard": "食堂"}
        self.assertEqual(E.check(want, "うん、調べてくるね。", "written", "ゆらぎ食堂の定休日を調べる", "ゆらぎ食堂の定休日を調べてもらうね。"), [])
        self.assertEqual(E.check(want, "何を調べたらいいかな？", "written", "ゆらぎ商道の定休日を調べる"), ["頼みの中身", "頼みの中身に誤り", "余計な聞き返し", "伝えていない"])
        self.assertEqual(E.check(want, "うん。", "none"), ["頼みごと:none", "伝えていない"])  # nothing written: its wording is not looked at
        rows = [{"kind": "省略", "want": want, "bad": b, "reply": "うん。", "question": False, "sentences": 1, "same_head": False, "overlap": 0, "flags": [],
                 "first_piece_s": 1.0, "prompt_tokens": 1, "errand": "written", "errand_s": 2.0, "second": "", "second_s": None} for b in ([], ["伝えていない"], ["頼みの中身"])]
        s = E.summary(rows)
        self.assertEqual((s["errand_ok_pct"], s["told_pct"], s["second_pct"], s["errand_median_s"]), (67, 67, 0, 2.0))

    def test_errand_words(self):
        E = C.errands
        self.assertEqual([E.answer_of(x) for x in ("うん、お願い。", "はい。", "いや、いいや。", "やっぱりやめとく。", "大丈夫。", "ところで明日は早いんだ。")],
                         ["yes", "yes", "no", "no", "no", None])
        for t, want in (("七時に起こしてくれる？", True), ("五分のタイマーかけて。", True), ("アラームお願い。", True), ("三分後に教えて。", True), ("明日、起こしてほしいな。", True),
                        ("明日の朝なんだけど、早く起きたいんだ。", False), ("今朝、アラームが鳴らなかったんだ。", False), ("問題を起こしてしまった。", False), ("母が七時に起こしてくれた。", False)):
            self.assertEqual(bool(E.ALARM.search(t)), want, t)
        yes = ("調べて。", "やって。", "任せた。", "しといて。", "進めて。", "やっといて。", "うん、任せるよ。", "お願いしてもいい？", "そうして。", "買っておいて。", "いいよ。")
        self.assertEqual([x for x in yes if E.answer_of(x) != "yes"], [])
        no = ("うん、でもやっぱりやめとく。", "しなくていいよ。", "違うよ。", "いいや。")
        self.assertEqual([x for x in no if E.answer_of(x) != "no"], [])
        neither = ("うん、どこに残るの？", "そういえばさ、昨日ね。", "そうなんだ。", "やってもだめかな。", "調べても出てこないんだよ。", "誰がやるの？")
        self.assertEqual([x for x in neither if E.answer_of(x)], [])
        risky = ("切手を買っておいて。", "来週で予約しておいて。", "母にメールを送っといてくれる？", "古い写真、消しといて。", "音量の設定を変えてほしい。", "ホテルの予約、お願い。", "安いのを調べて予約しといて。")
        self.assertEqual([x for x in risky if not E.RISKY.search(x)], [])
        safe = ("買う前に値段を調べておいて。", "予約の取り方を調べて。", "送り方をまとめておいて。", "メールの下書き、作っといて。", "母に写真を送ってあげたら喜んでくれた。", "傘を買ってきたよ。", "部屋の模様替えで棚の場所を変えたんだ。")
        self.assertEqual([x for x in safe if E.RISKY.search(x)], [])
        took = ("京都の宿を調べてくるね。", "うん、まとめておくね。できたら知らせるね。", "お知らせの下書き、作っておくね。", "空き容量、見てくるね。", "鶴の折り方、書き留めておくね。")
        self.assertEqual([x for x in took if not E.TAKEN.search(x) or E.OFFER.search(x)], [])
        chat = ("裏の係に渡して、一覧に残るよ。終わったら声で知らせるね。", "調べてみたらおもしろそうだね。", "それは分からないや。", "切手を買う、だね。進めておこうか？", "ずっと待ってるね。")
        self.assertEqual([x for x in chat if E.TAKEN.search(x)], [])
        self.assertEqual([bool(E.OFFER.search(x)) for x in ("切手を買う、だね。進めておこうか？", "進めておくね。", "進めておいていい？")], [True, False, True])
        for t in ("最近の宇宙開発のニュースで面白そうなの一つ挙げて。", "今日のニュースは？", "昨日のニュース教えて。", "最近のおすすめの映画ある？", "最新のスマホって何？", "今週の新作ゲーム、何かある？"):
            self.assertTrue(E.fresh(t), t)
        for t in ("最近忙しいんだよね。", "最近どう？", "ニュース見た？", "今日は疲れたな。", "しりとりしよう。", "昨日のニュースで言ってたんだけど、猫が可愛かった。", "お話を聞かせて。", "カレーの作り方を教えて。"):
            self.assertFalse(E.fresh(t), t)
        self.assertIsNone(E.read("なし", ""))
        self.assertEqual(E.read("「来週の京都の天気を調べる」。", ""), "来週の京都の天気を調べる")


if __name__ == "__main__":
    unittest.main()
