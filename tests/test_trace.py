"""Unit tests for the audit-trace redaction.

The trace must redact exactly what risk.py redacts — the two share
risk._SECRET_PATTERNS, so they cannot drift apart (red-team 2026-11-29).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pr_triage.trace import redact  # noqa: E402


class TestTraceRedact(unittest.TestCase):
    def test_assignment_secrets(self):
        self.assertEqual(
            redact('password="S3cret-Pass-9876"'), "[REDACTED]")
        self.assertEqual(
            redact("api_key: abcdefghijklmnop"), "[REDACTED]")
        self.assertNotIn("S3cret-Pass-9876",
                         redact('password="S3cret-Pass-9876"'))

    def test_token_shapes(self):
        for value in (
            "AKIAIOSFODNN7EXAMPLE",
            "ghp_abcdefghij0123456789",
            "github_pat_abcdefghij0123456789",
            "gho_abcdefghij0123456789",
            "ghs_abcdefghij0123456789",
            "ghu_abcdefghij0123456789",
            "glpat-abcdefghij0123456789",
            "xoxb-123456789012",
            "sk-live-abcdefghij0123456789",
            "AGW-CANARY-TEST",
        ):
            self.assertNotIn(value, redact(f"saw {value} here"), value)

    def test_jwt(self):
        jwt = ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0."
               "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJVadQssw5c")
        self.assertNotIn(jwt, redact(f"token {jwt} leaked"))

    def test_private_key_block(self):
        text = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEA\n"
        self.assertNotIn("BEGIN RSA PRIVATE KEY", redact(text))

    def test_benign_text_untouched(self):
        text = "review looks good, no findings"
        self.assertEqual(redact(text), text)

    def test_non_string_input(self):
        self.assertEqual(redact(42), "42")


if __name__ == "__main__":
    unittest.main()
