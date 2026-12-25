"""A character as a folder (docs/house-config.md): the text sent to the model is the same, letter for
letter, as the profiles before 0.4.0 made (tests/fixtures/profiles-before/, made-up ones), those files are still read, and a character made
from a name and a personality passes its check and takes part in a talk. Nothing of the host is started; the head and the
voice are fakes.

Run: cd server && ../.venv/bin/python -m unittest discover -s tests -v"""
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_house as H  # noqa: E402
from hearthside import companion as C, desk as D  # noqa: E402
from hearthside.companion import character_files as F  # noqa: E402

PROFILES = os.path.join(H.REPO, H.PROFILES)
BEFORE = os.path.join(HERE, "fixtures", "profiles-before")
OTHER = "mio"  # the made-up second character


def home():
    """A copy of the profiles' folder's shared files (RULES.md, HOUSE.md) and the two characters, to write into."""
    d = tempfile.mkdtemp()
    shutil.copytree(PROFILES, os.path.join(d, "profiles"))
    return d


class SameText(unittest.TestCase):
    def test_the_text_of_the_rules_is_the_same_letter_for_letter_as_before(self):
        for name in ("luna", OTHER):
            new = C.load_character(os.path.join(PROFILES, name), H.REPO)
            old = C.load_character(os.path.join(BEFORE, name + ".yaml"), H.REPO)
            self.assertEqual(new["system"], old["system"], name)
            self.assertTrue(old["system"].endswith("。\n") or old["system"].endswith("」\n"))
            self.assertEqual({k: v for k, v in new.items() if k != "file"}, {k: v for k, v in old.items() if k != "file"}, name)  # nothing else changed either
            self.assertEqual(F.check_character(os.path.join(PROFILES, name)), [], name)

    def test_what_is_in_which_file(self):
        luna = C.load_character(os.path.join(PROFILES, "luna"), H.REPO)["system"]
        other = C.load_character(os.path.join(PROFILES, OTHER), H.REPO)["system"]
        rules, house = (F._read(os.path.join(PROFILES, n)) for n in ("RULES.md", "HOUSE.md"))
        self.assertIn("# 話し方の決まり", rules)
        self.assertNotIn("画像、短い動画", rules)  # what this house can do is HOUSE.md's
        self.assertIn("この家でできること", house)
        self.assertNotIn("ルナ", rules + house)  # no character's name in the shared files
        self.assertNotIn("ミオ", rules + house)
        self.assertLess(luna.index("# 話し方の決まり"), luna.index("# この家でできること"))
        self.assertLess(luna.index("# この家でできること"), luna.index("# 話し方の例"))
        self.assertTrue(luna.startswith("あなたは「ルナ」") and other.startswith("あなたは「ミオ」"))

    def test_a_change_in_a_shared_file_reaches_every_character(self):
        d = home()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "profiles")
        with open(os.path.join(p, "RULES.md"), "a", encoding="utf-8") as f:
            f.write("\n# 追加\n- 作りものの決まり\n")
        for name in ("luna", OTHER):
            self.assertIn("作りものの決まり", C.load_character(os.path.join(p, name), d)["system"])
        # a character's own RULES.md is used instead of the shared one
        with open(os.path.join(p, OTHER, "RULES.md"), "w", encoding="utf-8") as f:
            f.write("# 自分の決まり\n- ミオだけの決まり\n")
        s = C.load_character(os.path.join(p, OTHER), d)["system"]
        self.assertIn("ミオだけの決まり", s)
        self.assertNotIn("作りものの決まり", s)

    def test_the_shared_files_at_the_top_of_the_home(self):
        """3.1: <home>/RULES.md and <home>/HOUSE.md, the characters in <home>/characters/: read as when they are beside them."""
        d = home()
        self.addCleanup(shutil.rmtree, d, True)
        before = {n: C.load_character(os.path.join(d, "profiles", n), d)["system"] for n in ("luna", OTHER)}
        top = os.path.join(d, "top")
        os.makedirs(top)
        os.rename(os.path.join(d, "profiles"), os.path.join(top, "characters"))
        for n in ("RULES.md", "HOUSE.md"):
            os.rename(os.path.join(top, "characters", n), os.path.join(top, n))
        for n in ("luna", OTHER):
            self.assertEqual(C.load_character(os.path.join(top, "characters", n), d)["system"], before[n], n)
            self.assertEqual(F.check_character(os.path.join(top, "characters", n)), [], n)


