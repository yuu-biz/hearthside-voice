"""Putting hearthside in and taking it out (scripts/install.sh, scripts/uninstall.sh; docs/install.md): into one folder of a made-up
home, from this checkout; the server it put there starts on 127.0.0.1 and answers; the default uninstall takes the program away and
leaves the house's data, the models and the settings, and says what is left; --purge-all takes nothing without the typed word.
It fetches the server's dependencies from the package index (a few MB): run with HEARTHSIDE_TEST_INSTALL=1 (CI does).

Run: cd server && HEARTHSIDE_TEST_INSTALL=1 python -m unittest discover -s tests/layers -p 'test_install.py'"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(os.environ.get("HEARTHSIDE_TEST_INSTALL") == "1", "fetches packages: HEARTHSIDE_TEST_INSTALL=1")
class Install(unittest.TestCase):
    def run_script(self, name, *args, stdin=""):
        env = {**os.environ, "HOME": self.home, "PYTHON": os.environ.get("PYTHON") or sys.executable}
        return subprocess.run([os.path.join(REPO, "scripts", name), *args], input=stdin, capture_output=True, text=True, env=env, timeout=600)

    def test_in_up_and_out(self):
        self.home = tempfile.mkdtemp(prefix="hearthside-home-")
        self.addCleanup(shutil.rmtree, self.home, True)
        prefix, config = os.path.join(self.home, ".local/share/hearthside"), os.path.join(self.home, ".config/hearthside")
        r = self.run_script("install.sh")
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        hs = os.path.join(prefix, "bin", "hearthside")
        self.assertIn("0.4", subprocess.run([hs, "version"], capture_output=True, text=True).stdout)
        self.assertTrue(os.path.isfile(os.path.join(config, "config.toml")))
        self.assertEqual(os.stat(prefix).st_mode & 0o077, 0)
        # the check AGENTS.md begins with: dummy parts, nothing of the settings or the data touched
        before = sorted(os.listdir(config))
        smoke = subprocess.run([os.path.join(prefix, "app/bin/python"), os.path.join(REPO, "scripts/smoke-test.py")], capture_output=True, text=True,
                               env={**os.environ, "HOME": self.home}, timeout=180)
        self.assertEqual(smoke.returncode, 0, smoke.stdout + smoke.stderr)
        self.assertEqual(sorted(os.listdir(config)), before)
        # the server it put there: the example's settings, a fake voice and fake ears, on 127.0.0.1 only
        cfg = os.path.join(config, "config.toml")
        port = free_port()
        with open(cfg, encoding="utf-8") as f:
            text = f.read()
        self.assertIn('listen = "127.0.0.1:8395"', text)
        with open(cfg, "w", encoding="utf-8") as f:
            f.write(text.replace("127.0.0.1:8395", f"127.0.0.1:{port}"))
        env = {**os.environ, "HOME": self.home}
        t = subprocess.run([hs, "token", "add", "pc"], capture_output=True, text=True, env=env)
        self.assertEqual(t.returncode, 0, t.stderr)
        server = subprocess.Popen([hs, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=env)
        self.addCleanup(lambda: (server.terminate(), server.wait(timeout=20)))
        health = None
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/v1/health", timeout=2) as h:
                    health = json.loads(h.read())
                break
            except OSError:
                time.sleep(0.2)
        self.assertIsNotNone(health, "the server it put there did not answer")
        self.assertTrue(health.get("version", "").startswith("0.4"))
        server.terminate()
        server.wait(timeout=20)
        # what the house keeps: something in the data, a model
        os.makedirs(os.path.join(prefix, "models", "haas"), exist_ok=True)
        with open(os.path.join(prefix, "models", "haas", "m.gguf"), "w") as f:
            f.write("model")
        with open(os.path.join(prefix, "models", "half.part"), "w") as f:
            f.write("cut")
        r = self.run_script("uninstall.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(prefix, "app")))
        self.assertFalse(os.path.exists(os.path.join(prefix, "bin")))
        self.assertFalse(os.path.exists(os.path.join(prefix, "models", "half.part")))
        self.assertTrue(os.path.isfile(os.path.join(prefix, "models", "haas", "m.gguf")))  # the models stay
        self.assertTrue(os.path.isfile(os.path.join(prefix, "tokens.json")))  # the house's data stays
        self.assertTrue(os.path.isfile(cfg))
        self.assertIn("残したもの", r.stdout)
        self.assertIn(prefix, r.stdout)
        # --purge-all without the word: nothing goes
        r = self.run_script("uninstall.sh", "--purge-all", stdin="y\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(os.path.isdir(prefix))
        r = self.run_script("uninstall.sh", "--purge-all", stdin="全部消す\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(prefix))
        self.assertFalse(os.path.exists(config))

    def test_the_ears_part_alone(self):
        self.home = tempfile.mkdtemp(prefix="hearthside-home-")
        self.addCleanup(shutil.rmtree, self.home, True)
        r = self.run_script("install.sh", "--part", "stt")
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        token = os.path.join(self.home, ".config/hearthside/part-stt.token")
        self.assertEqual(os.stat(token).st_mode & 0o777, 0o600)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".config/hearthside/config.toml")))  # the ears need no server's settings
        self.assertTrue(os.access(os.path.join(self.home, ".local/share/hearthside/bin/hearthside-part"), os.X_OK))


if __name__ == "__main__":
    unittest.main()
