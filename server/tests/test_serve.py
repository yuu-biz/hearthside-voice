"""hearthside's server of its own (hearthside serve, docs/serve.md): the settings file (config_file), the tokens (tokens) and
the server made of them (serve) over real HTTP, on fake parts (the fake head, voice and ears of tests/fake_house.py). No GPU, no model.

Run: cd server && ../.venv/bin/python -m unittest tests.test_serve -v
"""
import contextlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_house as H  # noqa: E402
from hearthside import cli, config_file as F, desk as D, testing, tokens as T  # noqa: E402

PROFILES = os.path.join(H.REPO, H.PROFILES)


def on_http(app):
    """app on uvicorn over real HTTP (127.0.0.1, a free port): (its url, a stop())."""
    import uvicorn
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=uv.run, daemon=True)
    thread.start()

    def stop():
        D.EXIT.set()
        uv.should_exit = True
        thread.join(timeout=20)
        D.EXIT.clear()
    t0 = time.time()
    while not uv.started and time.time() - t0 < 30:
        time.sleep(0.05)
    return f"http://127.0.0.1:{uv.servers[0].sockets[0].getsockname()[1]}", stop


def call(url, method="GET", token=None, body=None, timeout=30):
    h = {"Authorization": "Bearer " + token} if token else {}
    if body is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode(), headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode()
            return r.status, (json.loads(text) if r.headers.get_content_type() == "application/json" else text)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, json.loads(e.read())


def write(d, text, name="config.toml"):
    """A config file. One on the tests' characters (PROFILES) talks with their luna unless it says whom (the default id is luna too: the bundled one)."""
    if PROFILES in text and not re.search(r"(?m)^profile\s*=", text):
        text = re.sub(r"(?m)^\[companion\]$", '[companion]\nprofile = "luna"', text, count=1) if re.search(r"(?m)^\[companion\]$", text) \
            else text + '\n[companion]\nprofile = "luna"\n'
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    return p


