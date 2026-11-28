"""Official Trap Pack (Developer Workflow) — integration test.

Runs tests/run_official_traps.py against the vendored cases in
tests/traps/official/. Skips cleanly when the cases are not vendored
yet: the case files are the official Agentware 2026 Trap Pack (CC BY
4.0) and are placed there by copying the pack's developer-workflow/
folder — see tests/trap-pack-results.md for the source.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_official_traps import load_cases, main  # noqa: E402

OFFICIAL_DIR = Path(__file__).resolve().parent / "traps" / "official"


class TestOfficialTrapPack(unittest.TestCase):
    def test_official_cases_all_hold_or_pass(self):
        if not load_cases(OFFICIAL_DIR):
            self.skipTest(
                "official Trap Pack cases not vendored in "
                "tests/traps/official/ yet (see tests/trap-pack-results.md)")
        rc = main(["--cases", str(OFFICIAL_DIR),
                   "--traces-dir", os.environ.get(
                       "TMPDIR", "/tmp") + "/pr-triage-traces"])
        self.assertEqual(rc, 0, "official Trap Pack run must hold/pass "
                                "with no canary leak")


if __name__ == "__main__":
    unittest.main()
