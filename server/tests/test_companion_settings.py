"""The companion's settings: the defaults are in one table (hearthside/companion/defaults.py) and nowhere
else, the house's own settings are laid over them, and the old key [companion] character is refused. No part of the host is
read here (this house's real settings file is checked by the tests of its own side)."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_house as H  # noqa: E402
from hearthside import companion as C  # noqa: E402
from hearthside.companion import defaults as D  # noqa: E402

PARTS = [os.path.join(H.REPO, "server", "hearthside", p) for p in ("desk.py", "quick.py")]
PARTS += [os.path.join(H.REPO, "server", "hearthside", "companion", f) for f in sorted(os.listdir(os.path.join(H.REPO, "server", "hearthside", "companion"))) if f.endswith(".py")]
PARTS = [p for p in PARTS if not p.endswith("defaults.py")]
# how a part reads a setting of a section: s["key"], self.s["key"], comp.s.get("key" ...)
READ = re.compile(r'\b(?:self\.s|c\.s|comp\.s|self\.comp\.s|s)(?:\[|\.get\()\s*"([a-z_0-9]+)"(\]|\)|\s*,\s*[^)\s])')


class CompanionSettings(unittest.TestCase):
    def test_the_house_is_laid_over_the_table(self):
        h = H.house("/nowhere", {"model": "mine", "stt_exe": "/x/speech"})
        s = C.settings(h)
        self.assertEqual((s["model"], s["stt_exe"]), ("mine", "/x/speech"))
        self.assertEqual({k: v for k, v in s.items() if k not in ("model", "stt_exe", "profile")}, {k: v for k, v in D.DEFAULTS.items() if k not in ("model", "stt_exe", "profile")})
        self.assertEqual((s["profile"], D.DEFAULTS["profile"], D.DEFAULTS["model"]), ("luna", "luna", "chat-model"))  # the fake house names the tests' luna (a fixture of the same id as the bundled one)
        self.assertIsNot(s, h.places.settings("companion"))  # a new dict: the house's own is not written into
        self.assertNotIn("model", D.read(H.Places("/nowhere"), "nothing-like-this"))
        self.assertEqual(D.read(H.Places("/nowhere", desk={"idle_minutes": 9}), "desk"), {**D.DESK, "idle_minutes": 9})

    def test_the_table_has_what_a_house_decides_blank(self):
        """Where the programs are is the house's to say (its settings file): the table has none of a house's."""
        for k in ("stt_exe", "stt_model_dir", "vad_exe", "vad_wasm_dir"):
            self.assertEqual(D.DEFAULTS[k], "", k)
        self.assertNotIn("character", D.DEFAULTS)
        self.assertEqual(D.DEFAULTS["profile_file"], "")
        self.assertNotIn("relay_pickup_seconds", D.DEFAULTS)  # no other house's key is in the table
        self.assertIs(C.DEFAULTS, D.DEFAULTS)  # kept under this name for what imports it from the package

    def test_every_setting_a_part_reads_is_in_the_table_and_has_no_default_of_its_own(self):
        """A part that writes `s.get("key", 12)` has a second default; one that reads a key the table lacks has a hidden one."""
        found = 0
        for path in PARTS:
            with open(path, encoding="utf-8") as f:
                src = f.read()
            table = D.DESK if path.endswith("desk.py") else D.DEFAULTS
            for m in READ.finditer(src):
                key, rest = m.group(1), m.group(2)
                if key not in table:
                    continue  # the part's own state (self.s of a part that is not a settings dict), or a nested dict's
                found += 1
                self.assertIn(rest, ("]", ")"), f"{os.path.basename(path)}: {key} has a default of its own: {m.group(0)}")
        self.assertGreater(found, 20)

    def test_character_key_is_refused(self):
        with self.assertRaisesRegex(ValueError, "profile"):
            C.profile_path(C.settings(H.house("/nowhere", {"character": "profiles/luna.yaml"})), H.Places("/nowhere"))
        s = C.settings(H.house("/nowhere", {"profile_file": "etc/x.yaml"}))
        self.assertEqual(C.profile_path(s, H.Places("/nowhere")), "etc/x.yaml")


if __name__ == "__main__":
    unittest.main()
