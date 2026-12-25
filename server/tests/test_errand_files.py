"""Files with an errand's result (T2, 2026-12-21): the worker puts what it made with hearthside-errands done --file, over real HTTP
with real tokens (hearthside serve); the list shows them (`files`) and a client of the companion reads them; what is not a kept
type, too large, not the claim's or after the errand ended is refused; taking the errand off the list takes its files too."""
import contextlib
import io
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
import test_serve as S  # noqa: E402
from hearthside import config_file as F, errands as E, testing, tokens as T  # noqa: E402
from hearthside.worker import cli  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 17  # enough of a picture's head
TEXT = "ソラのメモ\n- 京都の宿 3 軒\n".encode()


def put(url, token, data, name, claim):
    q = urllib.parse.urlencode({"name": name, "claim": claim})
    req = urllib.request.Request(f"{url}?{q}", method="POST", data=data, headers={"Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, json.loads(e.read())


def get(url, token):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.read(), dict(e.headers)


class Files(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from hearthside import serve
        cls.d = tempfile.mkdtemp(prefix="hearthside-files-")
        cls.addClassCleanup(shutil.rmtree, cls.d, True)
        cfg = F.Config(S.write(cls.d, f"""
[server]
data = "home"
profiles = "{S.PROFILES}"
[llm]
url = "http://127.0.0.1:9"
[voice]
worker = ["{{python}}", "{testing.SILENT}"]
[ears]
worker = ["{{python}}", "{testing.EARS}"]
"""))
        cls.tokens = T.TokenFile(cfg.tokens)
        cls.t = {r: cls.tokens.add(f"t-{r}", r) for r in T.ROLES}
        cls.server = serve.Server(cfg, logf=lambda m: None)
        cls.url, stop = S.on_http(cls.server.app)
        cls.addClassCleanup(stop)
        tf = os.path.join(cls.d, "worker.token")
        with open(os.open(tf, os.O_CREAT | os.O_WRONLY, 0o600), "w") as f:
            f.write(cls.t["worker"])
        cls.cli_was = (cli.URL, cli.TOKEN_FILE)
        cli.URL, cli.TOKEN_FILE = cls.url, tf

    @classmethod
    def tearDownClass(cls):
        cli.URL, cli.TOKEN_FILE = cls.cli_was

    def setUp(self):
        self.e = self.server.companion.errands
        with self.e.lock:
            self.tid = self.e._add({"text": "ロゴの絵を作る", "heard": "ロゴの絵を作って", "context": "", "origin": {}})["id"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["take", self.tid]), 0)
        self.ticket = out.getvalue().split("札: ")[1].split()[0]
        self.claim = self.ticket.split(".")[1]
        self.where = os.path.join(self.d, "files")
        os.makedirs(self.where, exist_ok=True)

    def file(self, name, data):
        p = os.path.join(self.where, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_done_with_files_and_a_client_reads_them(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(["done", self.ticket, "--summary", "ロゴの絵ができたよ。", "--file", self.file("logo.png", PNG), "--file", self.file("メモ.md", TEXT)])
        self.assertEqual(rc, 0, out.getvalue())
        status, v = S.call(self.url + "/api/v1/errands", "GET", self.t["worker"])
        t = next(x for x in v["errands"] if x["id"] == self.tid)
        self.assertEqual((t["state"], [(f["name"], f["type"], f["size"]) for f in t["files"]]),
                         ("done", [("logo.png", "image/png", len(PNG)), ("メモ.md", "text/markdown; charset=utf-8", len(TEXT))]))
        self.assertEqual(t["files"][0]["url"], f"errands/{self.tid}/files/1")
        status, body, head = get(self.url + "/api/v1/" + t["files"][0]["url"], self.t["client"])  # the PC app (scope companion)
        self.assertEqual((status, body, head["content-type"]), (200, PNG, "image/png"))
        self.assertEqual((head["content-security-policy"], head["x-content-type-options"]), ("sandbox", "nosniff"))
        self.assertIn("filename*=UTF-8''", head["content-disposition"])
        self.assertEqual(get(self.url + "/api/v1/" + t["files"][1]["url"], self.t["client"])[1], TEXT)
        self.assertEqual(get(self.url + "/api/v1/" + t["files"][0]["url"], self.t["page"])[0], 403)  # generate only: not this
        d = self.e.files_dir(self.tid)
        self.assertEqual({oct(os.stat(os.path.join(d, x)).st_mode & 0o777) for x in os.listdir(d)}, {"0o600"})
        self.assertEqual(oct(os.stat(d).st_mode & 0o777), "0o700")
        self.assertEqual(S.call(self.url + f"/api/v1/errands/{self.tid}", "DELETE", self.t["owner"])[0], 200)  # off the list: its files too
        self.assertFalse(os.path.exists(d))

    def test_what_is_refused(self):
        u = self.url + f"/api/v1/errands/{self.tid}/files"
        w = self.t["worker"]
        self.assertEqual(put(u, w, b"not a picture", "x.png", self.claim)[0], 400)  # its name and its contents disagree
        self.assertEqual(put(u, w, b"<svg/>", "x.svg", self.claim)[0], 400)  # not a kept type
        self.assertEqual(put(u, w, PNG, "x.png", "wrong")[0], 409)  # not the claim's
        self.assertEqual(put(u, self.t["client"], PNG, "x.png", self.claim)[0], 403)  # no scope tasks
        was = E.FILE_MAX_BYTES
        E.FILE_MAX_BYTES = 100
        try:
            self.assertEqual(put(u, w, PNG + b"\x00" * 200, "x.png", self.claim)[0], 413)
        finally:
            E.FILE_MAX_BYTES = was
        status, v = put(u, w, PNG, "../../etc/a\"b.png", self.claim)
        self.assertEqual((status, v["name"]), (200, "ab.png"))  # the last part of the name, nothing a path or a header could use
        self.assertEqual(S.call(self.url + f"/api/v1/errands/{self.tid}", "POST", w, {"state": "done", "claim": self.claim, "summary": "できた"})[0], 200)
        self.assertEqual(put(u, w, PNG, "late.png", self.claim)[0], 409)  # after done
        self.assertEqual(get(self.url + f"/api/v1/errands/{self.tid}/files/9", self.t["client"])[0], 404)
        self.assertEqual([x for x in os.listdir(self.e.files_dir()) if x.startswith(".incoming")], [])  # nothing left half written

    def test_the_type_is_its_name_and_its_head(self):
        self.assertEqual(E.file_type("a.PNG", PNG[:16]), "image/png")
        self.assertEqual(E.file_type("a.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 12), "image/jpeg")
        self.assertEqual(E.file_type("a.pdf", b"%PDF-1.7\n"), "application/pdf")
        self.assertEqual(E.file_type("a.txt", "あい".encode()[:4]), "text/plain; charset=utf-8")  # cut in the middle of a letter
        self.assertIsNone(E.file_type("a.txt", b"\x00\x01binary"))
        self.assertIsNone(E.file_type("a.html", b"<html>"))
        self.assertEqual(E.file_name("C:\\\\x\\\\y.png"), "y.png")
        self.assertEqual(E.file_name(""), "file")


if __name__ == "__main__":
    unittest.main()