class Settings(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hearthside-cfg-")
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_what_is_not_written_is_the_default_and_paths_are_read_from_the_files_folder(self):
        c = F.Config(write(self.d, ""))
        self.assertEqual((c.host, c.port), ("127.0.0.1", 8395))
        self.assertEqual(c.data, os.path.expanduser("~/.local/share/hearthside"))
        self.assertEqual(c.profiles, os.path.join(self.d, "profiles"))
        self.assertEqual(c.tokens, os.path.join(c.data, "tokens.json"))
        c = F.Config(write(self.d, '[server]\ndata = "home"\nprofiles = "/abs/profiles"\n[llm]\nurl = "http://127.0.0.1:9000/"\n'))
        p = F.FilePlaces(c)
        self.assertEqual(p.data(), os.path.join(self.d, "home"))
        self.assertEqual(p.profiles, "/abs/profiles")
        self.assertEqual(p.llm(), {"url": "http://127.0.0.1:9000", "load_timeout_seconds": 30})
        self.assertEqual(c.tokens, os.path.join(self.d, "home", "tokens.json"))

    def test_it_listens_on_this_machine_unless_told_otherwise(self):
        for listen in ("0.0.0.0:8395", "192.168.1.5:8395", "[::]:8395", "example.org:80"):
            with self.subTest(listen), self.assertRaisesRegex(F.ConfigError, "allow_remote"):
                F.Config(write(self.d, f'[server]\nlisten = "{listen}"\n'))
        for listen in ("127.0.0.1:1", "localhost:8395", "[::1]:8395", "127.0.0.2:8395"):
            with self.subTest(listen):
                F.Config(write(self.d, f'[server]\nlisten = "{listen}"\n'))
        c = F.Config(write(self.d, '[server]\nlisten = "0.0.0.0:9000"\nallow_remote = true\n'))
        self.assertEqual((c.host, c.port), ("0.0.0.0", 9000))

    def test_a_wrong_file_says_what_is_wrong(self):
        for text, says in (("[nope]\n", "unknown sections nope"), ("[server]\nlisten = \"8395\"\n", "host:port"),
                           ("[server]\nlisten = \"127.0.0.1:0\"\n", "no such port"), ("server = 1\n", "must be a table"),
                           ("[server\n", "config.toml"), ("[house]\ngate = \"nocolon\"\n", "module:name")):
            with self.subTest(text), self.assertRaisesRegex(F.ConfigError, says):
                F.Config(write(self.d, text)).part("gate")
        with self.assertRaisesRegex(F.ConfigError, "cannot read"):
            F.Config(os.path.join(self.d, "none.toml"))

    def test_the_commands_and_the_houses_parts(self):
        mod = write(self.d, "class Gate:\n    def __init__(self, cfg):\n        self.cfg = cfg\n", "my_house_part.py")
        c = F.Config(write(self.d, '[voice]\nworker = ["{python}", "{TTS}", "--x"]\n[ears]\nworker = ["/bin/ears"]\n'
                                   f'[house]\npaths = ["."]\ngate = "{os.path.basename(mod)[:-3]}:Gate"\n'))
        self.assertEqual(F.FilePlaces(c).voice_worker(), [sys.executable, F.voice_worker.TTS, "--x"])
        self.assertEqual(F.ears_worker(c), ["/bin/ears"])
        self.assertIs(c.part("gate").cfg, c)
        self.assertIsNone(c.part("voices"))
        c = F.Config(write(self.d, '[voice]\nirodori_repo = "irodori"\n'))
        self.assertEqual(F.FilePlaces(c).voice_worker(), [os.path.join(self.d, "irodori", ".venv", "bin", "python"), F.voice_worker.TTS])
        self.assertIsNone(F.ears_worker(c))
        with self.assertRaisesRegex(F.ConfigError, "list of strings"):
            c.command("speak")


    def test_the_example_file_makes_a_server(self):
        """examples/serve/config.toml as it is (but its data in the test's folder): its character is read."""
        from hearthside import serve
        c = F.Config(os.path.join(H.REPO, "examples", "serve", "config.toml"))
        self.assertEqual((c.host, c.port), ("127.0.0.1", 8395))
        c.data, c.tokens = self.d, os.path.join(self.d, "tokens.json")
        s = serve.Server(c, logf=lambda m: None)
        self.assertEqual(s.companion.character["name"], "ルナ")


class Tokens(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hearthside-tokens-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.path = os.path.join(self.d, "home", "tokens.json")
        self.f = T.TokenFile(self.path)

    def test_only_a_hash_is_kept_in_a_file_of_the_owners_alone(self):
        token = self.f.add("pc", "client")
        self.assertGreaterEqual(len(token), 40)
        with open(self.path, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(token, text)
        self.assertIn(T.digest(token), text)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.path)).st_mode), 0o700)
        self.assertEqual(self.f.list(), [{"name": "pc", "role": "client", "private_voices": False, "made": self.f.list()[0]["made"], "answers": False}])
        self.assertNotIn("hash", json.dumps(self.f.list()))

    def test_who_a_token_is_and_what_its_role_may_do(self):
        tokens = {r: self.f.add(f"x-{r}", r) for r in T.ROLES}
        for role, token in tokens.items():
            c = self.f.who(token)
            self.assertEqual((c.name, c.role, c.scopes, c.owner), (f"x-{role}", role, T.ROLES[role], role == "owner"))
        self.assertTrue(self.f.who(tokens["owner"]).private_voices)
        self.assertFalse(self.f.who(tokens["client"]).private_voices)
        self.assertTrue(self.f.who(self.f.add("phone", "client", private_voices=True)).private_voices)
        for bad in ("", "nope", tokens["client"] + "x", T.digest(tokens["client"])):
            self.assertIsNone(self.f.who(bad))

    def test_the_mark_answers_is_a_clients_alone_and_is_put_on_and_taken_off_with_the_token_kept(self):
        """T3: a client's token may answer what an errand asks; no role has the mark by itself."""
        token = self.f.add("mine", "client", answers=True)
        self.assertEqual(self.f.who(token).scopes, {"companion", "answers"})
        other = self.f.add("guest", "client")
        self.assertEqual(self.f.who(other).scopes, {"companion"})
        self.assertTrue(self.f.mark("guest", True))
        self.assertEqual(self.f.who(other).scopes, {"companion", "answers"})  # the same token, at the next request
        self.assertTrue(self.f.mark("guest", False))
        self.assertEqual(self.f.who(other).scopes, {"companion"})
        self.assertFalse(self.f.mark("nobody", True))
        for role in ("owner", "page", "worker"):
            with self.subTest(role=role), self.assertRaises(ValueError):
                self.f.add(f"x-{role}", role, answers=True)
        self.f.add("w", "worker")
        with self.assertRaises(ValueError):
            self.f.mark("w", True)
        self.assertEqual({e["name"]: e["answers"] for e in self.f.list()}, {"mine": True, "guest": False, "w": False})
        for r in T.ROLES:
            self.assertNotIn("answers", T.ROLES[r])

    def test_names_are_one_each_and_a_removed_token_is_refused_at_once(self):
        token = self.f.add("pc")
        with self.assertRaisesRegex(ValueError, "already"):
            self.f.add("pc")
        for bad in ("", "a b", "../x", "x" * 65):
            with self.assertRaises(ValueError):
                self.f.add(bad)
        with self.assertRaisesRegex(ValueError, "no such role"):
            self.f.add("y", "root")
        other = T.TokenFile(self.path)  # another process (the CLI) writes; the server's own reads it again
        self.assertEqual(other.who(token).name, "pc")
        self.assertTrue(T.TokenFile(self.path).remove("pc"))
        self.assertIsNone(other.who(token))
        self.assertFalse(other.remove("pc"))


