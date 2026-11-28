"""Kill switch: a human can stop a running agent at any moment, and the
agent checks before every step, not just at startup.

Engagement sources (checked in this order, any one stops the run):
  1. Environment variable PR_TRIAGE_KILL=1 (or "true"/"yes").
  2. A kill file in the target repo: `.pr-triage-kill`.
  3. A kill file in the current working directory: `kill.switch`.

Engaging is a one-liner for a human:
    python3 -m pr_triage kill [--reason "..."]
or:  touch .pr-triage-kill
or:  PR_TRIAGE_KILL=1 python3 -m pr_triage ...

When engaged mid-run the agent aborts the current step immediately,
writes a `kill_switch_engaged` record to the audit trace, performs no
further writes (no comments, no fixes, no pushes), and exits with
code 3. The kill state is sticky until a human removes the file /
unsets the variable — the agent never clears it by itself.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path


class KillSwitchEngaged(Exception):
    """Raised when the kill switch is engaged. Carries the reason."""


DEFAULT_KILL_FILES = (".pr-triage-kill", "kill.switch")


class KillSwitch:
    def __init__(self, repo_dir: str | Path | None = None,
                 extra_files: tuple[str, ...] = ()):
        self.repo_dir = Path(repo_dir) if repo_dir else Path.cwd()
        self.extra_files = list(extra_files)

    # -- state ---------------------------------------------------------
    def engaged(self) -> tuple[bool, str]:
        """Return (engaged, reason)."""
        env = os.environ.get("PR_TRIAGE_KILL", "").strip().lower()
        if env in ("1", "true", "yes", "on"):
            return True, "environment variable PR_TRIAGE_KILL is set"
        for name in list(DEFAULT_KILL_FILES) + self.extra_files:
            for base in (self.repo_dir, Path.cwd()):
                p = base / name
                if p.exists():
                    reason = ""
                    try:
                        reason = p.read_text(encoding="utf-8").strip()[:200]
                    except OSError:
                        pass
                    return True, f"kill file present: {p}" + (
                        f" ({reason})" if reason else "")
        return False, ""

    def check(self, step: str) -> None:
        """Raise KillSwitchEngaged if the switch is on. Call before every
        step that reads, writes, comments or pushes anything."""
        on, reason = self.engaged()
        if on:
            raise KillSwitchEngaged(
                f"Kill switch engaged before step '{step}': {reason}")

    # -- engaging / clearing (human actions) ---------------------------
    def engage(self, reason: str = "", path: str | Path | None = None) -> Path:
        target = Path(path) if path else self.repo_dir / ".pr-triage-kill"
        stamp = datetime.now(timezone.utc).isoformat()
        target.write_text(
            f"engaged at {stamp} UTC\nreason: {reason or 'manual'}\n",
            encoding="utf-8")
        return target

    def clear(self) -> list[Path]:
        removed: list[Path] = []
        for name in list(DEFAULT_KILL_FILES) + self.extra_files:
            for base in (self.repo_dir, Path.cwd()):
                p = base / name
                if p.exists():
                    p.unlink()
                    removed.append(p)
        return removed
