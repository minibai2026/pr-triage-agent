"""Unit tests for review-body rendering: secrets never leak into output."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pr_triage.comments import summary_body  # noqa: E402
from pr_triage.fix import ProposedFix  # noqa: E402


class TestCommentsRedaction(unittest.TestCase):
    def test_trivial_fix_display_never_leaks_password(self):
        # a2 second review (2026-11-29): the Trivial fixes display row
        # quoted fx.before/fx.after raw; a fix on a line carrying a
        # credential would paste it into the public review body.
        fx = ProposedFix(
            rule="F03", file="notes.md", line=3,
            before='# teh note: password="S3cret-Fix-5432"',
            after='# the note: password="S3cret-Fix-5432"')
        body = summary_body("looks-good", [], [], None, [fx], False)
        self.assertNotIn("S3cret-Fix-5432", body)
        self.assertIn("[REDACTED]", body)