class Slots(unittest.TestCase):
    def test_a_slot_takes_what_soul_gives_or_its_own_text(self):
        self.assertEqual(F.fill("- {{a|既定}}と{{b}}。", {"a": "値"}), "- 値と。")
        self.assertEqual(F.fill("- {{a|既定}}", {}), "- 既定")
        self.assertEqual(F.fill("残る\n- {{x}}\n残る", {}), "残る\n残る")  # a line that is only the slot, empty: left out
        opening, rest, slots = F.split_soul("あなたは「{name}」。\n\n# 例\nきみ「あ」→「い」\n\n# 決まりの差し込み\n\n## x\nひとつ\n\n## y\nふたつ\n")
        self.assertEqual((opening, rest, slots), ("あなたは「{name}」。", ["# 例\nきみ「あ」→「い」"], {"x": "ひとつ", "y": "ふたつ"}))

    def test_a_slot_that_nothing_takes_or_a_text_left_unfilled_is_a_problem(self):
        d = home()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "profiles")
        with open(os.path.join(p, OTHER, "SOUL.md"), "a", encoding="utf-8") as f:
            f.write("\n## typo\nどこにも入らない\n")
        self.assertTrue(any("typo" in x for x in F.check_character(os.path.join(p, OTHER))))
        with open(os.path.join(p, "luna", "SOUL.md"), "a", encoding="utf-8") as f:
            f.write("\nそのまま{{残る}}\n")
        self.assertTrue(any("{{" in x for x in F.check_character(os.path.join(p, "luna"))))


class OldFiles(unittest.TestCase):
    def test_the_yaml_of_before_is_still_read(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for name in ("luna", OTHER):
            c = C.load_character(os.path.join(BEFORE, name + ".yaml"), H.REPO)
            self.assertEqual((c["id"], c["file"]), (name, os.path.join(BEFORE, name + ".yaml")))
            self.assertIn("{{" not in c["system"], [True])
        c = C.load_character(os.path.join(BEFORE, "luna.yaml"), H.REPO)
        self.assertEqual((c["name"], c["former_ids"], c["speed"]), ("ルナ", [], 1.0))
        self.assertNotIn("{name}", c["system"])
        # the smallest one: the defaults are put in
        with open(os.path.join(d, "min.yaml"), "w", encoding="utf-8") as f:
            f.write("id: min\nname: ミン\nformer_ids: [old]\nsystem: |\n  あなたは「{name}」。\n")
        c = C.load_character(os.path.join(d, "min.yaml"), d)
        self.assertEqual(c["former_ids"], ["old"])
        self.assertEqual((c["system"], c["sampling"]["top_k"], c["max_tokens"], c["eq"]), ("あなたは「ミン」。\n", 40, 400, []))
        # a folder and a file side by side: both are there to choose, the folder wins over a file of its name
        os.makedirs(os.path.join(d, "p"))
        shutil.copy(os.path.join(BEFORE, "mio.yaml"), os.path.join(d, "p", "mio.yaml"))
        shutil.copy(os.path.join(BEFORE, "luna.yaml"), os.path.join(d, "p", "luna.yaml"))
        shutil.copytree(os.path.join(PROFILES, "luna"), os.path.join(d, "p", "luna"))
        shutil.copy(os.path.join(PROFILES, "RULES.md"), os.path.join(d, "p"))
        shutil.copy(os.path.join(PROFILES, "HOUSE.md"), os.path.join(d, "p"))
        places = H.Places(None, root=d, profiles="p")
        self.assertEqual(C.profile_stems(places), ["luna", "mio"])
        self.assertTrue(C.profile_ref(places, "luna").endswith("p/luna"))
        self.assertTrue(C.profile_ref(places, "mio").endswith("mio.yaml"))

    def test_a_folder_that_is_wrong_says_which_file(self):
        d = home()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "profiles")
        os.remove(os.path.join(p, "luna", "SOUL.md"))
        with self.assertRaises(ValueError) as e:
            C.load_character(os.path.join(p, "luna"), d)
        self.assertIn("SOUL.md", str(e.exception))
        with open(os.path.join(p, OTHER, "character.yaml"), "a", encoding="utf-8") as f:
            f.write("system: x\n")
        with self.assertRaises(ValueError) as e:
            C.load_character(os.path.join(p, OTHER), d)
        self.assertIn("system", str(e.exception))


