"""The example worker (examples/worker/memo_worker.py, docs/worker.md; T4) against a real server (hearthside serve, real tokens):
from the errand written down to its result with a file, an errand that cannot be taken back asked first and finished after the
owner's はい, and a token that is not a worker's refused."""
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_serve as S  # noqa: E402
from hearthside import config_file as F, testing, tokens as T  # noqa: E402

EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "examples", "worker", "memo_worker.py")


def load():
    spec = importlib.util.spec_from_file_location("memo_worker", EXAMPLE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ExampleWorker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from hearthside import serve
        cls.d = tempfile.mkdtemp(prefix="hearthside-example-worker-")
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
        cls.t = {r: T.TokenFile(cfg.tokens).add(f"t-{r}", r) for r in T.ROLES}
        cls.server = serve.Server(cfg, logf=lambda m: None)
        cls.url, stop = S.on_http(cls.server.app)
        cls.addClassCleanup(stop)
        cls.w = load()

    def errand(self, text):
        e = self.server.companion.errands
        with e.lock:
            return e._add({"text": text, "heard": text, "context": "旅行の話", "origin": {}})["id"]

    def state(self, tid):
        return next(t for t in self.server.companion.errands.list() if t["id"] == tid)

    def run_once(self, token=None):
        said = []
        return self.w.run_once(self.url, token or self.t["worker"], log=said.append), said

    def test_from_written_down_to_the_result_with_a_file(self):
        tid = self.errand("京都の宿を調べてメモにして")
        n, said = self.run_once()
        x = self.state(tid)
        self.assertEqual((x["state"], x["summary"], [f["name"] for f in x["files"]]), ("done", "メモにまとめて、アクティビティに置いたよ。", ["memo.md"]))
        st, body = S.call(self.url + "/api/v1/" + x["files"][0]["url"], "GET", self.t["client"])
        self.assertEqual(st, 200)
        self.assertIn("# 京都の宿を調べてメモにして", body)
        self.assertIn("旅行の話", body)
        self.assertEqual(self.run_once()[0], 0)  # nothing waits any more

    def test_what_cannot_be_taken_back_is_asked_first_and_finished_after_the_yes(self):
        tid = self.errand("下書きのメールを送って")
        self.run_once()
        x = self.state(tid)
        self.assertEqual(x["state"], "asking")
        self.assertIn("下書きのメールを送って", x["ask"]["text"])
        self.assertEqual(self.run_once()[0], 0)  # asking: nothing to do until the owner answers
        st, _ = S.call(self.url + f"/api/v1/errands/{tid}/answer", "POST", self.t["owner"], {"ask_id": x["ask"]["id"], "yes": True})
        self.assertEqual(st, 200)
        self.run_once()
        x = self.state(tid)
        self.assertEqual(x["state"], "done")
        self.assertIn("実行はしていない", x["summary"])

    def test_a_token_that_is_not_a_workers_is_refused(self):
        tid = self.errand("メモして")
        self.addCleanup(self.server.companion.errands.remove, tid)
        with self.assertRaises(self.w.Refused) as e:
            self.run_once(self.t["client"])
        self.assertEqual(e.exception.status, 403)


if __name__ == "__main__":
    unittest.main()
