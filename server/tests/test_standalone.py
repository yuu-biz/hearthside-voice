"""hearthside on its own, with no house's server before it (S1, 2026-12-21): the owner's page at /, the owner's browser told by the
front's header (hearthside.logins: believed only from the front's process on this machine, a change only with the page's mark and
from the page), a token wins over the header, tokens carried over by their hash, the worker's CLI finding the server by the house's
settings. Over real HTTP, fake parts."""
import contextlib
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_serve as S  # noqa: E402
from hearthside import cli, config_file as F, logins as L, testing, tokens as T  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))
OWNER = "owner@example.com"


def ask(url, method="GET", headers=None, body=None):
    h = dict(headers or {})
    if body is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, method=method, headers=h, data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, dict(r.headers), (json.loads(raw) if r.headers.get_content_type() == "application/json" else raw.decode())
    except urllib.error.HTTPError as e:
        with e:
            return e.code, dict(e.headers), json.loads(e.read() or b"null")


class Standalone(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from hearthside import serve
        cls.d = tempfile.mkdtemp(prefix="hearthside-standalone-")
        cls.addClassCleanup(shutil.rmtree, cls.d, True)
        cfg = F.Config(S.write(cls.d, f"""
[server]
data = "home"
profiles = "{S.PROFILES}"
[auth]
login_header_uids = [{os.getuid()}]   # this test is the front here
origins = ["https://home.example.net:8395"]
[llm]
url = "http://127.0.0.1:9"
[voice]
worker = ["{{python}}", "{testing.SILENT}"]
[ears]
worker = ["{{python}}", "{testing.EARS}"]
"""))
        cls.cfg = cfg
        L.LoginFile(cfg.logins).add(OWNER)  # hearthside login add (the owner's names are hearthside's own, not in the settings)
        cls.tokens = T.TokenFile(cfg.tokens)
        cls.t = {r: cls.tokens.add(f"t-{r}", r) for r in T.ROLES}
        cls.server = serve.Server(cfg, logf=lambda m: None)
        cls.url, stop = S.on_http(cls.server.app)
        cls.addClassCleanup(stop)

    def errand(self, text="資料をまとめる"):
        e = self.server.companion.errands
        with e.lock:
            return e._add({"text": text, "heard": text, "context": "", "origin": {}})["id"]

    def test_the_owners_page_is_there_without_a_token_and_says_nothing_itself(self):
        st, h, html = ask(self.url + "/")
        self.assertEqual(st, 200)
        self.assertIn("依頼", html)
        self.assertIn("default-src 'none'", h["content-security-policy"])
        self.assertIn("frame-ancestors 'none'", h["content-security-policy"])
        self.assertEqual((h["x-content-type-options"], h["cache-control"]), ("nosniff", "no-store"))
        for name, kind in (("page.js", "text/javascript"), ("core.mjs", "text/javascript"), ("page.css", "text/css")):
            st, h, _ = ask(self.url + "/page/" + name)
            self.assertEqual((st, h["content-type"].split(";")[0]), (200, kind), name)
        for bad in ("/page/../__init__.py", "/page/index.html", "/page/nope.js"):
            self.assertIn(ask(self.url + bad)[0], (404,), bad)

    def test_the_owners_browser_by_the_fronts_header(self):
        st, _, x = ask(self.url + "/api/v1/errands?worker=false", headers={"Tailscale-User-Login": OWNER})
        self.assertEqual(st, 200)
        self.assertTrue(ask(self.url + "/api/v1/device", headers={"Tailscale-User-Login": OWNER})[2]["answers"])
        self.assertIn("place", ask(self.url + "/api/v1/settings", headers={"Tailscale-User-Login": OWNER})[2])
        st, _, x = ask(self.url + "/api/v1/errands", headers={"Tailscale-User-Login": "someone@example.com"})
        self.assertEqual((st, x["error"]["code"]), (401, "unauthenticated"))
        st, _, x = ask(self.url + "/api/v1/errands")
        self.assertEqual(st, 401)

    def test_a_change_by_the_header_needs_the_pages_mark_and_comes_from_the_page(self):
        tid = self.errand()
        path, body, who = self.url + f"/api/v1/errands/{tid}", {"state": "cancelled"}, {"Tailscale-User-Login": OWNER}
        st, _, x = ask(path, "POST", who, body)
        self.assertEqual((st, x["error"]["code"]), (403, "csrf"))
        st, _, x = ask(path, "POST", {**who, "X-Hearthside-Request": "1", "Origin": "https://evil.example"}, body)
        self.assertEqual((st, x["error"]["code"]), (403, "csrf"))
        st, _, x = ask(path, "POST", {**who, "X-Hearthside-Request": "1", "Origin": "https://home.example.net:8395"}, body)
        self.assertEqual((st, x["state"]), (200, "cancelled"))
        tid = self.errand()
        st, _, x = ask(self.url + f"/api/v1/errands/{tid}", "POST", {**who, "X-Hearthside-Request": "1"}, body)  # no Origin (same-origin fetch may leave it out)
        self.assertEqual(st, 200)
        st, _, _ = ask(self.url + f"/api/v1/errands/{tid}", "DELETE", {**who, "X-Hearthside-Request": "1"})
        self.assertEqual(st, 200)

    @unittest.skipUnless(os.path.exists("/proc/net/tcp"), "needs /proc/net/tcp")
    def test_the_header_is_believed_on_a_kept_connection(self):
        """The front keeps its connection and sends many requests on it: each is accepted."""
        c = http.client.HTTPConnection("127.0.0.1", int(self.url.rsplit(":", 1)[1]), timeout=30)
        self.addCleanup(c.close)
        for i in range(50):
            c.request("GET", "/api/v1/errands", headers={"Tailscale-User-Login": OWNER})
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 200, i)

    def test_a_token_decides_and_the_header_is_not_looked_at(self):
        st, _, x = ask(self.url + "/api/v1/errands", headers={"Authorization": "Bearer " + self.t["client"], "Tailscale-User-Login": OWNER})
        self.assertEqual(st, 403)  # the PC app, not the owner, whatever the front says of the user
        st, _, x = ask(self.url + "/api/v1/errands", headers={"Authorization": "Bearer nope", "Tailscale-User-Login": OWNER})
        self.assertEqual(st, 401)

    def test_the_page_asks_only_the_paths_of_the_contract(self):
        with open(os.path.join(ROOT, "contract", "hearthside-api-v1.json"), encoding="utf-8") as f:
            routes = json.load(f)["routes"]
        rx = [(r["method"], re.compile("^" + re.sub(r"\\\{\w+\\\}", "[^/]+", re.escape(r["path"])) + "$")) for r in routes]
        with open(os.path.join(ROOT, "server", "hearthside", "page", "page.js"), encoding="utf-8") as f:
            src = f.read()
        used = re.findall(r'call\("(GET|POST|PUT|DELETE)", [`"](/[^`"?]*)', src)
        self.assertGreaterEqual(len(used), 8)
        for method, path in used:
            path = "/api/v1" + re.sub(r"\$\{[^}]+\}", "x", path)
            if path == "/api/v1/":
                continue  # "/" + a file's url as the list gives it (errands/{tid}/files/{n})
            with self.subTest(f"{method} {path}"):
                self.assertTrue(any(m == method and r.match(path) for m, r in rx), f"{method} {path}: not in the contract")


