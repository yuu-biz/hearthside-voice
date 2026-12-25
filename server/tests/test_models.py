"""The models' ledger and `hearthside models` (hearthside/models.py): the packaged ledger is well formed; a fetch shows what comes
and asks first, checks the size and the SHA-256 before a file is put in place (a wrong one leaves nothing behind), unpacks a zip
without letting a name climb out of its folder, and remove takes away only what the entry put there. No network: the source is
a fake opener."""
import hashlib
import io
import os
import shutil
import tempfile
import unittest
import zipfile

from hearthside import cli, models as M


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Opener:
    """urlopen for https://fake/<name>: the bytes given; counts the calls."""

    def __init__(self, files):
        self.files, self.calls = files, []

    def __call__(self, req, timeout=None):
        url = req.full_url
        self.calls.append(url)
        if url not in self.files:
            raise OSError(f"no {url}")
        return io.BytesIO(self.files[url])


def a_zip(names, links=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, data in names.items():
            info = zipfile.ZipInfo(n)
            info.external_attr = 0o100755 << 16
            z.writestr(info, data)
        for n, target in (links or {}).items():
            info = zipfile.ZipInfo(n)
            info.external_attr = 0o120777 << 16
            z.writestr(info, target)
    return b.getvalue()


class Ledger(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hearthside-models-")
        self.addCleanup(shutil.rmtree, self.d, True)

    def write(self, text):
        p = os.path.join(self.d, "ledger.toml")
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def test_the_packaged_ledger_is_well_formed_and_pinned(self):
        ledger = M.read_ledger()
        self.assertGreaterEqual(set(ledger), {"stt-haas", "speechcpp-cpu-linux", "tts-irodori"})
        for mid, e in ledger.items():
            with self.subTest(mid):
                self.assertTrue(e["license"] and e["source"].startswith("https://"))
                for x in e["files"]:
                    self.assertNotIn("/resolve/main/", x["url"])  # a commit or a release, never what main is today
                    self.assertNotIn("/latest/", x["url"])
                for v in M.settings_of(e, "/m").values():
                    self.assertNotIn("{dir}", str(v))

    def test_what_is_wrong_in_a_ledger_is_said(self):
        good = 'url = "https://fake/a", path = "a.bin", size = 3, sha256 = "' + "0" * 64 + '"'
        for body, what in [
            (f'part = "x"\ntitle = "t"\nsource = "s"\nlicense = "l"\nfiles = [{{ {good} }}]', "part"),
            (f'part = "stt"\ntitle = "t"\nsource = "s"\nfiles = [{{ {good} }}]', "license"),
            ('part = "stt"\ntitle = "t"\nsource = "s"\nlicense = "l"\nfiles = [{ url = "http://fake/a", path = "a", size = 3, sha256 = "' + "0" * 64 + '" }]', "https"),
            ('part = "stt"\ntitle = "t"\nsource = "s"\nlicense = "l"\nfiles = [{ url = "https://fake/a", path = "../a", size = 3, sha256 = "' + "0" * 64 + '" }]', "inside"),
            ('part = "stt"\ntitle = "t"\nsource = "s"\nlicense = "l"\nfiles = [{ url = "https://fake/a", path = "/etc/a", size = 3, sha256 = "' + "0" * 64 + '" }]', "inside"),
            ('part = "stt"\ntitle = "t"\nsource = "s"\nlicense = "l"\nfiles = [{ url = "https://fake/a", path = "a", size = 3, sha256 = "xyz" }]', "sha256"),
            (f'part = "stt"\ntitle = "t"\nsource = "s"\nlicense = "l"\nfiles = [{{ {good}, unpack = "a" }}]', "zip"),
            (f'part = "stt"\ntitle = "t"\nsource = "s"\nlicense = "l"\nfiles = [{{ {good} }}]\nwrite = [{{ path = "../x", text = "" }}]', "inside"),
            (f'part = "stt"\ntitle = "t"\nsource = "s"\nlicense = "l"\nnope = 1\nfiles = [{{ {good} }}]', "unknown"),
        ]:
            with self.subTest(what):
                with self.assertRaisesRegex(M.LedgerError, what):
                    M.read_ledger(self.write("[m]\n" + body))

    def ledger(self, files, write=""):
        rows = ",\n".join("{ " + ", ".join(f'{k} = "{v}"' if isinstance(v, str) else f"{k} = {v}" for k, v in x.items()) + " }" for x in files)
        return M.read_ledger(self.write(f'[m]\npart = "stt"\ntitle = "偽の耳"\nsource = "https://fake/"\nlicense = "MIT"\n'
                                        f'settings = {{ stt_model = "{{dir}}/m/a.bin", env = {{ HOME = "{{dir}}/h" }} }}\nfiles = [\n{rows}\n]\n{write}'))

    def test_a_fetch_shows_asks_checks_and_puts_in_place(self):
        a, z = b"abc" * 1000, a_zip({"speech": b"#!/bin/sh\n", "libspeech.so.4": b"so"}, {"libspeech.so": "libspeech.so.4"})
        ledger = self.ledger([{"url": "https://fake/a", "path": "m/a.bin", "size": len(a), "sha256": sha(a)},
                              {"url": "https://fake/z", "path": "z.zip", "size": len(z), "sha256": sha(z), "unpack": "tool"}],
                             'write = [{ path = "h/refs/main", text = "abc123" }]')
        to, said, op = os.path.join(self.d, "models"), [], Opener({"https://fake/a": a, "https://fake/z": z})
        self.assertEqual(M.fetch(["m"], ledger, to, ask=lambda q: "n", opener=op, say=said.append), {})
        self.assertEqual(op.calls, [])  # nothing is fetched without the owner's word
        shown = "\n".join(said)
        for words in ("https://fake/a", "MIT", "偽の耳", to, "2.9 KB"):
            self.assertIn(words, shown)
        got = M.fetch(["m"], ledger, to, ask=lambda q: "y", opener=op, say=said.append)
        self.assertEqual(got, {"m": {"stt_model": f"{to}/m/a.bin", "env": {"HOME": f"{to}/h"}}})
        with open(os.path.join(to, "m", "a.bin"), "rb") as f:
            self.assertEqual(f.read(), a)
        self.assertTrue(os.access(os.path.join(to, "tool", "speech"), os.X_OK))  # the run bit of the zip is kept
        self.assertEqual(os.readlink(os.path.join(to, "tool", "libspeech.so")), "libspeech.so.4")  # a link stays a link
        with open(os.path.join(to, "h", "refs", "main"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "abc123")
        self.assertEqual(M.state(ledger["m"], to, check=True), "here")
        n = len(op.calls)
        M.fetch(["m"], ledger, to, yes=True, opener=op, say=said.append)
        self.assertEqual(len(op.calls), n)  # what is here and checked is not fetched again
        freed = M.remove(["m"], ledger, to, say=said.append)
        self.assertGreater(freed, len(a))
        self.assertEqual(os.listdir(to), [])  # the entry's folders went with it; the models' folder stays
        self.assertEqual(M.state(ledger["m"], to), "none")

    def test_no_terminal_to_answer_at_fetches_nothing(self):
        def closed(q):
            raise EOFError
        a, said = b"abc", []
        op, ledger = Opener({"https://fake/a": a}), self.ledger([{"url": "https://fake/a", "path": "a", "size": 3, "sha256": sha(a)}])
        self.assertEqual(M.fetch(["m"], ledger, os.path.join(self.d, "none"), ask=closed, opener=op, say=said.append), {})
        self.assertEqual(op.calls, [])
        self.assertIn("--yes", "\n".join(said))

    def test_a_wrong_file_leaves_nothing_behind(self):
        a = b"abc" * 10
        for bad, what in ((b"abd" * 10, "SHA-256"), (a[:-1], "bytes"), (a + b"x", "more than")):
            with self.subTest(what):
                ledger = self.ledger([{"url": "https://fake/a", "path": "m/a.bin", "size": len(a), "sha256": sha(a)}])
                to = os.path.join(self.d, "w-" + what)
                with self.assertRaisesRegex(ValueError, what):
                    M.fetch(["m"], ledger, to, yes=True, opener=Opener({"https://fake/a": bad}), say=lambda m: None)
                self.assertEqual(os.listdir(os.path.join(to, "m")), [])  # no .part, no file
        with self.assertRaisesRegex(M.LedgerError, "no such entry"):
            M.fetch(["nope"], ledger, to, yes=True, say=lambda m: None)

    def test_a_zip_cannot_put_a_file_outside_its_folder(self):
        for bad in (a_zip({"ok": b"1"}, {"lib.so": "../../../etc/passwd"}), a_zip({"ok": b"1"}, {"lib.so": "/etc/passwd"})):
            ledger = self.ledger([{"url": "https://fake/z", "path": "z.zip", "size": len(bad), "sha256": sha(bad), "unpack": "tool"}])
            with self.assertRaisesRegex(M.LedgerError, "outside"):
                M.fetch(["m"], ledger, os.path.join(self.d, "links"), yes=True, opener=Opener({"https://fake/z": bad}), say=lambda m: None)
        z = a_zip({"ok": b"1", "../../escaped": b"2"})
        ledger = self.ledger([{"url": "https://fake/z", "path": "z.zip", "size": len(z), "sha256": sha(z), "unpack": "tool"}])
        to = os.path.join(self.d, "models")
        with self.assertRaisesRegex(M.LedgerError, "outside"):
            M.fetch(["m"], ledger, to, yes=True, opener=Opener({"https://fake/z": z}), say=lambda m: None)
        self.assertFalse(os.path.exists(os.path.join(self.d, "escaped")))
        self.assertFalse(os.path.exists(os.path.join(to, "tool")))

    def test_the_command(self):
        with self.assertRaises(SystemExit) as e:
            cli.main(["models", "--ledger", self.write("[m]\npart = 1"), "list"])
        self.assertIn("[m] needs title", str(e.exception.code))
        self.assertEqual(cli.main(["models", "list", "--dir", os.path.join(self.d, "none")]), 0)


if __name__ == "__main__":
    unittest.main()
