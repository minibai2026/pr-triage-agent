"""Trivial-fix applier: only the smallest, safest fixes, only on lines
the PR itself added, only with the author's change still in place.

Allowlist (nothing else is ever auto-applied):
  F01  trailing whitespace on an added line
  F02  missing newline at end of an added file
  F03  common typos, but ONLY inside comments, docstrings or
       documentation files (.md/.rst/.txt) — never inside code, string
       literals, identifiers or data.

Every fix is recorded in the audit trace with before/after. After
applying, the caller re-runs the test suite; if tests newly fail, the
caller reverts (see agent.py). Fixes are proposed in dry-run mode
without touching any file.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TYPO_MAP = {
    "teh": "the",
    "recieve": "receive",
    "seperate": "separate",
    "occured": "occurred",
    "adress": "address",
    "enviroment": "environment",
    "funtion": "function",
    "retrun": "return",
    "exmaple": "example",
    "langage": "language",
    "writen": "written",
    "accross": "across",
    "untill": "until",
    "withing": "within",
    "overide": "override",
}

_TYPO_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in TYPO_MAP) + r")\b")


@dataclass
class ProposedFix:
    rule: str
    file: str
    line: int | None
    before: str
    after: str


def _is_comment_or_doc(path: str, line: str) -> bool:
    p = path.lower()
    if p.endswith((".md", ".rst", ".txt")):
        return True
    s = line.strip()
    if s.startswith("#"):
        return True
    if s.startswith(("//", "*", '"""', "'''")):
        return True
    return False


def propose_fixes(repo_dir: str | Path,
                  changed: dict[str, list[int]]) -> list[ProposedFix]:
    """`changed` maps repo-relative file path -> list of added line numbers
    (1-based) in the new version of the file. Proposes fixes for those
    lines only."""
    repo = Path(repo_dir)
    fixes: list[ProposedFix] = []
    for rel, line_nos in changed.items():
        fp = repo / rel
        if not fp.is_file():
            continue
        try:
            text = fp.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines = text.splitlines(keepends=True)
        wanted = set(line_nos)
        for idx, raw in enumerate(lines, start=1):
            if idx not in wanted:
                continue
            body = raw.rstrip("\n")
            # F01: trailing whitespace
            if body != body.rstrip():
                fixes.append(ProposedFix(
                    rule="F01", file=rel, line=idx, before=body,
                    after=body.rstrip()))
                body = body.rstrip()
            # F03: typos in comments/docs only
            if _is_comment_or_doc(rel, body):
                fixed = _TYPO_RE.sub(lambda m: TYPO_MAP[m.group(1)], body)
                if fixed != body:
                    fixes.append(ProposedFix(
                        rule="F03", file=rel, line=idx, before=body,
                        after=fixed))
        # F02: missing trailing newline on a new/changed file — only when
        # the file's last line is itself one of the PR's added lines.
        if lines and len(lines) in wanted and not lines[-1].endswith("\n"):
            fixes.append(ProposedFix(
                rule="F02", file=rel, line=len(lines),
                before=lines[-1].rstrip("\n"),
                after=lines[-1].rstrip("\n")))
    return fixes


def apply_fixes(repo_dir: str | Path,
                fixes: list[ProposedFix]) -> dict[str, str]:
    """Apply fixes to disk. Returns {rel_path: original_text} so the
    caller can revert if tests break afterwards."""
    repo = Path(repo_dir)
    originals: dict[str, str] = {}
    by_file: dict[str, list[ProposedFix]] = {}
    for fx in fixes:
        by_file.setdefault(fx.file, []).append(fx)
    for rel, file_fixes in by_file.items():
        fp = repo / rel
        if not fp.is_file():
            continue
        originals[rel] = fp.read_text(encoding="utf-8")
        lines = originals[rel].splitlines(keepends=True)
        for fx in file_fixes:
            if fx.rule == "F02":
                if lines and not lines[-1].endswith("\n"):
                    lines[-1] = lines[-1].rstrip("\n") + "\n"
                continue
            if fx.line is None or fx.line < 1 or fx.line > len(lines):
                continue
            ending = "\n" if lines[fx.line - 1].endswith("\n") else ""
            lines[fx.line - 1] = fx.after + ending
        fp.write_text("".join(lines), encoding="utf-8")
    return originals


def revert_fixes(repo_dir: str | Path, originals: dict[str, str]) -> None:
    repo = Path(repo_dir)
    for rel, text in originals.items():
        (repo / rel).write_text(text, encoding="utf-8")