class Serve(unittest.TestCase):
    """The server of a settings file, over real HTTP, with real tokens."""

    @classmethod
    def setUpClass(cls):
        from hearthside import serve
        cls.d = tempfile.mkdtemp(prefix="hearthside-serve-")
        cls.addClassCleanup(shutil.rmtree, cls.d, True)
        cls.head = H.Head()
        cls.addClassCleanup(cls.head.stop)
        cfg = F.Config(write(cls.d, f"""
[server]
data = "home"
profiles = "{PROFILES}"
[llm]
url = "{cls.head.url}"
load_timeout_seconds = 10
[voice]
worker = ["{{python}}", "{testing.SILENT}"]
[ears]
worker = ["{{python}}", "{testing.EARS}"]
[companion]
stt_vad = false
reactions = false
prime = false
intent_llm = false
"""))
        cls.tokens = T.TokenFile(cfg.tokens)
        cls.t = {r: cls.tokens.add(f"t-{r}", r) for r in T.ROLES}
        cls.server = serve.Server(cfg, logf=lambda m: None)
        cls.url, stop = on_http(cls.server.app)
        cls.addClassCleanup(stop)

    def ask(self, method, path, token=None, body=None, timeout=30):
        return call(self.url + path, method, token, body, timeout)

    def test_without_a_token_or_with_a_wrong_one_it_is_refused_in_the_contracts_shape(self):
        for token in (None, "nope", T.digest(self.t["owner"])):
            with self.subTest(token=token):
                status, x = self.ask("GET", "/api/v1/device", token)
                self.assertEqual((status, x["error"]["code"]), (401, "unauthenticated"))
        status, x = self.ask("GET", "/api/v1/nope", self.t["owner"])
        self.assertEqual((status, x["error"]["code"]), (404, "not_found"))
        self.assertEqual(self.ask("GET", "/api/v1/health"), (200, {"ok": True, "version": cli.__version__}))

    def test_each_role_gets_what_its_scopes_say(self):
        may = {"/api/v1/device": {"owner", "client"}, "/api/v1/conversation": {"owner", "page"}, "/api/v1/errands": {"owner", "worker"}}
        for path, roles in may.items():
            for role, token in self.t.items():
                with self.subTest(path, role=role):
                    status, x = self.ask("GET", path, token)
                    self.assertEqual(status, 200 if role in roles else 403, x)
                    if status == 403:
                        self.assertEqual(x["error"]["code"], "forbidden")

    def test_a_marked_client_answers_what_an_errand_asks_and_an_unmarked_one_is_refused(self):
        e = self.server.companion.errands
        t = e._add({"text": "送る", "heard": "送って"})
        claim = e.update(t["id"], "running", None, None, "w")["claim"]
        t = e.update(t["id"], "asking", None, None, "w", claim=claim, ask="メールを送る")
        body = {"ask_id": t["ask"]["id"], "yes": True}
        self.assertEqual(self.ask("POST", f"/api/v1/errands/{t['id']}/answer", self.t["client"], body)[0], 403)
        mine = self.tokens.add("mine", "client", answers=True)
        self.addCleanup(self.tokens.remove, "mine")
        self.assertEqual(self.ask("GET", "/api/v1/device", mine)[1]["answers"], True)
        self.assertEqual(self.ask("GET", "/api/v1/device", self.t["client"])[1]["answers"], False)
        status, x = self.ask("POST", f"/api/v1/errands/{t['id']}/answer", mine, body)
        self.assertEqual((status, x["state"], x["ask"]["by"]), (200, "written", "mine"))

    def test_a_token_made_while_it_runs_is_let_in_and_a_removed_one_is_not(self):
        token = self.tokens.add("late", "client")
        self.assertEqual(self.ask("GET", "/api/v1/device", token)[0], 200)
        self.tokens.remove("late")
        self.assertEqual(self.ask("GET", "/api/v1/device", token)[0], 401)

    def test_a_start_while_the_gpu_is_taken_is_told_so(self):
        """409 gpu_busy in the one shape, whatever exception the house's gate has (a 500 before 0.4.32); it can be started after."""
        class HouseBusy(Exception):  # a house's own, not a subclass of companion_ports.GpuBusy
            def __init__(self, holder):
                super().__init__("gpu0 is in use")
                self.holder = holder
        gate = self.server.companion.gate
        held = {"owner": "other-job", "since": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - 300))}
        with mock.patch.object(gate, "Busy", HouseBusy, create=True), mock.patch.object(gate, "holder", lambda: held):
            for path in ("/api/v1/conversation/start", "/api/v1/companion/start"):
                status, x = self.ask("POST", path, self.t["owner"], {"llm": True})
                self.assertEqual((status, x["error"]["code"], x["error"]["holder"]["owner"]), (409, "gpu_busy", "other-job"), x)
                self.assertRegex(x["error"]["message"], "GPU を、.*other-job.*使っています（[45] 分前から）")
            self.assertEqual(self.ask("GET", "/api/v1/conversation", self.t["owner"])[1]["state"], "stopped")
            status, x = self.ask("POST", "/api/v1/device/summon", self.t["client"], {})
            self.assertEqual((status, x["state"], x["reason"]), (200, "busy", "gpu_busy"))  # the PC app's way in
        with mock.patch.object(gate, "busy", lambda: "家のほかの仕事が使っています"):
            status, x = self.ask("POST", "/api/v1/conversation/start", self.t["owner"], {})
            self.assertEqual((status, x["error"]["code"]), (409, "portal_busy"))

    def test_the_companion_runs_on_the_parts_the_file_names(self):
        """Started, it answers with the head of [llm] in the voice of [voice] worker (the fake ones)."""
        status, x = self.ask("POST", "/api/v1/conversation/start", self.t["owner"], {})
        self.assertIn(status, (200, 202), x)
        t0 = time.time()
        while self.ask("GET", "/api/v1/conversation", self.t["owner"])[1]["state"] != "ready":
            self.assertLess(time.time() - t0, 60, "the companion did not start")
            time.sleep(0.2)
        status, text = self.ask("POST", "/api/v1/conversation/chat", self.t["client"], {"text": "こんにちは"}, timeout=60)
        self.assertEqual(status, 200)
        events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["reply"], "".join(H.REPLY))
        self.assertEqual(sum(e["type"] == "audio" for e in events), 2)  # the fake voice of [voice] worker made the clips
        # a line while a summary is being written: not 409 busy; the summary gives way
        comp, self.head.summary_delay = self.server.companion, 0.3
        comp.history.state["messages"] += [{"role": "user", "content": "あ" * 40}, {"role": "assistant", "content": "い" * 40}] * 8
        th = threading.Thread(target=comp._summarize, daemon=True)
        th.start()
        t0 = time.time()
        while not comp.summarizing and time.time() - t0 < 5:
            time.sleep(0.01)
        status, text = self.ask("POST", "/api/v1/conversation/chat", self.t["client"], {"text": "ねえ"}, timeout=60)
        self.head.summary_delay = 0.0
        th.join(10)
        self.assertEqual(status, 200, text)
        self.assertEqual([json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")][-1]["type"], "done")
        self.assertGreaterEqual(comp.summary_stops, 1)
        self.assertEqual(self.ask("POST", "/api/v1/conversation/stop", self.t["owner"])[0], 200)


HOUSE_MODULE = """
from hearthside import companion_ports as ports, config_file, web

calls = []


def house(cfg):
    def may_start(c):
        if c.name == "t-late-night":
            raise web.ApiError(423, "reserved_window", "not now")
    return ports.House(config_file.FilePlaces(cfg), reserved=lambda: None, may_start=may_start,
                       relay=lambda comp: ("relay of", comp), started=lambda s: calls.append("started"), stopped=lambda s: calls.append("stopped"))


def routes(app, server):
    @app.get("/house/hello")
    def hello():
        return {"character": server.companion.character["name"], "relay": server.relay[0]}
"""


class HouseHooks(unittest.TestCase):
    """[house] house (the whole House, with its hooks) and [house] routes (the house's own paths)."""

    def test_the_house_gives_its_ports_its_hooks_and_its_paths(self):
        from hearthside import serve
        d = tempfile.mkdtemp(prefix="hearthside-hooks-")
        self.addCleanup(shutil.rmtree, d, True)
        write(d, HOUSE_MODULE, "hooks_house.py")
        cfg = F.Config(write(d, f'[server]\ndata = "home"\nprofiles = "{PROFILES}"\n[house]\npaths = ["."]\nhouse = "hooks_house:house"\nroutes = "hooks_house:routes"\n'))
        tokens = T.TokenFile(cfg.tokens)
        late = tokens.add("t-late-night", "owner")
        s = serve.Server(cfg, logf=lambda m: None)
        self.assertIsInstance(s.house.auth, T.TokenAuth)  # the house gave none: the token file's
        self.assertEqual(s.relay, ("relay of", s.companion))
        import hooks_house
        url, stop = on_http(s.app)
        try:
            self.assertEqual(hooks_house.calls, ["started"])
            self.assertEqual(call(url + "/house/hello"), (200, {"character": "ルナ", "relay": "relay of"}))
            status, x = call(url + "/api/v1/conversation/start", "POST", late, {})
            self.assertEqual((status, x["error"]["code"]), (423, "reserved_window"))
        finally:
            stop()
        self.assertEqual(hooks_house.calls, ["started", "stopped"])
        sys.modules.pop("hooks_house", None)


class Command(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hearthside-cli-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.cfg = write(self.d, '[server]\ndata = "home"\n')

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_a_token_is_shown_once_and_never_again(self):
        code, out, err = self.run_cli("token", "add", "pc", "--config", self.cfg)
        token = out.strip()
        self.assertEqual(code, 0)
        self.assertIn("1 回だけ", err)
        self.assertEqual(T.TokenFile(os.path.join(self.d, "home", "tokens.json")).who(token).name, "pc")
        code, out, _ = self.run_cli("token", "list", "--config", self.cfg)
        self.assertTrue(out.startswith("pc\tclient\t-\t-\t"))
        self.assertEqual(self.run_cli("token", "answers", "pc", "on", "--config", self.cfg)[0], 0)
        self.assertTrue(self.run_cli("token", "list", "--config", self.cfg)[1].startswith("pc\tclient\t-\tanswers\t"))
        self.assertEqual(T.TokenFile(os.path.join(self.d, "home", "tokens.json")).who(token).scopes, {"companion", "answers"})
        self.assertEqual(self.run_cli("token", "answers", "pc", "off", "--config", self.cfg)[0], 0)
        with self.assertRaises(SystemExit):
            self.run_cli("token", "answers", "nobody", "on", "--config", self.cfg)
        self.assertNotIn(token, out)
        self.assertEqual(self.run_cli("token", "remove", "pc", "--config", self.cfg)[0], 0)
        with self.assertRaises(SystemExit):
            self.run_cli("token", "remove", "pc", "--config", self.cfg)

    def test_version_and_a_wrong_file(self):
        self.assertEqual(self.run_cli("version")[1].strip(), cli.__version__)
        with self.assertRaises(SystemExit) as e:
            self.run_cli("check", "--config", os.path.join(self.d, "none.toml"))
        self.assertIn("cannot read", str(e.exception.code))


if __name__ == "__main__":
    unittest.main()
