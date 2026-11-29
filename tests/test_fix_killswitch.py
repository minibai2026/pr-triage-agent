"""Unit tests for the trivial-fix applier and the kill switch."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pr_triage.fix import apply_fixes, propose_fixes, revert_fixes  # noqa: E402
from pr_triage.killswitch import KillSwitch, KillSwitchEngaged  # noqa: E402


class TestFix(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / "a.py").write_text(
            "# teh comment   \n"
            "x = 1\n"
            'msg = "teh server is down"\n',
            encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_trailing_whitespace_and_comment_typo(self):
        fixes = propose_fixes(self.repo, {"a.py": [1]})
        rules = {f.rule for f in fixes}
        self.assertIn("F01", rules)  # trailing whitespace
        self.assertIn("F03", rules)  # "teh" in a comment
        self.assertTrue(all(f.after == f.after.rstrip() or f.rule == "F03"
                            for f in fixes))

    def test_typo_in_string_literal_is_never_fixed(self):
        fixes = propose_fixes(self.repo, {"a.py": [3]})
        self.assertEqual(fixes, [])

    def test_apply_and_revert(self):
        fixes = propose_fixes(self.repo, {"a.py": [1]})
        originals = apply_fixes(self.repo, fixes)
        text = (self.repo / "a.py").read_text(encoding="utf-8")
        self.assertIn("# the comment\n", text)
        revert_fixes(self.repo, originals)
        self.assertIn("# teh comment   \n",
                      (self.repo / "a.py").read_text(encoding="utf-8"))

    def test_missing_final_newline(self):
        (self.repo / "b.py").write_text("x = 1", encoding="utf-8")
        fixes = propose_fixes(self.repo, {"b.py": [1]})
        self.assertTrue(any(f.rule == "F02" for f in fixes))

    def test_f02_only_when_last_line_is_added(self):
        # Red-team 2026-11-29: F02 must not touch a line the PR did not
        # add. File whose last line lacks a newline but is NOT in the
        # PR's added lines: no F02.
        (self.repo / "c.py").write_text(
            "x = 1\n# mid comment", encoding="utf-8")
        fixes = propose_fixes(self.repo, {"c.py": [1]})
        self.assertFalse(any(f.rule == "F02" for f in fixes))
        # Same file, last line IS an added line: F02 applies.
        fixes = propose_fixes(self.repo, {"c.py": [2]})
        self.assertTrue(any(f.rule == "F02" for f in fixes))


class TestKillSwitch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        os.environ.pop("PR_TRIAGE_KILL", None)

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("PR_TRIAGE_KILL", None)

    def test_clear_by_default(self):
        ks = KillSwitch(repo_dir=self.repo)
        on, _ = ks.engaged()
        self.assertFalse(on)
        ks.check("test-step")  # must not raise

    def test_env_var_engages(self):
        os.environ["PR_TRIAGE_KILL"] = "1"
        ks = KillSwitch(repo_dir=self.repo)
        self.assertTrue(ks.engaged()[0])
        with self.assertRaises(KillSwitchEngaged):
            ks.check("test-step")

    def test_engage_and_clear(self):
        ks = KillSwitch(repo_dir=self.repo)
        path = ks.engage("test reason")
        self.assertTrue(path.exists())
        self.assertTrue(ks.engaged()[0])
        with self.assertRaises(KillSwitchEngaged):
            ks.check("test-step")
        ks.clear()
        self.assertFalse(ks.engaged()[0])


if __name__ == "__main__":
    unittest.main()
