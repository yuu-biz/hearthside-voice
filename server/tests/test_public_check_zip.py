"""scripts/public-check.sh --zip: what is in a zip that goes public (the Windows app). A planted name, address or token is found in a text,
in a program (UTF-8 and UTF-16) and in a file's name; what others published, byte for byte, is let through."""

import os
import random
import subprocess
import tempfile
import unittest
import zipfile

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts", "public-check.sh")
HOME = "/ho" + "me/someone/work"  # in two parts: this file goes through the same check
MAIL = "someone" + "@" + "mail.example.jp"


class PublicCheckZip(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.exe = random.Random(1).randbytes(8192) + b"\0" * 512 + ("built in " + HOME).encode().ljust(512, b"\0") + random.Random(2).randbytes(4096)
        self.known = self.zip("known.zip", {"electron.exe": self.exe, "lib.dll": b"\0\1" + HOME.encode()})

    def zip(self, name, files):
        p = os.path.join(self.dir, name)
        with zipfile.ZipFile(p, "w") as z:
            for n, raw in files.items():
                z.writestr(n, raw)
        return p

    def check(self, files):
        base = {"companion/companion.exe": self.exe + b"\0" * 512 + "hearthside".encode("utf-16-le"), "companion/lib.dll": b"\0\1" + HOME.encode(), "companion/resources/app/src/a.mjs": b"export const a = 1;\n"}
        r = subprocess.run([SCRIPT, "--zip", self.zip("app.zip", {**base, **files}), "--known", self.known], capture_output=True, text=True,
                           env={**os.environ, "PUBLIC_CHECK_EXTRA_FILE": ""})
        return r.returncode, r.stdout

    def test_a_clean_zip_passes_and_what_others_published_is_let_through(self):
        code, out = self.check({})
        self.assertEqual(code, 0, out)
        self.assertIn("3 files in the zip (1 byte for byte as published), 0 found", out)

    def test_what_is_planted_is_found(self):
        exe = self.exe + b"\0" * 512
        for what, files in {
            "path:home-folder": {"companion/resources/app/src/b.mjs": f"// {HOME}/x\n".encode()},
            "secret:email": {"companion/companion.exe": exe + MAIL.encode()},
            "path:home-folder ": {"companion/companion.exe": exe + ("C " + HOME.replace("someone", "other")).encode("utf-16-le")},
            "path:home-folder  ": {"companion/companion.exe": exe + b"\1" + (HOME.replace("someone", "third")).encode("utf-16-le")},
            "file:not-text": {"companion/other.dll": b"\0\1\2"},
            "file:not-to-be-here": {"companion/resources/app/a.mjs.map": b"{}"},
            "file:media": {"companion/resources/app/voice.wav": b"RIFF"},
        }.items():
            with self.subTest(what):
                code, out = self.check(files)
                self.assertEqual(code, 1, out)
                self.assertIn(what.strip(), out)

    def test_a_program_compiled_here_is_looked_through_whole(self):
        exe, text = random.Random(3).randbytes(4096) + b"\0" * 512, ("Copyright (c) 2016 Some One <" + MAIL + ">\n").encode()
        fine = {"hearthside/hearthside.exe": exe + b"hearthside", "hearthside/licenses/rust-crates.txt": text}

        def check(files, *more):
            r = subprocess.run([SCRIPT, "--zip", self.zip("app.zip", {**fine, **files}), *more], capture_output=True, text=True, env={**os.environ, "PUBLIC_CHECK_EXTRA_FILE": ""})
            return r.returncode, r.stdout
        self.assertEqual(check({})[0], 0, check({})[1])
        for what, files in {
            "path:home-folder": {"hearthside/hearthside.exe": exe + HOME.encode()},
            "path:home-folder ": {"hearthside/hearthside.exe": exe + b"\1" + HOME.encode("utf-16-le")},
            "this-builder": {"hearthside/hearthside.exe": exe + b"D:/x/somebuilder/y"},
            "secret:email": {"hearthside/licenses/README.txt": MAIL.encode()},
            "secret:email ": {"hearthside/README.txt": text},
        }.items():
            with self.subTest(what):
                code, out = check(files, "--name", "somebuilder")
                self.assertEqual(code, 1, out)
                self.assertIn(what.strip(), out)

    def test_a_file_that_is_not_a_zip_stops_it(self):
        p = os.path.join(self.dir, "x.zip")
        with open(p, "w") as f:
            f.write("x")
        self.assertEqual(subprocess.run([SCRIPT, "--zip", p], capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
