"""The four setups of examples/setups/ (a-d): each file is read by `hearthside serve` as it is (no unknown section or key, the
parts table holds, the voice and the ears are what the file says, the server listens on this machine only), with the data put
in a folder of the test instead of the home."""
import os
import re
import shutil
import tempfile
import unittest

from hearthside import config_file as F, serve

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SETUPS = os.path.join(REPO, "examples", "setups")


class Setups(unittest.TestCase):
    def server(self, name):
        d = tempfile.mkdtemp(prefix="hearthside-setup-")
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(SETUPS, name), encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(text, r'(?m)^listen = "127\.0\.0\.1:\d+"')
        self.assertNotRegex(text, r"(?m)^allow_remote")
        self.assertNotRegex(text, r"(?i)token\s*=\s*\"")  # a token's file, never a token
        text = re.sub(r'(?m)^data = .*$', f'data = "{d}/home"', text)
        text = re.sub(r'(?m)^profiles = .*$', f'profiles = "{REPO}/examples/house/profiles"', text)
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return serve.Server(F.Config(p), logf=lambda m: None)

    def test_each_setup_is_read_as_it_is(self):
        chosen = {}
        for name in sorted(os.listdir(SETUPS)):
            if name.endswith(".toml"):
                with self.subTest(name):
                    s = self.server(name)
                    t = s.companion.parts
                    chosen[name[0]] = {r: t[r].name for r in ("front", "tts", "stt")}
                    self.assertEqual(s.companion.character["id"], "luna")
        self.assertEqual(sorted(chosen), ["a", "b", "c", "d"])
        self.assertEqual(chosen["b"], {"front": "head", "tts": "far-voice", "stt": "far-ears"})
        self.assertEqual(chosen["c"]["stt"], "ears")  # the server's own: the app's ears are the app's to call
        c = self.server("c-ears-on-pc.toml").companion
        self.assertEqual(c.parts.at_client({"app-ears"}), {"stt": "app-ears"})


if __name__ == "__main__":
    unittest.main()