class Logins(unittest.TestCase):
    """Whose process opened the connection, from a /proc/net of a test's own."""

    def proc(self, rows):
        d = tempfile.mkdtemp(prefix="hearthside-proc-")
        self.addCleanup(shutil.rmtree, d, True)
        head = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        with open(os.path.join(d, "tcp"), "w") as f:
            f.write(head + "".join(f"   0: {L._hex4(*a)} {L._hex4(*b)} 01 00000000:00000000 00:00000000 00000000  {uid}        0 1\n" for a, b, uid in rows if ":" not in a[0]))
        with open(os.path.join(d, "tcp6"), "w") as f:
            f.write(head + "".join(f"   0: {L._hex6(*a)} {L._hex6(*b)} 01 00000000:00000000 00:00000000 00000000  {uid}        0 1\n" for a, b, uid in rows if ":" in a[0]))
        return d

    def test_the_header_is_believed_only_from_the_fronts_process(self):
        d = self.proc([(("127.0.0.1", 50000), ("127.0.0.1", 8395), 0), (("127.0.0.1", 50001), ("127.0.0.1", 8395), 1000), (("::1", 50002), ("::1", 8395), 0)])
        lg = L.OwnerLogins([OWNER], uids=[0], proc=d)
        h = {"tailscale-user-login": OWNER}
        self.assertEqual(lg.who({"client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8395)}, h, "GET"), OWNER)
        self.assertEqual(lg.who({"client": ("::1", 50002), "server": ("::1", 8395)}, h, "GET"), OWNER)
        for client in (("127.0.0.1", 50001), ("127.0.0.1", 59999), ("192.0.2.5", 50000)):
            with self.subTest(client=client), self.assertRaises(L.Untrusted):
                lg.who({"client": client, "server": ("127.0.0.1", 8395)}, h, "GET")
        self.assertIsNone(lg.who({"client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8395)}, {"tailscale-user-login": "x@y"}, "GET"))
        self.assertFalse(L.OwnerLogins())  # none listed: the header is not looked at

    def test_only_an_open_connection_that_a_program_holds_tells_its_uid(self):
        for host, hexed in (("127.0.0.1", L._hex4), ("::1", L._hex6)):
            c, s = (host, 50000), (host, 8395)
            want = (hexed(*c), hexed(*s))

            def table(state="01", uid=0, inode=77, want=want):
                rows = ((want[1], want[0], "01", 1000, 55), (*want, state, uid, inode))  # the server's end is listed too
                return "  sl  local_address rem_address   st\n" + "".join(
                    f"   {i}: {a} {b} {st} 00000000:00000000 00:00000000 00000000  {u}        0 {n} 1 0 20 4 0 10 -1\n" for i, (a, b, st, u, n) in enumerate(rows))
            there, missed = table(), table(want=(hexed(host, 1), want[1]))
            for name, reads, uid, n in (("open", [there], 0, 1), ("another user's", [table(uid=1002)], 1002, 1),
                                        ("closed", [table("04", inode=0), there], None, 1), ("closing", [table("05"), there], None, 1),
                                        ("no holder", [table(inode=0), there], None, 1), ("the other end closed", [table("08"), there], None, 1),
                                        ("missed once", [missed, there], 0, 2), ("not there", [missed] * 9, None, 3)):
                with self.subTest(name, host=host), unittest.mock.patch.object(L, "_read", side_effect=reads) as r:
                    self.assertEqual(L.peer_uid(c, s), uid)
                    self.assertEqual(r.call_count, n)

    def test_a_change_needs_the_mark_and_an_origin_of_the_page(self):
        d = self.proc([(("127.0.0.1", 50000), ("127.0.0.1", 8395), 0)])
        lg = L.OwnerLogins([OWNER], proc=d, origins=["https://home.example.net:8395"])
        scope = {"client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8395)}
        h = {"tailscale-user-login": OWNER, "host": "127.0.0.1:8395"}
        with self.assertRaises(L.NotThisPage):
            lg.who(scope, h, "POST")
        with self.assertRaises(L.NotThisPage):
            lg.who(scope, {**h, "x-hearthside-request": "1", "origin": "https://evil.example"}, "PUT")
        self.assertEqual(lg.who(scope, {**h, "x-hearthside-request": "1", "origin": "https://home.example.net:8395"}, "POST"), OWNER)
        self.assertEqual(lg.who(scope, {**h, "x-hearthside-request": "1", "origin": "http://127.0.0.1:8395"}, "DELETE"), OWNER)  # the host asked


class LoginNames(unittest.TestCase):
    """hearthside login add|remove|list: the owner's names in a file of its own, read again when it changes."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hearthside-logins-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.cfg = S.write(self.d, '[server]\ndata = "home"\n')

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = cli.main([*args, "--config", self.cfg])
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), err.getvalue()

    def test_names_by_the_cli_in_a_file_of_its_own(self):
        self.assertEqual(self.run_cli("login", "add", OWNER)[0], 0)
        self.assertIn("もうあります", self.run_cli("login", "add", OWNER)[2])
        self.assertEqual(self.run_cli("login", "add", "second@example.com")[0], 0)
        rc, out, _ = self.run_cli("login", "list")
        self.assertEqual([x.split("\t")[0] for x in out.splitlines()], [OWNER, "second@example.com"])
        path = os.path.join(self.d, "home", "logins.json")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(self.run_cli("login", "remove", "second@example.com")[0], 0)
        self.assertNotEqual(self.run_cli("login", "remove", "second@example.com")[0], 0)
        self.assertNotEqual(self.run_cli("login", "add", "two words")[0], 0)
        self.assertEqual(L.LoginFile(path).names(), {OWNER})

    def test_the_file_is_read_again_when_it_changes(self):
        f = L.LoginFile(os.path.join(self.d, "logins.json"))
        lg = L.OwnerLogins(file=f)
        self.assertFalse(lg)
        f.add(OWNER)
        self.assertTrue(lg)
        self.assertEqual(lg.logins, {OWNER})
        lg2 = L.OwnerLogins(["listed@example.com"], file=os.path.join(self.d, "logins.json"))
        self.assertEqual(lg2.logins, {OWNER, "listed@example.com"})
        f.remove(OWNER)
        self.assertEqual(lg2.logins, {"listed@example.com"})


class Moving(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hearthside-moving-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.cfg = S.write(self.d, '[server]\ndata = "home"\n')

    def test_a_token_made_elsewhere_comes_by_its_hash(self):
        token = "made-by-another-server-0123456789abcdef"
        h = hashlib.sha256(token.encode()).hexdigest()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), unittest.mock.patch("sys.stdin", io.StringIO(h + "\n")):
            self.assertEqual(cli.main(["token", "import", "pc-app", "--answers", "--config", self.cfg]), 0)
        self.assertNotIn(h, out.getvalue() + err.getvalue())
        f = T.TokenFile(os.path.join(self.d, "home", "tokens.json"))
        c = f.who(token)
        self.assertEqual((c.name, c.role, c.scopes), ("pc-app", "client", {"companion", "answers"}))
        for bad in ("abc", "g" * 64, ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                f.add_hash("x", "client", bad)
        with self.assertRaises(ValueError):
            f.add_hash("again", "client", h)  # the same token under another name
        with self.assertRaises(ValueError):
            f.add_hash("w", "worker", hashlib.sha256(b"w").hexdigest(), answers=True)
        f.add_hash("assistant", "worker", hashlib.sha256(b"assistant-token").hexdigest())
        self.assertEqual(f.who("assistant-token").scopes, {"tasks"})

    def test_the_workers_cli_finds_the_server_by_the_houses_settings(self):
        import subprocess
        house = os.path.join(self.d, "house.json")
        with open(house, "w") as f:
            json.dump({"url": "http://127.0.0.1:1234"}, f)
        code = "from hearthside.worker import cli; print(cli.URL)"
        env = {k: v for k, v in os.environ.items() if k != "ERRANDS_URL"}
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, env={**env, "ERRANDS_HOUSE": house})
        self.assertEqual(r.stdout.strip(), "http://127.0.0.1:1234")
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, env={**env, "ERRANDS_HOUSE": ""})
        self.assertEqual(r.stdout.strip(), "http://127.0.0.1:8395")  # hearthside serve's own


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