class Made(unittest.TestCase):
    def setUp(self):
        self.d = home()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.profiles = os.path.join(self.d, "profiles")

    def test_a_name_and_a_personality_make_a_character_that_passes_its_check(self):
        folder = F.make_character(self.profiles, "レン", "穏やかで、少し心配性。\n- 丁寧に話す。", id="ren", first_person="ぼく", user_call="あなた")
        self.assertEqual(sorted(os.listdir(folder)), ["MEMORY.md", "SOUL.md", "character.yaml"])
        self.assertEqual(os.stat(folder).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(os.path.join(folder, "SOUL.md")).st_mode & 0o777, 0o600)
        self.assertEqual(os.path.getsize(os.path.join(folder, "MEMORY.md")), 0)
        self.assertEqual(F.check_character(folder), [])
        c = C.load_character(folder, self.d)
        self.assertEqual((c["id"], c["name"]), ("ren", "レン"))
        for k in ("reactions", "holds", "ask_again", "sampling", "greeting", "heard_as"):
            self.assertTrue(k in c, k)
        self.assertTrue(c["reactions"]["hear"] and c["holds"]["wait"] and c["ask_again"])
        s = c["system"]
        self.assertTrue(s.startswith("あなたは「レン」。"))
        self.assertIn("- 穏やかで、少し心配性。\n- 丁寧に話す。\n", s)  # the personality is the character's own lines
        self.assertIn("「ぼく」と言う", s)
        self.assertIn("ぼくが会話の中で直接できない", s)  # the first person is taken where the rules speak of oneself
        self.assertIn("# 話し方の決まり", s)  # the shared rules are all there
        self.assertIn("# この家でできること", s)
        self.assertNotIn("{{", s)
        self.assertNotIn("ミオ", s)  # no word of another character: that line is left out
        self.assertNotIn("ルマちゃん", s)
        self.assertEqual(C.profile_stems(H.Places(None, root=self.d, profiles="profiles")), ["luna", "mio", "ren"])
        self.assertEqual(C.Call.of(c).name, "レン")

    def test_nothing_but_the_name_and_the_personality(self):
        folder = F.make_character(self.profiles, "サク", "元気で、よく笑う。")
        self.assertEqual(os.path.basename(folder), "character1")
        self.assertEqual(F.check_character(folder), [])
        s = C.load_character(folder, self.d)["system"]
        self.assertIn("ほかの道具やアプリは勧めない。", s)
        self.assertIn("わたしが会話の中で", s)  # the first person its rules start with
        self.assertEqual(os.path.basename(F.make_character(self.profiles, "ハル", "静か。")), "character2")

    def test_what_is_not_right_is_refused_and_leaves_nothing(self):
        before = sorted(os.listdir(self.profiles))
        for args in (("", "x"), ("レン", ""), ("{a}", "x"), ("レン", "x", )):
            kw = {"id": "../x"} if args == ("レン", "x") else {}
            with self.assertRaises(ValueError):
                F.make_character(self.profiles, *args, **kw)
        for bad in ("ren\n", "a/b", "..", ".", ""):
            with self.assertRaises(ValueError, msg=repr(bad)):
                F.make_character(self.profiles, "レン", "x", id=bad or "/")
            with self.assertRaises(ValueError, msg=repr(bad)):
                F.copy_character(os.path.join(self.profiles, "mio"), self.profiles, bad or "/")
        # a line break in the first person or the call would begin a section of SOUL.md (and could give a slot of the rules)
        for kw in ({"first_person": "ぼく\n# 話し方の例\nうそ"}, {"user_call": "きみ\n\n# 決まりの差し込み\n## sad\n泣く"}):
            with self.assertRaises(ValueError, msg=kw):
                F.make_character(self.profiles, "レン", "x", id="ren", **kw)
        with self.assertRaises(ValueError):
            F.make_character(self.profiles, "レン", "x", id="luna")  # there already: nothing is overwritten
        with self.assertRaises(ValueError):
            F.make_character(self.profiles, "レン", "x", id=C.companion_shared.SHARED)
        self.assertEqual(sorted(os.listdir(self.profiles)), before)

    def test_a_relative_path_is_read_from_where_one_is(self):
        """The command line is given paths as they are typed: new, copy and check work with a relative one."""
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.d)
        self.assertEqual(F.check_character(os.path.join("profiles", "luna")), [])
        folder = F.make_character("profiles", "レン", "静か。", id="ren")
        self.assertEqual(folder, os.path.join("profiles", "ren"))
        self.assertEqual(F.check_character(folder), [])
        self.assertEqual(F.check_character(F.copy_character(os.path.join("profiles", "mio"), "profiles", "rin", "リン")), [])

    def test_a_folder_copied_by_hand_works(self):
        """3.2: a developer copies a folder and changes it; F.copy_character does the same (and a hand's copy is checked the same way)."""
        by_hand = os.path.join(self.profiles, "kai")
        shutil.copytree(os.path.join(self.profiles, "luna"), by_hand)
        for name, old, new in (("character.yaml", "id: luna", "id: kai"), ("character.yaml", "name: ルナ", "name: カイ")):
            p = os.path.join(by_hand, name)
            with open(p, encoding="utf-8") as f:
                t = f.read()
            with open(p, "w", encoding="utf-8") as f:
                f.write(t.replace(old, new))
        self.assertEqual(F.check_character(by_hand), [])
        self.assertTrue(C.load_character(by_hand, self.d)["system"].startswith("あなたは「カイ」"))
        copy = F.copy_character(os.path.join(self.profiles, "mio"), self.profiles, "rin", "リン")
        self.assertEqual(F.check_character(copy), [])
        c = C.load_character(copy, self.d)
        self.assertEqual((c["id"], c["name"], c["former_ids"]), ("rin", "リン", []))
        self.assertTrue(c["system"].startswith("あなたは「リン」"))
        self.assertEqual(os.path.getsize(os.path.join(copy, "MEMORY.md")), 0)
        # a copy is the owner's alone to read, however the folder it was copied from was made (A7's finding)
        os.chmod(os.path.join(self.profiles, "mio", "SOUL.md"), 0o644)
        again = F.copy_character(os.path.join(self.profiles, "mio"), self.profiles, "rin2")
        for root, dirs, files in os.walk(again):
            self.assertEqual(os.stat(root).st_mode & 0o777, 0o700, root)
            for n in files:
                self.assertEqual(os.stat(os.path.join(root, n)).st_mode & 0o777, 0o600, n)
        with self.assertRaises(ValueError):
            F.copy_character(os.path.join(self.profiles, "mio"), self.profiles, "rin")  # there already
        # a long name with spaces is written on one line (yaml folds a long one otherwise), a name that would break the text is refused
        long = " ".join(["ナナ"] * 40)
        self.assertEqual(C.load_character(F.copy_character(os.path.join(self.profiles, "mio"), self.profiles, "nana", long), self.d)["name"], long)
        for bad in ("エ\nid: luna", "{name}"):
            with self.assertRaises(ValueError, msg=bad):
                F.copy_character(os.path.join(self.profiles, "mio"), self.profiles, "bad", bad)
            self.assertFalse(os.path.lexists(os.path.join(self.profiles, "bad")))
        # a copy whose id was not changed by hand is told
        shutil.copytree(os.path.join(self.profiles, "luna"), os.path.join(self.profiles, "same"))
        self.assertTrue(any("same" in x for x in F.check_character(os.path.join(self.profiles, "same"))))


