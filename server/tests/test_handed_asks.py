"""What the one an errand was handed to asks back (T4, 2026-12-21), over real HTTP with real tokens (hearthside serve) and the
worker's own CLI (hearthside-errands): a handed errand asks; the owner's はい puts it back as handed, 中止 ends it, both marked
`back`; the watcher wakes the worker for it; the worker takes the answer (a new claim after はい) and passes it on; an old claim
is refused. An errand that asks while it is running goes back on the list after はい, as before.
T5 (light asks): `ask --kind light` (what can be undone) is said aloud with what it asks, and a spoken 「うん」 or 「やめとく」 right
after it answers it as the owner's はい／中止 would; a heavy one (the default) is answered on a page only, the voice is told so;
what is not a clear yes or no (a mishearing, a long 「違う、…」) answers nothing."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_serve as S  # noqa: E402
from hearthside import config_file as F, errands as R, testing, tokens as T  # noqa: E402
from hearthside.worker import cli  # noqa: E402


class HandedAsks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from hearthside import serve
        cls.d = tempfile.mkdtemp(prefix="hearthside-handed-")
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

    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = cli.main(list(argv))
        return rc, out.getvalue()

    def errand(self, text):
        e = self.server.companion.errands
        with e.lock:
            return e._add({"text": text, "heard": text, "context": "", "origin": {}})["id"]

    def ticket(self, out):
        return out.split("札: ")[1].split()[0]

    def owner_says(self, tid, yes):
        ask = next(t for t in S.call(self.url + "/api/v1/errands", "GET", self.t["owner"])[1]["errands"] if t["id"] == tid)["ask"]
        return S.call(self.url + f"/api/v1/errands/{tid}/answer", "POST", self.t["owner"], {"ask_id": ask["id"], "yes": yes})

    def state(self, tid):
        return next(t for t in self.server.companion.errands.list() if t["id"] == tid)

    def handed_and_asking(self, text):
        tid = self.errand(text)
        rc, out = self.run_cli("take", tid)
        ticket = self.ticket(out)
        self.assertEqual(self.run_cli("handed", ticket, "--summary", "ルナに渡したよ。")[0], 0)
        rc, out = self.run_cli("ask", ticket, "--what", "下書きのメールを送ってよいか（渡した先が聞いている）")
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.state(tid)["state"], self.state(tid)["ask"]["from"]), ("asking", "handed"))
        return tid, ticket

    def test_yes_goes_back_to_the_one_it_was_handed_to(self):
        tid, old = self.handed_and_asking("メールの下書きを作って送る")
        st, x = self.owner_says(tid, True)
        self.assertEqual((st, x["state"], x["back"], x["ask"]["answer"]), (200, "handed", True, "yes"))
        self.assertNotIn(tid, [n["id"] for n in self.server.companion.errands.news()])  # the ask was the news: nothing more is said
        written, back = cli.waiting()
        self.assertEqual([t["id"] for t in back], [tid])  # the watcher wakes the worker for it (watch.py: written + back)
        self.assertNotIn(tid, [t["id"] for t in written])
        rc, out = self.run_cli("list")
        self.assertIn("渡した件にオーナーの答え「はい」", out)
        self.assertEqual(self.run_cli("done", old, "--summary", "送った")[0], 3)  # the claim of before: take the answer first
        rc, out = self.run_cli("take", tid)
        self.assertEqual(rc, 0, out)
        self.assertIn("渡した件への「はい」を引き受けた", out)
        self.assertIn("「はい」を押した", out)
        new = self.ticket(out)
        self.assertNotEqual(new, old)
        self.assertFalse(self.state(tid).get("back"))
        self.assertEqual(cli.waiting()[1], [])
        self.assertEqual(self.run_cli("take", tid)[0], 3)  # taken once: another run does nothing
        rc, out = self.run_cli("done", new, "--summary", "下書きを送ったよ。")
        self.assertEqual((rc, self.state(tid)["state"]), (0, "done"), out)

    def test_no_ends_it_and_the_worker_is_told_to_stop_the_one_it_was_handed_to(self):
        tid, old = self.handed_and_asking("宿を予約する")
        st, x = self.owner_says(tid, False)
        self.assertEqual((st, x["state"], x["back"]), (200, "cancelled", True))
        self.assertEqual([t["id"] for t in cli.waiting()[1]], [tid])
        self.assertIn("「中止」", self.run_cli("list")[1])
        rc, out = self.run_cli("take", tid)
        self.assertEqual(rc, 0, out)
        self.assertIn("止めるよう伝える", out)
        self.assertNotIn("札: ", out)
        self.assertEqual((self.state(tid)["state"], self.state(tid).get("back")), ("cancelled", None))
        self.assertEqual(self.run_cli("done", old, "--summary", "x")[0], 3)

    def test_a_handed_errand_is_asked_only_by_its_claim(self):
        tid = self.errand("資料をまとめる")
        ticket = self.ticket(self.run_cli("take", tid)[1])
        self.run_cli("handed", ticket, "--summary", "渡したよ。")
        self.assertEqual(self.run_cli("ask", tid + ".nope", "--what", "送る")[0], 3)
        self.assertEqual(self.state(tid)["state"], "handed")

    def test_an_errand_asking_while_it_runs_goes_back_on_the_list_as_before(self):
        tid = self.errand("ファイルを消す")
        ticket = self.ticket(self.run_cli("take", tid)[1])
        self.run_cli("ask", ticket, "--what", "古いファイルを消す")
        st, x = self.owner_says(tid, True)
        self.assertEqual((st, x["state"], x.get("back")), (200, "written", None))
        written, back = cli.waiting()
        self.assertIn(tid, [t["id"] for t in written])
        self.assertEqual(back, [])
        rc, out = self.run_cli("take", tid)
        self.assertIn("引き受けた。札: ", out)
        self.assertIn("画面で「はい」を押した。許可は次の 1 文のことだけ（今は実行の手段がない", out)

    def asking_light(self, text, kind="light"):
        tid = self.errand(text)
        ticket = self.ticket(self.run_cli("take", tid)[1])
        rc, out = self.run_cli("ask", ticket, "--what", "下書きを 3 案まで作って、一覧に置く。", "--kind", kind)
        self.assertEqual(rc, 0, out)
        e = self.server.companion.errands
        news = next(n for n in e.news() if n["id"] == tid)
        line = R.news_line(news)
        e.told(tid, by="sora")  # said aloud: from now on a yes or no is to it
        return tid, line

    def test_a_light_ask_is_said_and_a_spoken_yes_answers_it(self):
        tid, line = self.asking_light("お知らせの文を考える")
        self.assertEqual(self.state(tid)["ask"]["kind"], "light")
        self.assertIn("「下書きを 3 案まで作って、一覧に置く」、進めていい？", line)
        self.assertNotIn("画面", line)
        e = self.server.companion.errands
        self.assertIsNone(e.reply("うーん、どうしようかな"))  # not a yes: nothing is decided
        self.assertEqual(self.state(tid)["state"], "asking")
        self.assertEqual(e.reply("うん"), R.VOICE_YES)
        t = self.state(tid)
        self.assertEqual((t["state"], t["ask"]["answer"], t["ask"]["by"]), ("written", "yes", "voice"))  # back on the list, for the worker
        self.assertIn(tid, [x["id"] for x in cli.waiting()[0]])
        self.assertIsNone(e.reply("うん"))  # answered: a yes now is to nothing
        out = self.run_cli("take", tid)[1]
        self.assertIn("引き受けた。札: ", out)
        self.assertIn("声で「はい」と答えた", out)  # the worker is told to go on, and with what alone
        self.assertIn("終わりまで進めてよい（送る・公開・消す・買う・設定の許可ではない）", out)
        self.assertNotIn("実行の手段がない", out)

    def test_a_spoken_no_ends_a_light_ask_and_a_long_no_is_no_answer(self):
        tid, _ = self.asking_light("案内の文をまとめる")
        e = self.server.companion.errands
        self.assertIsNone(e.reply("違う違う、それじゃなくて案内の地図のほうだよ"))  # the model goes on with what is meant
        self.assertEqual(self.state(tid)["state"], "asking")
        self.assertEqual(e.reply("やめとく"), R.VOICE_NO)
        self.assertEqual((self.state(tid)["state"], self.state(tid)["ask"]["answer"]), ("cancelled", "no"))

    def test_a_heavy_ask_is_for_the_page_only(self):
        tid, line = self.asking_light("メールを送る", kind="heavy")
        self.assertEqual(self.state(tid)["ask"]["kind"], "heavy")
        self.assertIn("画面で確かめてほしいことがあるんだ。「はい」か「中止」を押してね。", line)
        e = self.server.companion.errands
        self.assertEqual(e.reply("うん"), R.SCREEN_ONLY)
        self.assertEqual(e.reply("やめとく"), R.SCREEN_ONLY)
        self.assertEqual(self.state(tid)["state"], "asking")  # the voice decided nothing
        self.assertEqual(self.owner_says(tid, False)[1]["state"], "cancelled")

    def test_the_default_ask_is_heavy(self):
        tid = self.errand("古い写真を消す")
        ticket = self.ticket(self.run_cli("take", tid)[1])
        self.run_cli("ask", ticket, "--what", "古い写真を消す")
        self.assertEqual(self.state(tid)["ask"]["kind"], "heavy")


if __name__ == "__main__":
    unittest.main()
