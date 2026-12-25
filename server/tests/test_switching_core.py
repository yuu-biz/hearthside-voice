"""キャラを切り替えたときの見え方のうち、偽の家（fake_house.py）だけで確かめる所:
共通のものの移し方、出どころの推し方、0.3.9 のデータの読み方、知らせの言い方。データはすべて作りもの。サーバーを通すもの: test_switching.py。

Run: cd server && ../.venv/bin/python -m unittest discover -s tests -v"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C, companion_shared as S, errands as E  # noqa: E402


def made_up(base, files):
    for rel, text in files.items():
        p = os.path.join(base, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)


class SharedMove(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.root = os.path.join(self.base, "companion")

    def test_moved_once_whole_and_unopened_and_back(self):
        made_up(self.base, {"companion/luna/errands.json": "[]", "companion/luna/quick.json": "{}", "companion/luna/timers/t1.wav": "x",
                            "companion/luna/weather/130000.json": "{}", "companion/luna/log.jsonl": "", "companion/luna/state.json": "{}"})
        os.chmod(os.path.join(self.root, "luna", "errands.json"), 0o000)  # never opened: a rename does not need to read it
        inode = os.stat(os.path.join(self.root, "luna", "errands.json")).st_ino
        said = []
        self.assertEqual(S.move(self.base, "luna", said.append), list(S.ITEMS))
        new = S.where(self.base)
        self.assertEqual(os.stat(os.path.join(new, "errands.json")).st_ino, inode)  # the same file, not a copy
        self.assertEqual(sorted(os.listdir(new)), sorted(S.ITEMS))
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "luna"))), ["log.jsonl", "state.json"])  # the talk stays the character's
        self.assertTrue(os.path.isfile(os.path.join(new, "timers", "t1.wav")))
        self.assertEqual(os.stat(new).st_mode & 0o777, 0o700)
        self.assertEqual(S.status(self.base, "luna"), {"moved": True, "moving": False, "shared": sorted(S.ITEMS), "left": []})
        # once: the second time nothing moves, and what the code before 0.3.10 may have written again is left and said
        self.assertEqual(S.move(self.base, "luna"), [])
        made_up(self.base, {"companion/luna/errands.json": "[]"})
        self.assertEqual(S.move(self.base, "luna", said.append), [])
        self.assertIn("left as they are", said[-1])
        with self.assertRaises(FileExistsError):  # back would put two in one place: nothing moves
            S.back(self.base, "luna")
        self.assertEqual(len(os.listdir(new)), 4)
        os.unlink(os.path.join(self.root, "luna", "errands.json"))
        # back: as it was before
        self.assertEqual(S.back(self.base, "luna"), sorted(S.ITEMS))
        self.assertFalse(os.path.exists(new))
        self.assertEqual(os.stat(os.path.join(self.root, "luna", "errands.json")).st_ino, inode)
        self.assertEqual(S.back(self.base, "luna"), [])
        os.chmod(os.path.join(self.root, "luna", "errands.json"), 0o600)

    def test_a_move_cut_short_goes_on_and_a_new_home_has_nothing_to_move(self):
        made_up(self.base, {"companion/shared.moving/errands.json": "[]", "companion/luna/quick.json": "{}"})
        self.assertEqual(S.move(self.base, "luna"), ["quick.json"])
        self.assertEqual(sorted(os.listdir(S.where(self.base))), ["errands.json", "quick.json"])
        self.assertFalse(os.path.exists(os.path.join(self.root, "shared.moving")))
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other, True)
        self.assertEqual(S.move(other, "luna"), [])
        self.assertTrue(os.path.isdir(S.where(other)))

    def test_no_character_is_called_shared(self):
        p = os.path.join(self.base, "c.yaml")
        made_up(self.base, {"c.yaml": "id: shared\nname: x\nsystem: x\n"})
        with self.assertRaisesRegex(ValueError, "shared"):
            C.load_character(p, self.base)


class Origin(unittest.TestCase):
    """The errands written before they had one: the rule of 3.7, from the times of the lines only."""

    def test_guessed_from_the_times(self):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        after = C.ONE_CHARACTER_UNTIL + 10000
        line = lambda t, role="user": json.dumps({"t": t, "turn": 1, "role": role, "content": "（作りもの）"}) + "\n"  # noqa: E731
        made_up(base, {"companion/luna/log.jsonl": line(after) + line(after + 1, "assistant") + "not json\n",
                       "companion/mio/log.jsonl": line(after + 2000) + line(after + 4000)})
        os.symlink("luna", os.path.join(base, "companion", "oldchar"))  # a former id: the same folder, read once
        guess = C.origin_guess(base, "luna")
        self.assertEqual(guess(C.ONE_CHARACTER_UNTIL - 5), "luna")  # before there was a second character
        self.assertEqual(guess(after + 3), "luna")
        self.assertEqual(guess(after + 2100), "mio")
        self.assertIsNone(guess(after + 3000))  # nobody talked near then: the activity only
        self.assertIsNone(guess(None))
        os.makedirs(os.path.join(base, "companion", "shared"))
        e = E.Errands(os.path.join(base, "companion", "shared"))
        e.items = [{"id": "a", "text": "a", "state": "done", "created": C.ONE_CHARACTER_UNTIL - 100, "updated": 0, "told": True},
                   {"id": "b", "text": "b", "state": "done", "created": after + 2, "updated": 0, "told": True, "told_at": after + 4001},
                   {"id": "c", "text": "c", "state": "running", "created": after + 3000, "updated": 0, "told": False},
                   {"id": "d", "text": "d", "state": "written", "created": after, "updated": 0, "told": False, "origin": {"character": "mio", "turn": 3}}]
        self.assertEqual(e.backfill(guess, guess), 3)
        got = {t["id"]: (t["origin"]["character"], t.get("told_by")) for t in E.Errands(e.path.rsplit("/", 1)[0]).items}
        self.assertEqual(got, {"a": ("luna", "luna"), "b": ("luna", "mio"), "c": (None, None), "d": ("mio", None)})
        self.assertEqual(e.backfill(guess, guess), 0)  # once


class Upgrade(unittest.TestCase):
    def test_a_home_of_0_3_9_is_read_by_the_rule(self):
        """(6) The companion starting on a data folder of 0.3.9 (made up): the shared things move once, and the errands
        that were there get the character they were asked of."""
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        t = C.ONE_CHARACTER_UNTIL + 50000
        old = [{"id": "o1", "text": "古い頼み", "heard": "", "context": "（作りもの）", "state": "done", "summary": "", "result": "", "by": "w",
                "created": C.ONE_CHARACTER_UNTIL - 3600, "updated": 0, "told": True},
               {"id": "o2", "text": "ミオの頼み", "heard": "", "context": "", "state": "running", "summary": "", "result": "", "by": "w",
                "created": t + 4, "updated": 0, "told": False}]
        made_up(data, {"companion/luna/errands.json": json.dumps(old, ensure_ascii=False), "companion/luna/quick.json": "{}",
                       "companion/luna/log.jsonl": "", "companion/mio/log.jsonl": json.dumps({"t": t, "turn": 1, "role": "user", "content": "（作りもの）"}) + "\n"})
        c = C.Companion(H.house(data), lambda *a: None)
        self.assertEqual(c.shared_dir, S.where(data))
        self.assertFalse(os.path.exists(os.path.join(data, "companion", "luna", "errands.json")))
        self.assertEqual({x["id"]: (x["origin"]["character"], x["asked_of"]) for x in c.errands.list()}, {"o1": ("luna", "ルナ"), "o2": ("mio", "ミオ")})
        self.assertEqual(os.path.dirname(c.quick.path), S.where(data))
        self.assertEqual(C.Companion(H.house(data), lambda *a: None).errands.items, c.errands.items)  # once: nothing changes the second time


class Words(unittest.TestCase):
    def test_the_news_says_whose_it_was(self):
        t = {"text": "京都の宿を調べる", "state": "done", "summary": "3 軒あったよ。", "created": time.time()}
        self.assertEqual(E.news_line(t, asked_of="ルナ"), "ルナに頼んでた「京都の宿を調べる」、終わったって。3 軒あったよ。")
        self.assertEqual(E.news_line(t), "さっきの「京都の宿を調べる」、終わったよ。3 軒あったよ。")  # as before
        self.assertIn("ルナに頼んでた", E.news_line({**t, "state": "failed"}, asked_of="ルナ"))
        self.assertIn("押してね", E.news_line({**t, "state": "asking"}, asked_of="ルナ"))
        self.assertIn("ルナに頼んでた", E.news_line({**t, "state": "handed", "summary": ""}, asked_of="ルナ"))

    def test_another_one_s_errand_goes_to_the_model_without_its_talk(self):
        e = E.Errands(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, os.path.dirname(e.path), True)
        e.names, e.me = {"luna": "ルナ", "mio": "ミオ"}, "mio"
        e.items = [{"id": "a", "text": "京都の宿を調べる", "context": "ユーザー: 草津の湯畑の話", "state": "running", "summary": "", "created": 1, "updated": 1,
                    "told": False, "origin": {"character": "luna"}},
                   {"id": "b", "text": "川を調べる", "context": "ユーザー: 鴨川", "state": "done", "summary": "長い川。", "created": 2, "updated": 2,
                    "told": True, "origin": {"character": "mio"}}]
        wait, asked = e.waiting("明日は早いんだ。"), e.note("頼んだの、どうなった？")
        self.assertIn("「京都の宿を調べる」（ルナに頼んだもの、進めているところ）", wait)
        self.assertIn("「京都の宿を調べる」（ルナに頼んだもの）は進めているところ", asked)
        self.assertIn("「川を調べる」は終わった（長い川。）", asked)  # her own: as before
        for x in (wait, asked):
            self.assertNotIn("草津", x)
            self.assertNotIn("鴨川", x)
        e.me = "luna"
        self.assertNotIn("頼んだもの", e.waiting("明日は早いんだ。"))  # her own
        self.assertEqual(e.waiting("頼んだの、どうなった？"), "")  # the note says all of them
        e._pending, e._taken, e.asked = {"t": time.time()}, {"t": time.time()}, True
        e.forget_talk()
        self.assertEqual((e.pending, e.taken, e.asked), (None, None, False))
        self.assertEqual(len(e.items), 2)


if __name__ == "__main__":
    unittest.main()
