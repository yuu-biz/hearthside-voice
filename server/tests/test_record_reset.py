"""「会話の記録をリセット」: the record of the one talked with now is put aside, not deleted, and comes back. The
screen's bubbles and the model's context start empty; the other characters' conversations, the character's own files and the
errands stay. On fakes only (fake_house.py, fake_server.py).

Run: cd server && ../.venv/bin/python -m unittest tests.test_record_reset -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C  # noqa: E402

CHAR = {"id": "oldchar", "name": "はるか", "system": "あなたは「はるか」。", "max_tokens": 400}


def files(d):
    return sorted(os.listdir(d))


class HistoryClear(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.h = C.History(self.tmp, "oldchar")

    def talk(self, n=3):
        for i in range(n):
            self.h.add_turn(f"質問{i}", f"答え{i}", {"prompt_tokens": 100, "completion_tokens": 10})

    def test_the_record_is_put_aside_and_the_conversation_starts_empty(self):
        self.talk(3)
        self.h.add_turn("（頼みごと: 済んだ）", "終わったよ。", {}, hidden=True)
        self.h.fold(2, "- 友だちはさくら")
        kid = self.h.clear(now=1797340000)
        self.assertRegex(kid, r"^\d{8}-\d{6}$")
        # for the model: no turns, no summary; for the screen: nothing
        self.assertEqual(self.h.state["messages"], [])
        self.assertEqual(self.h.state["summary"], "")
        self.assertEqual(self.h.messages(CHAR, "次")[1:], [{"role": "user", "content": "次"}])
        self.assertNotIn("友だちはさくら", self.h.messages(CHAR, "次")[0]["content"])
        self.assertEqual(self.h.record()["turns"], [])
        self.assertEqual(self.h.tail(), [])
        # not deleted: kept/<id>/ has both files as they were, 700 and 600
        kept = os.path.join(self.h.dir, "kept", kid)
        self.assertEqual(files(kept), ["kept.json", "log.jsonl", "state.json"])
        self.assertEqual(oct(os.stat(kept).st_mode & 0o777), "0o700")
        for f in files(kept):
            self.assertEqual(oct(os.stat(os.path.join(kept, f)).st_mode & 0o777), "0o600", f)
        with open(os.path.join(kept, "state.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["summary"], "- 友だちはさくら")
        # the list says when and how many (the note for the model is not a turn), nothing of what was said
        [k] = self.h.kept()
        self.assertEqual(k, {"id": kid, "t": 1797340000, "turns": 3, "first": k["first"], "last": k["last"], "summary": True})
        self.assertNotIn("質問", json.dumps(k, ensure_ascii=False))
        # and a History read again sees the empty one
        self.assertEqual(C.History(self.tmp, "oldchar").state["messages"], [])

    def test_it_comes_back_and_the_one_of_now_is_put_aside_in_its_place(self):
        self.talk(3)
        self.h.fold(2, "- 友だちはさくら")
        old = self.h.clear(now=1797340000)
        self.h.add_turn("新しい話", "うん。", {})
        r = self.h.restore(old, now=1797340100)
        self.assertEqual(r["restored"], old)
        self.assertNotEqual(r["kept"], old)
        self.assertEqual(self.h.state["summary"], "- 友だちはさくら")
        self.assertEqual([m["content"] for m in self.h.state["messages"]], ["質問1", "答え1", "質問2", "答え2"])
        self.assertEqual([x["user"] for x in self.h.record()["turns"]], ["質問2", "質問1", "質問0"])
        self.assertEqual([k["id"] for k in self.h.kept()], [r["kept"]])  # the one brought back is not listed any more
        self.assertFalse(os.path.exists(os.path.join(self.h.dir, "kept", old)))
        # back again: nothing is lost either way
        self.h.restore(r["kept"])
        self.assertEqual([x["user"] for x in self.h.record()["turns"]], ["新しい話"])
        self.assertEqual(len(self.h.kept()), 1)

    def test_an_empty_conversation_is_not_kept(self):
        self.assertIsNone(self.h.clear())
        self.assertEqual(self.h.kept(), [])
        self.talk(1)
        self.h.clear()
        self.assertIsNone(self.h.clear())  # cleared twice: one kept
        self.assertEqual(len(self.h.kept()), 1)

    def test_two_in_the_same_second_are_both_kept(self):
        self.talk(1)
        a = self.h.clear(now=1797340000)
        self.talk(1)
        b = self.h.clear(now=1797340000)
        self.assertEqual(b, a + "-2")
        self.assertEqual({k["id"] for k in self.h.kept()}, {a, b})

    def test_no_such_one_and_no_way_out_of_the_folder(self):
        self.talk(1)
        for bad in ("nope", "../oldchar", "", "20261220-231000/../x"):
            with self.assertRaises(KeyError, msg=bad):
                self.h.restore(bad)
        self.assertEqual(len(self.h.record()["turns"]), 1)  # nothing happened to the one of now


class CompanionClear(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.comp = C.Companion(H.house(self.tmp, {"profile": "luna"}), lambda *_: None, stt_cmd=H.EARS)
        self.addCleanup(self.comp.stop, "test over")

    def test_only_the_one_talked_with_now_and_not_her_files_or_the_errands(self):
        comp = self.comp
        luna = comp.character
        comp.history.add_turn("ルナ、おはよう", "おはよう。", {})
        comp.errands._add({"text": "天気を調べる", "heard": "天気を調べて", "origin": {"character": luna["id"]}})
        comp.choose("mio")
        self.assertEqual(comp.profile, "mio")
        comp.history.add_turn("ミオ、こんにちは", "こんにちは。", {})
        comp.choose("luna")
        soul = os.path.join(luna["file"] if os.path.isdir(luna["file"]) else os.path.dirname(luna["file"]), "SOUL.md")
        with open(soul, "rb") as f:
            soul_before = f.read()
        r = comp.clear_record("luna")
        self.assertEqual((r["character"], r["profile"]), (luna["id"], "luna"))
        self.assertTrue(r["kept"])
        self.assertEqual(comp.record()["turns"], [])
        self.assertEqual([e["text"] for e in comp.record()["errands"]], ["天気を調べる"])  # the activity stays
        with open(soul, "rb") as f:
            self.assertEqual(f.read(), soul_before)
        comp.choose("mio")
        self.assertEqual([x["user"] for x in comp.record()["turns"]], ["ミオ、こんにちは"])  # hers is untouched
        self.assertEqual(comp.kept_records()["kept"], [])
        comp.choose("luna")
        self.assertEqual([k["id"] for k in comp.kept_records()["kept"]], [r["kept"]])
        b = comp.restore_record(r["kept"], "luna")
        self.assertEqual(b["restored"], r["kept"])
        self.assertEqual([x["user"] for x in comp.record()["turns"]], ["ルナ、おはよう"])

    def test_a_screen_that_shows_another_one_is_refused(self):
        self.comp.history.add_turn("ルナ、おはよう", "おはよう。", {})
        with self.assertRaises(C.CompanionError) as e:
            self.comp.clear_record("mio")
        self.assertEqual((e.exception.code, e.exception.status), ("other_character", 409))
        self.assertEqual(len(self.comp.record()["turns"]), 1)
        with self.assertRaises(C.CompanionError) as e:
            self.comp.restore_record("20261220-231000", "luna")
        self.assertEqual((e.exception.code, e.exception.status), ("not_found", 404))


class Routes(unittest.TestCase):
    """The three paths of the contract (memory.clear, memory.kept, memory.restore) over real HTTP, with the PC app's token."""

    @classmethod
    def setUpClass(cls):
        import fake_server
        cls.fake = fake_server.FakeHearthside(data=tempfile.mkdtemp(prefix="hearthside-reset-"))
        cls.addClassCleanup(cls.fake.stop)
        cls.addClassCleanup(shutil.rmtree, cls.fake.data, True)

    def ask(self, method, path, body=None, token="good"):
        req = urllib.request.Request(self.fake.url + "/api/v1" + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + token, **({"Content-Type": "application/json"} if body is not None else {})})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def test_clear_list_and_bring_back(self):
        comp = self.fake.comp
        profile = comp.profile
        comp.history.add_turn("おはよう", "おはよう。", {})
        self.assertEqual(self.ask("POST", "/memory/record/clear", {"profile": profile}, token="bad")[0], 401)
        self.assertEqual(self.ask("POST", "/memory/record/clear", {})[0], 422)  # who it is for is always said
        code, r = self.ask("POST", "/memory/record/clear", {"profile": "someone-else"})
        self.assertEqual((code, r["error"]["code"]), (409, "other_character"))
        code, r = self.ask("POST", "/memory/record/clear", {"profile": profile})
        self.assertEqual(code, 200)
        self.assertEqual(sorted(r), ["character", "kept", "profile"])
        self.assertEqual(self.ask("GET", "/memory/record")[1]["turns"], [])
        code, k = self.ask("GET", "/memory/kept")
        self.assertEqual((code, [x["id"] for x in k["kept"]]), (200, [r["kept"]]))
        self.assertEqual(k["kept"][0]["turns"], 1)
        self.assertEqual(self.ask("POST", "/memory/kept/nope/restore", {"profile": profile})[0], 404)
        code, b = self.ask("POST", f"/memory/kept/{r['kept']}/restore", {"profile": profile})
        self.assertEqual((code, b["restored"], b["kept"]), (200, r["kept"], None))  # the one of now was empty: nothing to keep
        self.assertEqual([x["user"] for x in self.ask("GET", "/memory/record")[1]["turns"]], ["おはよう"])


if __name__ == "__main__":
    unittest.main()
