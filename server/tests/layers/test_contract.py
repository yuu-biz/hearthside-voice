"""The contract (contract/hearthside-api-v1.json) against the server (docs/testing.md): the paths this server serves are
the contract's (and the ones before it that the contract lists), what each takes is what the contract says, and the kinds of events the
device stream makes are written. The paths this repository does not serve yet are named in PENDING: a path that is left out of the
contract, or left out here without being named, fails. The clients are held to the same file by clients/desktop/test/contract.test.mjs.

Run: cd server && python -m unittest discover -s tests/layers -p 'test_contract.py'"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
CONTRACT = os.path.join(REPO, "contract", "hearthside-api-v1.json")
APP = os.path.join(REPO, "server", "hearthside")

# What the contract has and this repository does not serve yet: the conversation, the errands' own paths, the characters' and the voices'
# lists. They are written in the house's server until it is made the service of its own (0.5, C1); the through test and this one
# take them in then. A path of this list that is served here, or one that is left out of the contract, fails.
PENDING = set()  # every path of the contract is served here
SERVED_PREFIX = "/api/v1/"


def load():
    with open(CONTRACT, encoding="utf-8") as f:
        return json.load(f)


def served(app):
    """{(METHOD, path): APIRoute} of the paths of the API in an app."""
    out = {}
    for r in app.routes:
        if getattr(r, "methods", None) is None or not r.path.startswith(SERVED_PREFIX):
            continue
        for m in r.methods - {"HEAD"}:
            assert (m, r.path) not in out, f"{m} {r.path} is served twice"
            out[(m, r.path)] = r
    return out


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import fake_server
        cls.fake = fake_server.FakeHearthside(data=tempfile.mkdtemp(prefix="hearthside-contract-"))
        cls.addClassCleanup(cls.fake.stop)
        cls.addClassCleanup(__import__("shutil").rmtree, cls.fake.data, True)
        cls.c = load()
        cls.served = served(cls.fake.app)
        cls.new = {(x["method"], x["path"]): x for x in cls.c["routes"]}

    def old_of(self, x):
        return [(m.get("method", x["method"]), m["path"]) for m in x["legacy"]]

    def test_the_contract_is_well_formed(self):
        ids = [x["id"] for x in self.c["routes"]]
        self.assertEqual(len(ids), len(set(ids)), "an id is used twice")
        self.assertEqual(len(self.new), len(self.c["routes"]), "a method and path is written twice")
        for x in self.c["routes"]:
            with self.subTest(x["id"]):
                self.assertTrue(x["path"].startswith(self.c["base"] + "/"))
                self.assertTrue(x["purpose"] and x["scopes"] and x["area"], "a purpose, the scopes and an area are written for each")
                self.assertTrue({"json", "sse", "audio", "file"} & set(x["returns"]), "it returns json, sse, audio or a file")
                self.assertTrue(set(x["scopes"]) <= {"generate", "companion", "tasks"})
                self.assertIn(x.get("owner"), (None, "only", "part"))
                if "mark" in x:  # who else may: a token with that mark (answers: the owner's own PC app, T3)
                    self.assertEqual((x["mark"], x.get("owner")), ("answers", "only"))
                    self.assertIn(x["mark"] + ":", self.c["roles"]["mark"])
                if "sse" in x["returns"]:
                    self.assertIn(x["returns"]["sse"], self.c["streams"])
        old = [p for x in self.c["routes"] for p in self.old_of(x)]
        self.assertEqual(len(old), len(set(old)), "a path before A6 belongs to two jobs")
        self.assertFalse(set(old) & set(self.new))

    def test_the_paths_not_served_here_are_the_ones_named(self):
        ids = {x["id"] for x in self.c["routes"]}
        self.assertLessEqual(PENDING, ids, "PENDING names a path the contract does not have")
        here = {x["id"] for (m, p), x in self.new.items() if (m, p) in self.served}
        self.assertEqual(sorted(ids - here), sorted(PENDING), "a path of the contract is neither served here nor named in PENDING (or the reverse)")

    def test_what_is_served_is_the_contracts_and_nothing_more(self):
        want_old = {p for x in self.c["routes"] if x["id"] not in PENDING for p in self.old_of(x)}
        mine = {k for k in self.served if k in self.new or k in want_old}
        self.assertEqual(sorted(set(self.served) - mine), [], "served, not in the contract: write it there (or it is a second path of a job)")
        for x in self.c["routes"]:
            if x["id"] in PENDING:
                continue
            with self.subTest(x["id"]):
                self.assertIn((x["method"], x["path"]), self.served, "in the contract, not served")
                for old in self.old_of(x):
                    # the paths of the clients before are kept for the clients that used them here (legacy-client); the page's are the other server's
                    entry = next(m for m in x["legacy"] if (m.get("method", x["method"]), m["path"]) == old)
                    if "legacy-client" in entry.get("used_by", []) or "used_by" not in entry:
                        self.assertIn(old, self.served, "a path before, for a client that uses it, not served")

    def test_no_job_is_done_by_two_paths(self):
        by_fn = {}
        for (m, p), x in self.new.items():
            if (m, p) in self.served:
                by_fn.setdefault(self.served[(m, p)].endpoint, []).append(x["id"])
        self.assertEqual({k.__name__: v for k, v in by_fn.items() if len(v) > 1}, {})

    def test_what_a_path_takes_is_what_the_contract_says(self):
        spec = self.fake.app.openapi()
        for (m, p), x in self.new.items():
            if (m, p) not in self.served:
                continue
            op = spec["paths"][p][m.lower()]
            with self.subTest(x["id"]):
                params = {q["name"]: q for q in op.get("parameters", []) if q["in"] == "query"}
                self.assertEqual(sorted(params), sorted(x.get("query", {})), "query")
                for name, t in x.get("query", {}).items():
                    self.assertEqual(params[name]["required"], not t.endswith("?"), name)
                body = x.get("body")
                content = op.get("requestBody", {}).get("content", {})
                if body in ("audio", "file") or body is None:
                    self.assertEqual(content, {}, "this path takes no JSON")
                    continue
                schema = content["application/json"]["schema"]
                if "anyOf" in schema:  # a body that may be left out
                    schema = next(s for s in schema["anyOf"] if "$ref" in s)
                if "$ref" in schema:
                    schema = spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
                self.assertEqual(sorted(schema["properties"]), sorted(body), "body")
                for name, t in body.items():
                    self.assertEqual(name in schema.get("required", []), not t.endswith("?"), f"{name} is required or not")

    def test_the_device_stream_says_the_events_the_server_makes(self):
        """Each kind of event of the device stream is made by Desk.now() (one event for each of its keys), and the contract writes each."""
        with open(os.path.join(APP, "desk.py"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn('{"type": kind,', text)  # desk_events: one event for each key of Desk.now()
        self.fake.desk.gpu = {"busy": True, "message": "x"}  # `gpu` is told only while a call was turned down for the GPU
        self.addCleanup(setattr, self.fake.desk, "gpu", None)
        made = set(self.fake.desk.now())
        written = set(self.c["streams"]["device"]["events"])
        self.assertEqual(sorted(written - made), [], "written in the contract, not made")
        self.assertEqual(sorted(made - written), [], "made, not written in the contract")

    def test_each_kind_of_event_the_server_makes_is_written(self):
        """Every `"type": "..."` the server's code makes is a kind of event of the contract (a new one is written there first)."""
        import re
        files = [os.path.join(APP, f) for f in sorted(os.listdir(APP)) if f.endswith(".py")]
        files += [os.path.join(APP, "companion", f) for f in sorted(os.listdir(os.path.join(APP, "companion"))) if f.endswith(".py")]
        text = ""
        for f in files:
            with open(f, encoding="utf-8") as fh:
                text += fh.read()
        made = set(re.findall(r'"type": "([a-z_]+)"', text))
        written = {k for x in self.c["streams"].values() for k in x["events"]}
        inside = {"transcribe", "chunk", "cancel", "ready", "regions"}  # between the server and its workers, never to a client
        self.assertEqual(sorted(made - written - inside), [], "made, not written in the contract")


if __name__ == "__main__":
    unittest.main()