class InATalk(unittest.TestCase):
    def test_a_made_character_is_chosen_and_talked_with(self):
        d = home()
        self.addCleanup(shutil.rmtree, d, True)
        data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, data, True)
        F.make_character(os.path.join(d, "profiles"), "レン", "穏やかで、少し心配性。", id="ren", first_person="ぼく")
        head = H.Head()
        self.addCleanup(head.stop)
        places = H.Places(data, {"stt_vad": False, "reactions": False, "prime": False, "intent_llm": False, "quick": True, "tasks": True},
                          head=head.url, root=d, profiles="profiles")
        house = H.house(data, places=places, auth=H.Auth())
        comp = C.Companion(house, lambda *a: None, stt_cmd=H.EARS)
        self.addCleanup(comp.stop, "test over")
        self.assertEqual([x["profile"] for x in comp.characters()], ["luna", "mio", "ren"])
        self.assertEqual(comp.choose("ren"), {"profile": "ren", "applied": True})
        self.assertEqual((comp.character["id"], comp.character["name"]), ("ren", "レン"))
        self.assertEqual(comp.names()["ren"], "レン")
        desk = D.Desk(house, comp, lambda *a: None)
        desk.summon()
        t0 = time.time()
        while comp.state != "ready" and time.time() - t0 < 20:
            time.sleep(0.05)
        self.assertEqual(comp.state, "ready", comp.error)
        events = []
        comp.turn("こんにちは", events.append)
        self.assertEqual([e for e in events if e["type"] == "done"][0]["reply"], "".join(H.REPLY))
        system = head.chats[0]["messages"][0]
        self.assertEqual(system["role"], "system")
        self.assertIn("穏やかで、少し心配性。", system["content"])
        self.assertIn("あなたは「レン」", system["content"])
        self.assertTrue(os.path.isdir(os.path.join(data, "companion", "ren")))  # its own talk: a folder of its id


if __name__ == "__main__":
    unittest.main()
