"""The Docker sets (docker/compose.yaml, docker/Dockerfile; docs/docker.md). Always: every port is published on 127.0.0.1 only,
every image is pinned (no latest), the models are mounted read-only where they are only read, no secret is in the files, the
image runs as no root. With HEARTHSIDE_TEST_DOCKER=1 (CI): the trial set (fake) is built and started, and over its port on
127.0.0.1 a client is woken and answered by the fake head, and `down` leaves the volumes.

Run: cd server && HEARTHSIDE_TEST_DOCKER=1 python -m unittest discover -s tests/layers -p 'test_docker.py'   (needs docker)"""
import json
import os
import re
import shutil
import subprocess
import time
import unittest
import urllib.request

import yaml

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
COMPOSE = os.path.join(REPO, "docker", "compose.yaml")


def services():
    with open(COMPOSE, encoding="utf-8") as f:
        return yaml.safe_load(f)["services"]


class Files(unittest.TestCase):
    def test_every_port_is_on_127_0_0_1_only(self):
        for name, s in services().items():
            for p in s.get("ports", []):
                with self.subTest(name, port=p):
                    self.assertTrue(str(p).startswith("127.0.0.1:"), "published beyond this machine")
            self.assertNotEqual(s.get("network_mode"), "host", name)

    def test_images_are_pinned_and_models_are_read_only_where_read(self):
        for name, s in services().items():
            with self.subTest(name):
                image = s.get("image", "")
                self.assertTrue(image, "no image")
                self.assertNotRegex(image, r":latest$|^[^:]+$", "not pinned")
                for v in s.get("volumes", []):
                    if str(v).startswith("models:") and name != "models":  # only the fetcher writes the models
                        self.assertTrue(str(v).endswith(":ro"), v)
                    if "/config" in str(v):
                        self.assertTrue(str(v).endswith(":ro"), v)

    def test_the_image_runs_as_no_root_and_holds_no_secret(self):
        with open(os.path.join(REPO, "docker", "Dockerfile"), encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(text, r"(?m)^USER hearthside$")
        self.assertRegex(text, r"(?m)^FROM python:3\.14-slim$")
        with open(os.path.join(REPO, ".dockerignore"), encoding="utf-8") as f:
            ignored = f.read().split()
        for x in (".git", ".venv", "*.token", "*.env"):
            self.assertIn(x, ignored)
        for name in ("compose.yaml", "fake.toml", "server.example.toml", "Dockerfile"):
            with open(os.path.join(REPO, "docker", name), encoding="utf-8") as f:
                self.assertNotRegex(f.read(), r"(?i)bearer\s+[\w-]{16,}|token\s*=\s*\"[\w-]{16,}", name)


@unittest.skipUnless(os.environ.get("HEARTHSIDE_TEST_DOCKER") == "1" and shutil.which("docker"), "builds an image: HEARTHSIDE_TEST_DOCKER=1")
class Trial(unittest.TestCase):
    def compose(self, *args, check=True, input=None):
        env = {**os.environ, "HEARTHSIDE_PORT": str(self.port), "COMPOSE_PROJECT_NAME": "hearthside-test"}
        r = subprocess.run(["docker", "compose", "-f", COMPOSE, "--profile", "fake", *args], capture_output=True, text=True, env=env, timeout=900, input=input)
        if check:
            self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        return r

    def call(self, path, body=None, token=None, raw=False):
        h = {"Authorization": "Bearer " + token} if token else {}
        if body is not None:
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=None if body is None else json.dumps(body).encode(),
                                     method="GET" if body is None else "POST", headers=h)
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode()
            return text if raw else json.loads(text)

    def test_the_trial_set_starts_and_answers(self):
        self.port = 18395
        self.compose("build")
        self.addCleanup(lambda: self.compose("down", "--volumes", check=False))
        self.compose("up", "-d")
        for _ in range(120):
            try:
                health = self.call("/api/v1/health")
                break
            except OSError:
                time.sleep(0.5)
        else:
            self.fail("the trial set did not answer: " + self.compose("logs", check=False).stdout[-3000:])
        self.assertTrue(health["version"].startswith("0.4"))
        r = self.compose("exec", "-T", "fake", "hearthside", "token", "add", "pc", "--config", "/opt/hearthside/fake.toml")
        token = r.stdout.strip().splitlines()[-1]
        self.assertEqual(self.call("/api/v1/device", token=token)["name"], "ルナ")
        self.call("/api/v1/device/summon", {}, token)
        for _ in range(120):
            if self.call("/api/v1/device", token=token).get("state") == "ready":
                break
            time.sleep(0.5)
        events = [json.loads(line[5:]) for line in self.call("/api/v1/conversation/chat", {"text": "こんにちは"}, token, raw=True).splitlines() if line.startswith("data:")]
        said = "".join(e["text"] for e in events if e.get("type") == "sentence")
        self.assertIn("お試しの返事", said)
        self.assertIn("done", [e.get("type") for e in events])
        # down: the containers and the network go, the house's volume stays
        self.compose("down")
        vols = subprocess.run(["docker", "volume", "ls", "--format", "{{.Name}}"], capture_output=True, text=True).stdout.split()
        self.assertIn("hearthside-test_fake-home", vols)
        self.assertTrue(all(re.match(r"127\.0\.0\.1:", p) for s in services().values() for p in s.get("ports", [])))


if __name__ == "__main__":
    unittest.main()
