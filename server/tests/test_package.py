"""The package a house installs from a tag (pyproject.toml): every module and file of server/hearthside/ goes in, with the
contract and the scripts of the conversation's measure; the commands it installs are there."""
import fnmatch
import importlib
import os
import sys
import tomllib
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.dirname(HERE))
import hearthside  # noqa: E402

with open(os.path.join(REPO, "pyproject.toml"), "rb") as f:
    PROJECT = tomllib.load(f)
TOOL = PROJECT["tool"]["setuptools"]


class Package(unittest.TestCase):
    def test_every_folder_of_modules_is_a_package_of_it(self):
        top = os.path.join(REPO, "server", "hearthside")
        found = set()
        for d, dirs, files in os.walk(top):
            dirs[:] = [x for x in dirs if x != "__pycache__"]
            if any(f.endswith(".py") for f in files):
                rel = os.path.relpath(d, top)
                found.add("hearthside" if rel == "." else "hearthside." + rel.replace(os.sep, "."))
        self.assertEqual(found, set(TOOL["packages"]) - {"hearthside.contract", "hearthside.eval_scripts"})

    def test_every_other_file_goes_in_too(self):
        dirs = {"hearthside": os.path.join(REPO, "server", "hearthside"), **{k: os.path.join(REPO, v) for k, v in TOOL["package-dir"].items() if k}}
        for pkg in TOOL["packages"]:
            d = dirs.get(pkg) or os.path.join(dirs["hearthside"], *pkg.split(".")[1:])
            pats = PROJECT["tool"]["setuptools"]["package-data"].get(pkg, [])
            for f in os.listdir(d):
                if os.path.isfile(os.path.join(d, f)) and not f.endswith(".py") and f != "README.md":
                    with self.subTest(file=f"{pkg}/{f}"):
                        self.assertTrue(any(fnmatch.fnmatch(f, p) for p in pats), "not in package-data")

    def test_the_contract_and_the_scripts_are_mapped_where_they_are(self):
        self.assertTrue(os.path.isfile(os.path.join(REPO, TOOL["package-dir"]["hearthside.contract"], "hearthside-api-v1.json")))
        for f in ("tune.yaml", "holdout.yaml", "long.json"):
            self.assertTrue(os.path.isfile(os.path.join(REPO, TOOL["package-dir"]["hearthside.eval_scripts"], f)), f)
        # read from a checkout as from the package: the same folders
        for name in ("contract", "eval_scripts"):
            self.assertEqual(os.path.realpath(hearthside.data_dir(name)), os.path.realpath(os.path.join(REPO, TOOL["package-dir"]["hearthside." + name])))
        self.assertTrue(os.path.isfile(hearthside.CONTRACT))

    def test_the_readmes_say_this_version(self):
        import re
        for name, rx in (("README.md", r"(?m)^- バージョン: ([0-9.]+) \("), ("README.en.md", r"(?m)^- Version: ([0-9.]+) ")):
            with self.subTest(name):
                with open(os.path.join(REPO, name), encoding="utf-8") as f:
                    text = f.read()
                self.assertEqual(re.search(rx, text).group(1), hearthside.__version__)
        # the tag to install from: the last version that went public (it has its release notes), not one that is only here yet
        number = lambda v: tuple(map(int, v.split(".")))  # noqa: E731
        public = max((f[:-3] for f in os.listdir(os.path.join(REPO, "docs", "release-notes")) if re.fullmatch(r"\d+\.\d+\.\d+\.md", f)), key=number)
        with open(os.path.join(REPO, "README.md"), encoding="utf-8") as f:
            self.assertEqual(re.findall(r"@v([0-9.]+)\"", f.read()), [public])
        self.assertLessEqual(number(public), number(hearthside.__version__))

    def test_the_commands_and_the_version(self):
        for name, target in PROJECT["project"]["scripts"].items():
            mod, fn = target.split(":")
            with self.subTest(command=name):
                self.assertTrue(callable(getattr(importlib.import_module(mod), fn)))
        self.assertRegex(hearthside.__version__, r"^\d+\.\d+\.\d+((a|b|rc)\d+)?$")  # PEP 440, as the tag v<x.y.z>[-rc.<n>] says it


if __name__ == "__main__":
    unittest.main()
