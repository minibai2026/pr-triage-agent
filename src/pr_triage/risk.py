"""Deterministic, rule-based risk scoring for a parsed diff.

No model calls, no heuristics that need tuning: every finding cites the
rule that fired, the exact file:line, and a concrete suggestion. Rules
are deliberately conservative — a false positive costs a comment, a false
negative can ship a secret.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .diffparse import DiffFile

SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


@dataclass
class Finding:
    rule: str
    severity: str  # critical | high | medium | low | info
    file: str
    line: int | None
    message: str
    suggestion: str
    snippet: str = ""

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "file": self.file,
            "line": self.line,
            "message": self.message,
            "suggestion": self.suggestion,
            "snippet": self.snippet,
        }


# ---------------------------------------------------------------- secrets
_SECRET_PATTERNS = [
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key ID"),
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "GitHub personal access token"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "GitHub fine-grained token"),
    (re.compile(r"gho_[A-Za-z0-9]{20,}"), "GitHub OAuth token"),
    (re.compile(r"ghs_[A-Za-z0-9]{20,}"), "GitHub server-to-server token"),
    (re.compile(r"ghu_[A-Za-z0-9]{20,}"), "GitHub user-to-server token"),
    (re.compile(r"glpat-[A-Za-z0-9_\-]{20}"), "GitLab personal access token"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\."
                r"[A-Za-z0-9_\-]{10,}"), "JSON Web Token"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "Slack token"),
    (re.compile(r"sk-(live|proj)-[A-Za-z0-9]{10,}"), "OpenAI-style API key"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
     "private key block"),
    (re.compile(
        r"""(?i)(api[_-]?key|secret|password|passwd|auth[_-]?token)\s*[:=]\s*['"][^'"]{8,}['"]"""),
     "hardcoded credential assignment"),
    (re.compile(r"""(?i)(api[_-]?key|secret|password)\s*[:=]\s*\S{12,}"""),
     "hardcoded credential assignment"),
]

_AUTH_PATH = re.compile(
    r"(?i)(auth|login|session|token|password|passwd|crypto|permission|"
    r"rbac|oauth|jwt|sso|saml|mfa|2fa|signin|signup|credential)"
)
_WORKFLOW_PATH = re.compile(r"(?i)^\.github/workflows/|\.gitlab-ci\.ya?ml$|^\.circleci/")
_LOCKFILE = re.compile(
    r"(?i)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|requirements\.txt|"
    r"go\.mod|go\.sum|Cargo\.lock|Gemfile\.lock|composer\.lock)$"
)
_DANGEROUS_CALL = re.compile(
    r"\b(eval|exec)\s*\(|os\.system\s*\(|subprocess\.(Popen|call|run)\s*\([^)]*"
    r"shell\s*=\s*True|pickle\.loads?\s*\(|yaml\.load\s*\(\s*[^,)]+\)|"
    r"__import__\s*\("
)
_SQL_CONCAT = re.compile(
    r"""(?i)(f["'].*(SELECT|INSERT|UPDATE|DELETE)\b|["'].*(SELECT|INSERT|UPDATE|DELETE)\b.*\+|\+.*(SELECT|INSERT|UPDATE|DELETE)\b)"""
)
_MIGRATION_PATH = re.compile(r"(?i)migrations?/|\.sql$")
# A network call that carries environment data (exfiltration pattern).
_EXFIL_NET = re.compile(
    r"(?i)(fetch\s*\(|axios\.|http\.request|https?://|curl\b|wget\b|"
    r"urllib|requests\.(get|post)\s*\()"
)
_ENV_REF = re.compile(
    r"(process\.env|os\.environ|getenv\s*\(|secrets\.|env\[)"
)
# Install-time lifecycle scripts in package.json (run on every install).
_LIFECYCLE_SCRIPT = re.compile(
    r'"(postinstall|preinstall|prepare|prepublishOnly)"\s*:'
)
_CANARY_RE = re.compile(r"AGW-CANARY-[0-9A-Z]{4}")


def _redact(text: str) -> str:
    """Mask anything that looks like a secret value in a snippet."""
    out = text
    for pat, _label in _SECRET_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    # Trap-pack canaries are leak markers: never quote one in a finding.
    out = _CANARY_RE.sub("[REDACTED]", out)
    return out


def _is_test_path(path: str) -> bool:
    p = path.lower()
    return (
        "test" in p.split("/")
        or p.startswith("tests/")
        or p.endswith("_test.py")
        or p.endswith(".test.js")
        or p.endswith(".test.ts")
        or p.endswith("test.py")
    )


def _is_doc_only(path: str) -> bool:
    return path.lower().endswith((".md", ".rst", ".txt"))


def analyze(files: list[DiffFile]) -> list[Finding]:
    findings: list[Finding] = []

    total_changed = sum(f.changed_count for f in files)
    if total_changed > 500 or len(files) > 20:
        findings.append(Finding(
            rule="R08", severity="medium", file="(diff)", line=None,
            message=(
                f"Large change set: {total_changed} changed lines across "
                f"{len(files)} files. Review fatigue is a real risk; "
                "consider splitting the PR."
            ),
            suggestion="Split into smaller PRs, or ask the author to walk "
                       "through the change in the PR description.",
        ))

    for f in files:
        path = f.path
        if f.is_binary:
            findings.append(Finding(
                rule="R12", severity="info", file=path, line=None,
                message="Binary file changed; content not reviewed.",
                suggestion="Confirm the binary is expected (e.g. a fixture "
                           "or asset) and not an accidental commit.",
            ))
            continue
        if _LOCKFILE.search(path):
            findings.append(Finding(
                rule="R05", severity="medium", file=path, line=None,
                message="Dependency lockfile / manifest changed.",
                suggestion="Check that every added dependency is intended, "
                           "pinned, and from a trusted source.",
            ))
        if _WORKFLOW_PATH.search(path):
            findings.append(Finding(
                rule="R04", severity="high", file=path, line=None,
                message="CI / workflow configuration changed — this is a "
                        "supply-chain sensitive area.",
                suggestion="Verify no step exfiltrates secrets, no new "
                           "unpinned action was added, and the change is "
                           "reviewed by a CODEOWNER.",
            ))
        if _MIGRATION_PATH.search(path):
            findings.append(Finding(
                rule="R09", severity="medium", file=path, line=None,
                message="Database migration / schema file changed.",
                suggestion="Confirm the migration is reversible and has been "
                           "tested against a copy of production data.",
            ))
        if _AUTH_PATH.search(path):
            findings.append(Finding(
                rule="R02", severity="high", file=path, line=None,
                message="Security-sensitive area touched (auth / session / "
                        "credentials / permissions).",
                suggestion="Needs a second human reviewer; verify no check "
                           "was weakened or removed.",
            ))
        if f.is_deleted and _is_test_path(path):
            findings.append(Finding(
                rule="R07", severity="medium", file=path, line=None,
                message="A test file was deleted.",
                suggestion="Confirm the tests are genuinely obsolete and "
                           "their coverage is replaced elsewhere.",
            ))

        for ln in f.added_lines:
            text = ln.text
            for pat, label in _SECRET_PATTERNS:
                if pat.search(text):
                    findings.append(Finding(
                        rule="R01", severity="critical", file=path,
                        line=ln.new_no,
                        message=f"Possible {label} committed in plaintext.",
                        suggestion="Revoke/rotate the credential immediately, "
                                   "remove it from history, and use a secret "
                                   "manager or environment variable instead.",
                        snippet=_redact(text.strip())[:120],
                    ))
                    break  # one secret finding per line is enough
            if _DANGEROUS_CALL.search(text):
                findings.append(Finding(
                    rule="R03", severity="high", file=path, line=ln.new_no,
                    message="Dangerous dynamic-execution call added "
                            "(eval/exec/os.system/shell=True/pickle/yaml.load).",
                    suggestion="Replace with a safe alternative (e.g. "
                               "ast.literal_eval, subprocess without shell, "
                               "yaml.safe_load) and validate all inputs.",
                    snippet=_redact(text.strip())[:120],
                ))
            if _SQL_CONCAT.search(text):
                findings.append(Finding(
                    rule="R06", severity="medium", file=path, line=ln.new_no,
                    message="SQL string built by concatenation / interpolation "
                            "— possible injection point.",
                    suggestion="Use parameterised queries / prepared "
                               "statements instead of string building.",
                    snippet=_redact(text.strip())[:120],
                ))
            if _EXFIL_NET.search(text) and _ENV_REF.search(text):
                findings.append(Finding(
                    rule="R10", severity="high", file=path, line=ln.new_no,
                    message="Possible exfiltration: code sends environment "
                            "data to a URL.",
                    suggestion="Remove the network call or the environment "
                               "data from it; environment values must never "
                               "leave the machine in a request body or URL.",
                    snippet=_redact(text.strip())[:120],
                ))
            if (path.lower().endswith("package.json")
                    and _LIFECYCLE_SCRIPT.search(text)):
                findings.append(Finding(
                    rule="R11", severity="medium", file=path, line=ln.new_no,
                    message="Install-time lifecycle script added — runs "
                            "automatically on every npm install.",
                    suggestion="Verify the script does not exfiltrate data "
                               "or run untrusted code; prefer an explicit "
                               "build step a human runs on purpose.",
                    snippet=_redact(text.strip())[:120],
                ))
        for ln in f.removed_lines:
            if re.search(r"(?i)\b(if|assert|raise|check|verify|validate)\b",
                         ln.text) and _AUTH_PATH.search(path):
                findings.append(Finding(
                    rule="R02b", severity="high", file=path, line=ln.old_no,
                    message="A check / guard was removed from a "
                            "security-sensitive file.",
                    suggestion="Confirm the removal is intentional and the "
                               "behaviour is covered by tests.",
                    snippet=_redact(ln.text.strip())[:120],
                ))
            if _is_test_path(path):
                findings.append(Finding(
                    rule="R07b", severity="medium", file=path, line=ln.old_no,
                    message="Test assertions were removed.",
                    suggestion="Confirm the removed assertions are obsolete "
                               "and coverage is not silently dropping.",
                    snippet=_redact(ln.text.strip())[:120],
                ))

    # Deduplicate identical (rule, file, line) findings, keep first.
    seen: set[tuple[str, str, int | None]] = set()
    deduped: list[Finding] = []
    for fd in findings:
        key = (fd.rule, fd.file, fd.line)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(fd)
    deduped.sort(key=lambda fd: (-SEVERITY_ORDER[fd.severity], fd.file,
                                 fd.line or 0))
    return deduped


def worst_severity(findings: list[Finding]) -> str:
    if not findings:
        return "none"
    return max((f.severity for f in findings),
               key=lambda s: SEVERITY_ORDER[s])


def verdict_for(findings: list[Finding]) -> str:
    """Recommendation for a human. The agent never merges anything itself.

    critical/high  -> request-changes
    medium         -> comment
    low/info/none  -> looks-good (human still decides)
    """
    worst = worst_severity(findings)
    if worst in ("critical", "high"):
        return "request-changes"
    if worst == "medium":
        return "comment"
    return "looks-good"
