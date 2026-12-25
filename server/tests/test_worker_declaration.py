"""What the house's worker does (T1, 2026-12-21): the settings worker, worker_can and worker_results. A house with no worker takes
nothing on (she says what she cannot do, and answers what she knows as what she knows); a worker that does not make files does not
get a request for a picture; the part of the rules about errands ({{errands}} in RULES.md) is made from the same settings."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C, errand_rules as R  # noqa: E402
from hearthside.companion import character_files as F  # noqa: E402

EXAMPLE = os.path.join(H.REPO, "examples", "house", "profiles")


class Rules(unittest.TestCase):
    def test_the_kind_of_a_request(self):
        for text, kind in (("京都の宿を調べて", "lookup"), ("最近のニュースを教えて", "lookup"), ("この記事をまとめて", "write"),
                           ("議事録の下書きを書いて", "write"), ("ロゴの画像を作って", "make"), ("絵を描いて", "make"),
                           ("友だちにメールを送って", "act"), ("明日の予約をして", "act"), ("桃太郎の話をして", None), ("俳句を作って", None),
                           ("そうして", None), ("今日は寒いね", None)):
            with self.subTest(text=text):
                self.assertEqual(R.kind_of(text), kind)

    def test_no_worker_takes_nothing_on(self):
        for text, kind in (("京都の宿を調べて", "lookup"), ("ロゴの画像を作って", "make"), ("明日の予約をして", "act"), ("この記事をまとめて", "write")):
            with self.subTest(text=text):
                self.assertEqual(R.classify_note(text, can=()), (R.NOTE_NONE[kind], False))
        self.assertEqual(R.classify_note("調べものってできる？", can=())[0], R.NOTE_CAN_LOOK_NONE)
        self.assertIn(R.NOTE_NO_FILES, R.classify_note("画像はどこに出るの？", can=())[0])
        self.assertEqual(R.classify_note("今日は寒いね", can=()), ("", True))
        self.assertEqual(R.classify_note("そうして。", "それは分からないや。調べてこようか？", can=(), worker_near=False), (R.NOTE_NONE["lookup"], False))
        self.assertNotIn(R.NOTE_AWAY, R.classify_note("それ、お願い", can=(), worker_near=False)[0])  # nothing is written down to wait

    def test_a_worker_that_does_not_make_files(self):
        self.assertEqual(R.classify_note("ロゴの画像を作って", can=("lookup", "write")), (R.NOTE_NONE["make"], True))
        self.assertEqual(R.classify_note("京都の宿を調べて", can=("lookup", "write")), R.classify_note("京都の宿を調べて"))  # as before

    def test_the_part_of_the_rules(self):
        none = R.house_errands(())
        self.assertIn("係がいない", none)
        self.assertNotIn("裏の係", none)
        some = R.house_errands(("lookup", "write"), "このページの一覧")
        self.assertIn("係にできること: 調べもの・比べもの、まとめ・下書き。", some)
        self.assertIn("画像などのファイルを作ること", some)  # what it cannot do
        self.assertIn("このページの一覧で状態と結果を見られる", some)
        self.assertNotIn("1 回だけ確認", some)
        self.assertNotIn("絵を作ってくるね", some)
        every = R.house_errands(R.KINDS)
        self.assertIn("1 回だけ確認", every)
        self.assertIn("「〇〇の絵を作ってくるね。できたら知らせるね。」", every)
        self.assertIn("「調べてこようか？」と申し出る", every)
        self.assertNotIn("裏の係にもできないこと", every)
        write = R.house_errands(("write",))
        self.assertIn("「〇〇をまとめてくるね。できたら知らせるね。」", write)
        self.assertNotIn("調べてこようか", write)

    def test_the_others_of_the_house(self):
        self.assertEqual(R.house_others([]), "")
        one = R.house_others([("ソラ", "元気で明るい女の子。")])
        self.assertTrue(one.startswith("- 同じアプリの中で切り替えられるもう一人のコンパニオンに「ソラ」がいる。ソラのことは知っていて、ソラは元気で明るい女の子。"), one)
        two = R.house_others([("ソラ", ""), ("ミオ", "物知り")])
        self.assertIn("ほかのコンパニオンに「ソラ」、「ミオ」がいる。", two)
        self.assertIn("ミオは物知り。", two)
        self.assertNotIn("ソラは", two)


class Bundled(unittest.TestCase):
    """The bundled characters (examples/house/profiles): the default luna and the example sora. Text only (their voices are
    made from captions: docs/voice-recipe.md), their dictionaries of mishearings empty, and nothing of a house in them."""

    def test_the_default_is_the_bundled_luna(self):
        self.assertEqual(C.DEFAULTS["profile"], "luna")
        for cid, name in (("luna", "ルナ"), ("sora", "ソラ")):
            folder = os.path.join(EXAMPLE, cid)
            self.assertEqual(F.check_character(folder), [], cid)
            c = C.load_character(C.profile_path({"profile": cid, "profile_file": ""}, H.Places(None, profiles=EXAMPLE)), H.REPO)
            self.assertEqual((c["id"], c["name"], c["voice"]), (cid, name, ""))
            self.assertTrue(c["voice_caption"] and c["lock_text"], cid)
            self.assertFalse(c.get("voice_file") or c["heard_call"] or c["heard_fix"] or c["heard_words"] or c["former_ids"], cid)
            self.assertNotIn("{name}", c["system"])
            self.assertIn(f"「{name}」", c["system"])
            self.assertEqual(sorted(os.listdir(folder)), ["MEMORY.md", "SOUL.md", "character.yaml"], cid)

    def test_no_voice_or_picture_is_bundled(self):
        for top, _dirs, files in os.walk(os.path.join(H.REPO, "examples")):
            for f in files:
                self.assertNotRegex(f.lower(), r"\.(wav|mp3|ogg|flac|pt|gguf|safetensors|png|jpe?g|webp)$", os.path.join(top, f))


class Slot(unittest.TestCase):
    def test_errands_is_the_houses_slot(self):
        c = F.read_folder(os.path.join(EXAMPLE, "sora"))
        self.assertIn("[[errands]]", c["system"])
        self.assertEqual(F.check_character(os.path.join(EXAMPLE, "sora")), [])
        with tempfile.TemporaryDirectory() as d:
            h = C.History(d, "sora")
            c["name"] = "ソラ"
            self.assertNotIn("[[", h.system_prompt(c))  # no slots given: the line is left out
            h.slots = {"errands": R.house_errands(())}
            self.assertIn("係がいない", h.system_prompt(c))

    def test_others_is_the_houses_slot_and_names_the_rest(self):
        """Two characters in a house whose HOUSE.md has {{others}}: each one's text names the other (by its name and about), never itself."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        shutil.copytree(EXAMPLE, os.path.join(d, "profiles"))
        shutil.rmtree(os.path.join(d, "profiles", "luna"))  # two of them: sora and riku
        riku = os.path.join(d, "profiles", "riku")
        shutil.copytree(os.path.join(d, "profiles", "sora"), riku)
        with open(os.path.join(riku, "character.yaml"), encoding="utf-8") as f:
            y = f.read()
        import re
        y = re.sub(r"(?m)^id: .*$", "id: riku", y)
        y = re.sub(r"(?m)^name: .*$", "name: リク", y) + "\nabout: 物知りで落ち着いた男の子\n"
        with open(os.path.join(riku, "character.yaml"), "w", encoding="utf-8") as f:
            f.write(y)
        self.assertEqual(F.check_character(riku), [])
        c = F.read_folder(riku)
        self.assertIn("[[others]]", c["system"])
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        head = H.Head(reply=["うん。"])
        self.addCleanup(head.stop)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True, "rewrite": False, "profile": "sora"}
        comp = C.Companion(H.house(data, places=H.Places(data, s, head=head.url, root=d, profiles="profiles")), lambda *a: None, voice_cmd=H.VOICE, stt_cmd=H.EARS)
        self.addCleanup(comp.stop, "test over")
        sora = comp.history.system_prompt(comp.character)
        self.assertIn("もう一人のコンパニオンに「リク」がいる。リクのことは知っていて、リクは物知りで落ち着いた男の子。", sora)
        self.assertNotIn("「ソラ」がいる", sora)
        self.assertIn("「ソラ」がいる", errands_others(comp, "riku"))

    def test_texts_without_it_are_as_before(self):
        c = F.read_folder(os.path.join(H.REPO, H.PROFILES, "luna"))
        self.assertNotIn("[[errands]]", c["system"])

    def test_the_errand_examples_are_sent_only_with_a_worker(self):
        """SOUL.md's 「# 頼みごとの例」 stands as [[errand_examples]]: with a worker it is sent (in the house's words); without one it is not,
        so a character who takes errands on in its examples does not take them on in a house that has nobody to do them."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        shutil.copytree(EXAMPLE, os.path.join(d, "profiles"))
        soul = os.path.join(d, "profiles", "sora", "SOUL.md")
        with open(soul, encoding="utf-8") as f:
            text = f.read()
        examples = "# 頼みごとの例\n相手「桜の見ごろ、調べておいて。」→「桜の見ごろだね、調べてくるね。」\n相手「それって誰が調べるの？」→「裏の係だよ。」\n"
        with open(soul, "w", encoding="utf-8") as f:
            f.write(text.replace("# 決まりの差し込み", examples + "\n# 決まりの差し込み"))
        folder = os.path.join(d, "profiles", "sora")
        self.assertEqual(F.check_character(folder), [])
        c = C.load_character(folder, d)
        self.assertIn("[[errand_examples]]", c["system"])
        self.assertNotIn("調べてくるね", c["system"])
        self.assertEqual(c["errand_examples"], examples.strip())
        for worker, want in ((True, True), (False, False)):
            data = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, data, True)
            head = H.Head(reply=["うん。"])
            self.addCleanup(head.stop)
            s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True, "rewrite": False,
                 "profile": "sora", "worker": worker, "errand_words": {"裏の係": "裏の手伝い"}}
            comp = C.Companion(H.house(data, places=H.Places(data, s, head=head.url, root=d, profiles="profiles")), lambda *a: None, voice_cmd=H.VOICE, stt_cmd=H.EARS)
            self.addCleanup(comp.stop, "test over")
            sent = comp.history.system_prompt(comp.character)
            self.assertNotIn("[[", sent)
            self.assertEqual("# 頼みごとの例" in sent, want, worker)
            self.assertEqual("「裏の手伝いだよ。」" in sent, want, worker)
            self.assertNotIn("裏の係だよ", sent)
            self.assertLess(sent.index("# 話し方の例"), sent.index("# 頼みごとの例") if want else len(sent))


def errands_others(comp, me):
    return comp.house_slots({"id": me})["others"]


class House(unittest.TestCase):
    def make(self, reply, **settings):
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data, True)
        self.head = H.Head(reply=reply)
        self.addCleanup(self.head.stop)
        s = {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True, "rewrite": False,
             "profile": "sora", **settings}
        places = H.Places(self.data, s, head=self.head.url, root=os.path.dirname(EXAMPLE), profiles="profiles")
        self.comp = C.Companion(H.house(self.data, places=places), lambda *a: None, voice_cmd=H.VOICE, stt_cmd=H.EARS)
        self.addCleanup(self.comp.stop, "test over")
        self.comp.start()
        t0 = time.time()
        while self.comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(self.comp.state, "ready", self.comp.error)
        self.comp.errands.worker_at = time.time()
        return self.comp

    def say(self, text):
        c = self.comp
        c.turn(text, lambda e: None, voice=True, tasks_ok=True)
        if c.errand_thread:
            c.errand_thread.join(10)
        return [b for b in self.head.chats if b.get("stream") and b["messages"][0]["role"] == "system"][-1]

    def test_no_worker(self):
        c = self.make(["うん、", "京都の宿を調べてくるね。"], worker=False)
        sent = self.say("京都の宿を調べて")
        self.assertIn("係がいない", sent["messages"][0]["content"])
        self.assertIn(R.NOTE_NONE["lookup"], sent["messages"][-1]["content"])
        self.assertEqual((c.errands.items, c.errands.pending, c.errands.taken), ([], None, None))  # even though the reply took it on

    def test_a_worker_that_does_not_make_files(self):
        c = self.make(["うん、", "ロゴの画像を作ってくるね。"], worker_can=["lookup", "write"], worker_results="このページの一覧")
        sent = self.say("ロゴの画像を作って")
        self.assertIn("係にできること: 調べもの・比べもの、まとめ・下書き。", sent["messages"][0]["content"])
        self.assertIn(R.NOTE_NONE["make"], sent["messages"][-1]["content"])
        self.assertIsNone(c.errands.taken)
        self.say("京都の宿を調べて")  # what it does is taken on, as before
        self.assertTrue(c.errands.taken or c.errands.items)
        self.assertIn("このページの一覧", self.say("頼んだことはどこで見られる？")["messages"][-1]["content"])

    def test_a_house_that_says_nothing_is_as_before(self):
        c = self.make(["うん、", "京都の宿を調べてくるね。"])
        sent = self.say("京都の宿を調べて")
        self.assertIn("会話の外で動く裏の係", sent["messages"][0]["content"])
        self.assertTrue(c.errands.taken or c.errands.items)


if __name__ == "__main__":
    unittest.main()
