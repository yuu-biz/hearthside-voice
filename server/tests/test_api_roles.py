"""Who may call the conversation's own paths (hearthside.api): by the scopes of the contract and the owner's
screen, on the fake server's clients (fake_house.Auth). Over real HTTP, fake parts only.

Run: cd server && ../.venv/bin/python -m unittest tests.test_api_roles -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "layers"))
import test_contract as K  # noqa: E402

# who is who (fake_house.Auth): the PC app, a page with a token, the owner's screen, who carries errands out
SCOPES = {"good": {"companion"}, "good-page": {"generate"}, "good-owner": {"generate", "companion", "tasks"}, "good-worker": {"tasks"},
          "good-answers": {"companion", "answers"}}


class Roles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import fake_server
        cls.fake = fake_server.FakeHearthside(data=tempfile.mkdtemp(prefix="hearthside-roles-"))
        cls.addClassCleanup(cls.fake.stop)
        cls.addClassCleanup(shutil.rmtree, cls.fake.data, True)
        cls.contract = K.load()

    def ask(self, method, path, token, body=None, read=False):
        req = urllib.request.Request(self.fake.url + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + token, **({"Content-Type": "application/json"} if body is not None else {})})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                x = r.read()
                return (r.status, json.loads(x)) if read else r.status
        except urllib.error.HTTPError as e:
            with e:
                return (e.code, json.loads(e.read() or b"null")) if read else e.code

    def test_a_client_without_the_scope_is_refused_and_one_with_it_gets_past_the_door(self):
        """Every path of the contract that only some scopes may call: refused (403) for each client without one of them. The paths
        that read only are also asked by a client with the scope (anything but 401/403: what it says then is the path's business)."""
        for x in self.contract["routes"]:
            path = x["path"].replace("{tid}", "nope").replace("{name}", "nope.wav").replace("{kid}", "nope")
            for token, scopes in SCOPES.items():
                if scopes & set(x["scopes"]):
                    continue
                with self.subTest(x["id"], token=token):
                    self.assertEqual(self.ask(x["method"], path, token, {} if x["method"] != "GET" else None), 403)
            if x["method"] == "GET" and "sse" not in x["returns"]:
                token = next(t for t, s in SCOPES.items() if s & set(x["scopes"]))
                with self.subTest(x["id"], token=token, allowed=True):
                    self.assertNotIn(self.ask("GET", path, token), (401, 403))

    def test_the_owners_screen_only(self):
        e = self.fake.comp.errands._add({"text": "片付ける", "heard": "片付けて"})
        path = f"/api/v1/errands/{e['id']}"
        self.assertEqual(self.ask("POST", path + "/answer", "good-worker", {"ask_id": "x", "yes": True}), 403)
        self.assertEqual(self.ask("DELETE", path, "good-worker"), 403)
        self.assertEqual(self.ask("POST", "/api/v1/conversation/start", "good-page", {"wait_for_gpu": True}), 403)  # the owner's turn for the GPU
        self.assertEqual(self.ask("DELETE", path, "good-owner"), 200)
        self.assertEqual(self.ask("DELETE", path, "good-owner"), 404)

    def asking(self, text="メールを送る"):
        e = self.fake.comp.errands
        t = e._add({"text": text, "heard": text})
        claim = e.update(t["id"], "running", None, None, "w")["claim"]
        return e.update(t["id"], "asking", None, None, "w", claim=claim, ask=text + "（送る）")

    def test_a_token_with_the_mark_answers_from_its_own_screen_and_one_without_it_does_not(self):
        """T3: the owner's PC app, its token marked answers, says はい／中止 as the owner's page does; the PC app of anyone else
        (the same scope, no mark) and who carries errands out are refused. Only the ask that was seen (an old ask_id: 409)."""
        t = self.asking()
        path = f"/api/v1/errands/{t['id']}/answer"
        for token in ("good", "good-private", "good-worker", "good-page"):
            with self.subTest(token=token):
                self.assertEqual(self.ask("POST", path, token, {"ask_id": t["ask"]["id"], "yes": True}), 403)
        self.assertEqual(self.ask("POST", path, "good-answers", {"ask_id": "old", "yes": True}), 409)
        st, x = self.ask("POST", path, "good-answers", {"ask_id": t["ask"]["id"], "yes": True}, read=True)
        self.assertEqual((st, x["state"]), (200, "written"))  # back on the list, for the worker to go on with the yes
        self.assertEqual((x["ask"]["answer"], x["ask"]["by"]), ("yes", "pc-mine"))
        self.assertEqual(self.ask("POST", path, "good-answers", {"ask_id": t["ask"]["id"], "yes": False}), 409)  # answered already
        t = self.asking("予約する")
        st, x = self.ask("POST", f"/api/v1/errands/{t['id']}/answer", "good-answers", {"ask_id": t["ask"]["id"], "yes": False}, read=True)
        self.assertEqual((st, x["state"], x["ask"]["answer"]), (200, "cancelled", "no"))
        t = self.asking("消す")
        st, x = self.ask("POST", f"/api/v1/errands/{t['id']}/answer", "good-owner", {"ask_id": t["ask"]["id"], "yes": True}, read=True)
        self.assertEqual((st, x["state"]), (200, "written"))  # the owner's screen as before

    def test_the_device_says_whether_this_client_may_answer(self):
        for token, may in (("good", False), ("good-private", False), ("good-answers", True), ("good-owner", True)):
            with self.subTest(token=token):
                st, x = self.ask("GET", "/api/v1/device", token, read=True)
                self.assertEqual((st, x["answers"]), (200, may))

    def test_a_token_that_is_nobody_is_refused(self):
        self.assertEqual(self.ask("GET", "/api/v1/conversation", "bad"), 401)
        self.assertEqual(self.ask("GET", "/api/v1/errands", "bad"), 401)


if __name__ == "__main__":
    unittest.main()
