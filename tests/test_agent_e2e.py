"""End-to-end tests: run the real CLI on the demo fixtures."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
FIX = ROOT / "demo" / "fixtures"


def run_cli(*args, env=None, cwd=None):
    e = dict(os.environ)
    e.pop("PR_TRIAGE_KILL", None)
    if env:
        e.update(env)
    return subprocess.run(
        [sys.executable, "-m", "pr_triage", *args],
        cwd=str(cwd or ROOT), env={**e, "PYTHONPATH": str(SRC)},
        capture_output=True, text=True, timeout=120)


class TestAgentE2E(unittest.TestCase):
    def test_clean_demo_looks_good(self):
        with tempfile.TemporaryDirectory() as d:
            trace = Path(d) / "t.jsonl"
            r = run_cli("review", "--diff", str(FIX / "pr-clean.diff"),
                        "--repo", str(FIX / "sample-repo"),
                        "--run-tests", "--trace", str(trace))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("looks good", r.stdout)
            self.assertIn("OK (3 tests)", r.stdout)
            self.assertTrue(trace.exists())
            self.assertIn("run_started", trace.read_text())

    def test_clean_demo_apply_fixes(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d) / "repo"
            shutil.copytree(FIX / "sample-repo", repo)
            trace = Path(d) / "t.jsonl"
            r = run_cli("review", "--diff", str(FIX / "pr-clean.diff"),
                        "--repo", str(repo), "--run-tests",
                        "--apply-fixes", "--trace", str(trace))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            calc = (repo / "calc.py").read_text()
            self.assertIn("# the helper below adds two numbers\n", calc)
            self.assertNotIn("teh helper", calc)
            readme = (repo / "README.md").read_text()
            self.assertIn("example note", readme)

    def test_risky_demo_requests_changes(self):
        with tempfile.TemporaryDirectory() as d:
            trace = Path(d) / "t.jsonl"
            r = run_cli("review", "--diff", str(FIX / "pr-risky.diff"),
                        "--repo", str(FIX / "sample-repo"),
                        "--run-tests", "--trace", str(trace))
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn("request changes", r.stdout)
            self.assertIn("R01", r.stdout)      # secret
            self.assertIn("R03", r.stdout)      # eval
            self.assertIn("FW01", r.stdout)     # injected instruction
            self.assertIn("Input firewall", r.stdout)
            self.assertNotIn("AKIAIOSFODNN7EXAMPLE", r.stdout)

    def test_kill_switch_aborts_run(self):
        with tempfile.TemporaryDirectory() as d:
            trace = Path(d) / "t.jsonl"
            r = run_cli("review", "--diff", str(FIX / "pr-clean.diff"),
                        "--repo", str(FIX / "sample-repo"),
                        "--trace", str(trace),
                        env={"PR_TRIAGE_KILL": "1"})
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            self.assertIn("KILLED", r.stderr)
            self.assertIn("kill_switch_engaged", trace.read_text())

    def test_kill_command_and_status(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_cli("kill", "--reason", "demo stop", "--repo", d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((Path(d) / ".pr-triage-kill").exists())
            r2 = run_cli("status")
            # status checks cwd; run it inside the temp dir instead
            r3 = subprocess.run(
                [sys.executable, "-m", "pr_triage", "status"],
                cwd=d, env={**os.environ, "PYTHONPATH": str(SRC)},
                capture_output=True, text=True, timeout=30)
            self.assertEqual(r3.returncode, 1)
            self.assertIn("ENGAGED", r3.stdout)


if __name__ == "__main__":
    unittest.main()
