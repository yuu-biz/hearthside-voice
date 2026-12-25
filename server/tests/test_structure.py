"""The companion's files stay small enough to read whole (the host's own test said it first: 600 lines a file)."""
import glob
import os
import unittest

PKG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hearthside")


class Structure(unittest.TestCase):
    def test_each_companion_file_is_at_most_600_lines(self):
        files = sorted(glob.glob(os.path.join(PKG, "companion", "*.py"))) + [
            os.path.join(PKG, f) for f in ("errand_rules.py", "errand_taken.py", "errands.py", "errand_files.py", "companion_ports.py")]
        for path in files:
            with open(path, encoding="utf-8") as f:
                lines = sum(1 for _ in f)
            with self.subTest(file=os.path.basename(path)):
                self.assertLessEqual(lines, 600, f"{path} has {lines} lines (> 600)")


if __name__ == "__main__":
    unittest.main()
