"""Unit tests for the diff parser."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pr_triage.diffparse import diff_stats, parse_diff  # noqa: E402

SIMPLE = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,3 +1,4 @@
 line1
-old
+new
 line3
+added
"""


class TestParseDiff(unittest.TestCase):
    def test_one_file(self):
        files = parse_diff(SIMPLE)
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].path, "a.py")
        self.assertEqual(len(files[0].added_lines), 2)
        self.assertEqual(len(files[0].removed_lines), 1)

    def test_line_numbers(self):
        files = parse_diff(SIMPLE)
        added = files[0].added_lines
        self.assertEqual(added[0].new_no, 2)
        self.assertEqual(added[0].text, "new")
        self.assertEqual(added[1].new_no, 4)

    def test_new_file(self):
        files = parse_diff(
            "diff --git a/n.py b/n.py\nnew file mode 100644\n"
            "--- /dev/null\n+++ b/n.py\n@@ -0,0 +1,1 @@\n+x = 1\n")
        self.assertTrue(files[0].is_new)
        self.assertEqual(files[0].added_lines[0].text, "x = 1")

    def test_binary(self):
        files = parse_diff(
            "diff --git a/l.png b/l.png\n"
            "Binary files a/l.png and b/l.png differ\n")
        self.assertTrue(files[0].is_binary)

    def test_stats(self):
        files = parse_diff(SIMPLE)
        self.assertEqual(diff_stats(files),
                         {"files": 1, "added": 2, "removed": 1,
                          "total": 3, "binary_files": 0})

    def test_empty_diff(self):
        self.assertEqual(parse_diff(""), [])
        self.assertEqual(parse_diff("not a diff at all"), [])


if __name__ == "__main__":
    unittest.main()
