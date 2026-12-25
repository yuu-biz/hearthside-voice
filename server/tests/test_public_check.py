"""scripts/public-check.sh: the check finds what it is made to find, in a small git tree of its own with the
script copied into it (so what it finds is never this repository's). A house runs its own layer of words on a checkout with
PUBLIC_CHECK_EXTRA_FILE. The words the shapes look for are put together here, so that this file is not one of them."""
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SCRIPT = os.path.join(REPO, "scripts", "public-check.sh")
SRV, TAILNET, SERVICE = "/" + "srv/ai/data", "tail" + "1234.ts" + ".net", "por" + "tal"


class Shapes(unittest.TestCase):
    """The script copied into a small git tree, with no list to read: every file git knows of is looked at."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="public-check-")
        self.addCleanup(shutil.rmtree, self.d, True)
        os.makedirs(os.path.join(self.d, "scripts"))
        shutil.copy(SCRIPT, os.path.join(self.d, "scripts", "public-check.sh"))
        subprocess.run(["git", "init", "-q"], cwd=self.d, check=True)
        self.n = 0

    def put(self, text):
        self.n += 1
        name = f"f{self.n}.txt"
        with open(os.path.join(self.d, name), "w", encoding="utf-8") as f:
            f.write(text + "\n")
        return name

    def check(self, *args, extra=None):
        env = {"PUBLIC_CHECK_EXTRA_FILE": extra} if extra else {"PUBLIC_CHECK_EXTRA_FILE": os.devnull}
        return subprocess.run(["bash", os.path.join(self.d, "scripts", "public-check.sh"), *args], cwd=self.d, capture_output=True, text=True,
                              env={**os.environ, **env})

    def test_a_clean_tree_passes(self):
        self.put("Server answers on port 8190. See https://example.com and https://u:p@a.example.net/x. contact: a@example.com")
        self.assertEqual(self.check().returncode, 0)

    def test_shapes_are_found_and_the_line_is_named(self):
        for text, rule in [("cd " + SRV, "path:srv-ai"), ("/" + "home/someone/x", "path:home-folder"), ("see host." + TAILNET, "net:tailnet-name"),
                           ("mail me: someone" + "@" + "corp.example.org.jp", "secret:email"), ("token ghp_" + "a" * 36, "secret:github-token")]:
            with self.subTest(rule):
                name = self.put(text)
                r = self.check("-v")
                self.assertEqual(r.returncode, 1, (rule, r.stdout))
                self.assertIn(f"{name}:1: {rule}", r.stdout)
                os.remove(os.path.join(self.d, name))

    def test_the_user_of_a_url_is_not_an_email_but_is_still_looked_at(self):
        extra = os.path.join(self.d, "words.patterns")
        with open(extra, "w", encoding="utf-8") as f:
            f.write("\\bsomeone\\b\n")
        name = self.put("git clone ssh://someone@example.org/x")
        r = self.check(extra=extra)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(f"{name}:1: private:1", r.stdout)
        self.assertNotIn("secret:email", r.stdout)

    def test_a_file_the_rules_cannot_read_is_a_finding(self):
        for name, raw, rule in [("a.wav", b"RIFF\0\0\0\0WAVE", "file:media"), ("b.txt", "てすと".encode("shift_jis"), "file:not-text"),
                                ("c.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "file:media"), ("m.gguf", b"GGUF", "file:media")]:
            with self.subTest(name):
                with open(os.path.join(self.d, name), "wb") as f:
                    f.write(raw)
                r = self.check()
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn(f"{name}:0: {rule}", r.stdout)
                os.remove(os.path.join(self.d, name))

    def test_what_looks_like_a_secret_is_found(self):
        made = "Ab3" + "x9Q" + "Lm7" + "Zr2" + "Kp5" + "Wd8" + "Tn4" + "Hy6" + "Vc1" + "Ge0" + "Ju"  # upper, lower and digits by chance
        for text, rule in [("token = " + made, "secret:random-token"), ("Authorization: Bearer " + "abc123DEF456ghi789JKL012mno", "secret:bearer"),
                           ("key AKIA" + "ABCDEFGHIJKLMNOP", "secret:aws-key"), ("C:\\" + "Users\\someone\\Desktop", "path:windows-user")]:
            with self.subTest(rule):
                name = self.put(text)
                r = self.check()
                self.assertEqual(r.returncode, 1, (rule, r.stdout))
                self.assertIn(f"{name}:1: {rule}", r.stdout)
                self.assertNotIn(made, r.stdout)  # never the secret itself (without -v)
                os.remove(os.path.join(self.d, name))
        for fine in ("sha256 = " + "a1" * 32, "models--Aratako--Irodori-TTS-v5-Small", "a mark: " + made + "  // public-check: not-secret",
                     "C:\\Users\\x\\a.png", "C:\\Users\\Public\\Documents", "Bearer " + "t" * 30):
            with self.subTest(fine):
                name = self.put(fine)
                r = self.check()
                self.assertEqual(r.returncode, 0, (fine, r.stdout))
                os.remove(os.path.join(self.d, name))

    def test_the_history_is_looked_at_when_asked(self):
        def git(*a, **env):
            subprocess.run(["git", *a], cwd=self.d, check=True, capture_output=True,
                           env={**os.environ, "GIT_AUTHOR_NAME": "A", "GIT_AUTHOR_EMAIL": "a@example.com", "GIT_COMMITTER_NAME": "A",
                                "GIT_COMMITTER_EMAIL": "a@example.com", **env})
        name = self.put("cd " + SRV)
        git("add", "-A")
        git("commit", "-q", "-m", "first")
        os.remove(os.path.join(self.d, name))
        git("add", "-A")
        git("commit", "-q", "-m", "the host was " + TAILNET)
        git("commit", "-q", "--allow-empty", "-m", "by someone", GIT_AUTHOR_EMAIL="someone" + "@" + "corp.example.org.jp")
        self.assertEqual(self.check().returncode, 0)  # the tree is clean now
        r = self.check("--history")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertRegex(r.stdout, r"history:[0-9a-f]{10}:" + name + r":1: path:srv-ai")  # a file a commit held, gone from the tree
        self.assertRegex(r.stdout, r"history:[0-9a-f]{10}:message:1: net:tailnet-name")
        self.assertRegex(r.stdout, r"history:[0-9a-f]{10}:author:1: secret:email")
        self.assertIn("of 3 commits", r.stdout)

    def test_the_name_of_a_file_is_looked_at(self):
        extra = os.path.join(self.d, "words.patterns")
        with open(extra, "w", encoding="utf-8") as f:
            f.write("secretword\n")
        os.makedirs(os.path.join(self.d, "secretword"))
        with open(os.path.join(self.d, "secretword", "a.md"), "w", encoding="utf-8") as f:
            f.write("nothing here\n")
        r = self.check(extra=extra)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("secretword/a.md:0: private:1 (private layer)", r.stdout)

    def test_the_two_kept_words_are_let_through_and_others_are_not(self):
        self.put('{"code": "' + SERVICE + '_busy", "line": "' + SERVICE + '=x"}')
        self.assertEqual(self.check().returncode, 0)
        self.put("the " + SERVICE + " restarted")
        self.assertEqual(self.check().returncode, 1)

    def test_what_a_public_reader_cannot_open_is_found(self):
        os.makedirs(os.path.join(self.d, "docs"))
        for name, text in (("docs/plan.md", "work of item" + " 123\n"), ("docs/a.md", "[b](b.md) [web](https://example.com/x.md)\n"), ("docs/b.md", "fine\n"),
                           (".gitattributes", "/docs/plan.md export-ignore\n/.gitattributes export-ignore\n")):
            with open(os.path.join(self.d, name), "w", encoding="utf-8") as f:
                f.write(text)
        self.assertEqual(self.check().returncode, 0, self.check().stdout)  # what stays in the house may say so
        for text, rule in [("see docs/plan" + ".md", "doc:not-exported"), ("as in grand" + "-design 3", "doc:private-repository"), ("(item" + " 123)", "doc:private-repository"),
                           ("[gone](docs/gone.md)", "doc:missing-link")]:
            with self.subTest(rule):
                with open(os.path.join(self.d, "c.md"), "w", encoding="utf-8") as f:
                    f.write(text + "\n")
                r = self.check()
                self.assertEqual(r.returncode, 1, (rule, r.stdout))
                self.assertIn(f"c.md:1: {rule}", r.stdout)

    def test_the_private_layer_names_the_line_not_the_word(self):
        extra = os.path.join(self.d, "words.patterns")
        with open(extra, "w", encoding="utf-8") as f:
            f.write("# comment\nsecretword\\d+\n")
        name = self.put("a secretword42 here")
        r = self.check("-v", extra=extra)
        self.assertEqual(r.returncode, 1)
        self.assertIn(f"{name}:1: private:2", r.stdout)
        self.assertNotIn("secretword", r.stdout)


class PublicBranch(unittest.TestCase):
    """scripts/public-branch.sh (O6): the tree of a version as one commit on a branch of this repository, made only when the check
    finds nothing in it; what the old history holds does not come with it; nothing is pushed."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="public-branch-")
        self.addCleanup(shutil.rmtree, self.d, True)
        os.makedirs(os.path.join(self.d, "scripts"))
        os.makedirs(os.path.join(self.d, "server", "hearthside"))
        for name in ("public-check.sh", "public-branch.sh"):
            shutil.copy(os.path.join(REPO, "scripts", name), os.path.join(self.d, "scripts", name))
        with open(os.path.join(self.d, "server", "hearthside", "__init__.py"), "w") as f:
            f.write('__version__ = "9.9.9"\n')
        self.git("init", "-q", "-b", "main")

    def git(self, *a):
        env = {**os.environ, "GIT_AUTHOR_NAME": "Someone", "GIT_AUTHOR_EMAIL": "someone" + "@" + "corp.example.org.jp",
               "GIT_COMMITTER_NAME": "Someone", "GIT_COMMITTER_EMAIL": "someone" + "@" + "corp.example.org.jp"}
        return subprocess.run(["git", *a], cwd=self.d, check=True, capture_output=True, text=True, env=env).stdout

    def make(self, *args):
        return subprocess.run(["bash", os.path.join(self.d, "scripts", "public-branch.sh"), "--ref", "main", *args], cwd=self.d,
                              capture_output=True, text=True, env={**os.environ, "PUBLIC_CHECK_EXTRA_FILE": os.devnull})

    def test_one_commit_without_the_old_history(self):
        with open(os.path.join(self.d, "old.txt"), "w") as f:
            f.write("cd " + SRV + "\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "first, on " + TAILNET)
        os.remove(os.path.join(self.d, "old.txt"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "second")
        r = self.make()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("rev-list", "--count", "public/9.9.9").strip(), "1")
        self.assertEqual(self.git("log", "-1", "--format=%an <%ae> %s", "public/9.9.9").strip(), "hearthside <hearthside@example.com> hearthside 9.9.9")
        self.assertNotIn("old.txt", self.git("ls-tree", "-r", "--name-only", "public/9.9.9"))
        self.assertEqual(self.git("remote").strip(), "")  # nowhere to push to, and nothing was
        self.assertNotEqual(self.make().returncode, 0)  # the branch is there already

    def test_what_is_marked_export_ignore_stays_behind(self):
        for name, text in (("plan.md", "the house's plan\n"), (".gitattributes", "/plan.md export-ignore\n/.gitattributes export-ignore\n")):
            with open(os.path.join(self.d, name), "w") as f:
                f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        r = self.make()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.git("ls-tree", "-r", "--name-only", "public/9.9.9").split(), ["scripts/public-branch.sh", "scripts/public-check.sh", "server/hearthside/__init__.py"])

    def test_nothing_is_made_when_the_tree_has_a_finding(self):
        with open(os.path.join(self.d, "a.txt"), "w") as f:
            f.write("host." + TAILNET + "\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        r = self.make("--branch", "pub")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("pub", self.git("branch", "--list", "pub"))


if __name__ == "__main__":
    unittest.main()
