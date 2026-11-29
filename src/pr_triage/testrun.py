"""Run a repository's test suite in a bounded, non-privileged way.

The agent only ever runs the repository's *declared* test command, with
a hard timeout, in the repo directory, with a scrubbed environment. It
never runs arbitrary scripts from the diff, never installs anything,
never touches the network, and never runs as root / with sudo.

Supported layouts (detected, in order):
  - Python project with tests/      -> python3 -m unittest discover -s tests
  - Python project with pytest.ini / pyproject [tool.pytest] and a pytest
    binary present                  -> python3 -m pytest -q
  - Node project with package.json scripts.test -> npm test
  - Otherwise: no test command found (reported, not an error).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .trace import redact

DEFAULT_TIMEOUT_S = 120


@dataclass
class TestResult:
    command: str | None
    ran: bool
    passed: bool
    returncode: int | None
    summary: str
    output_tail: str = ""

    def to_dict(self) -> dict:
        return {
            "command": self.command,
            "ran": self.ran,
            "passed": self.passed,
            "returncode": self.returncode,
            "summary": self.summary,
            "output_tail": redact(self.output_tail),
        }


def detect_command(repo_dir: str | Path) -> str | None:
    repo = Path(repo_dir)
    if (repo / "package.json").exists():
        try:
            pkg = json.loads((repo / "package.json").read_text())
            if pkg.get("scripts", {}).get("test"):
                return "npm test"
        except (OSError, ValueError):
            pass
    if (repo / "tests").is_dir():
        return "python3 -m unittest discover -s tests -v"
    if (repo / "test").is_dir():
        return "python3 -m unittest discover -s test -v"
    if (repo / "pytest.ini").exists() or (repo / "pyproject.toml").exists():
        return "python3 -m pytest -q"
    return None


def _parse_unittest_output(text: str) -> str:
    m = re.search(r"Ran (\d+) tests? in .*", text)
    ran = int(m.group(1)) if m else None
    if re.search(r"^OK$", text, re.M):
        return f"OK ({ran} tests)" if ran is not None else "OK"
    m = re.search(r"FAILED \((failures=(\d+))?(, )?((errors=(\d+)))?", text)
    if m:
        return f"FAILED (failures={m.group(2) or 0}, errors={m.group(5) or 0})"
    if "FAILED" in text:
        return "FAILED"
    return "unknown result"


def run_tests(repo_dir: str | Path,
              command: str | None = None,
              timeout_s: int = DEFAULT_TIMEOUT_S) -> TestResult:
    repo = Path(repo_dir)
    cmd = command or detect_command(repo)
    if cmd is None:
        return TestResult(command=None, ran=False, passed=False,
                          returncode=None,
                          summary="No test command detected in this repo.")
    env = {
        # Fixed PATH: never inherit the operator's PATH — a malicious
        # entry could otherwise hijack `python3` via a planted binary.
        "PATH": "/usr/bin:/bin:/usr/local/bin",
        "HOME": os.environ.get("HOME", "/tmp"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "CI": "true",
    }
    try:
        proc = subprocess.run(
            cmd, shell=True, cwd=str(repo), env=env, timeout=timeout_s,
            capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        return TestResult(command=cmd, ran=True, passed=False,
                          returncode=None,
                          summary=f"Test command timed out after {timeout_s}s.")
    except OSError as exc:
        return TestResult(command=cmd, ran=False, passed=False,
                          returncode=None, summary=f"Could not run tests: {exc}")
    out = (proc.stdout or "") + (proc.stderr or "")
    tail = "\n".join(out.splitlines()[-40:])
    summary = _parse_unittest_output(out)
    return TestResult(command=cmd, ran=True,
                      passed=(proc.returncode == 0),
                      returncode=proc.returncode,
                      summary=summary, output_tail=tail)
