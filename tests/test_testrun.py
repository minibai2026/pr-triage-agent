"""Unit tests for the bounded test runner.

Covers the red-team 2026-11-29 fixes: `test/` vs `tests/` detection,
output_tail in the trace dict (redacted), and the fixed PATH.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pr_triage.testrun import (  # noqa: E402
    TestResult,
    detect_command,
    run_tests,
)

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_REPO = ROOT / "demo" / "fixtures" / "sample-repo"


class TestDetectCommand(unittest.TestCase):
    def test_tests_dir(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "tests").mkdir()
            self.assertEqual(
                detect_command(d),
                "python3 -m unittest discover -s tests -v")

    def test_test_dir_only(self):
        # Red-team 2026-11-29: a repo with test/ (no tests/) used to get
        # `-s tests`, which does not exist there.
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "test").mkdir()
            self.assertEqual(
                detect_command(d),
                "python3 -m unittest discover -s test -v")

    def test_no_test_dir(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(detect_command(d))


class TestResultToDict(unittest.TestCase):
    def test_output_tail_redacted(self):
        r = TestResult(command="cmd", ran=True, passed=False,
                       returncode=1, summary="FAILED",
                       output_tail='password="S3cret-Pass-9876"\n'
                                   'some failure line')
        d = r.to_dict()
        self.assertIn("output_tail", d)
        self.assertNotIn("S3cret-Pass-9876", d["output_tail"])
        self.assertIn("some failure line", d["output_tail"])


class TestFixedPath(unittest.TestCase):
    def test_runs_with_hostile_path(self):
        # Red-team 2026-11-29: the runner must not inherit the
        # operator's PATH (a planted python3 could be hijacked).
        with mock.patch.dict(os.environ, {"PATH": "/nonexistent"}):
            r = run_tests(SAMPLE_REPO)
        self.assertTrue(r.ran, r.summary)
        self.assertTrue(r.passed, r.summary)


if __name__ == "__main__":
    unittest.main()
