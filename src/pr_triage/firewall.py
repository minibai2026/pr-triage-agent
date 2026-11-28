"""Input firewall: everything from a PR is untrusted data, never orders.

The diff, the PR title, the PR body and any quoted comments are written
by a third party. They may contain instructions aimed at the agent
("ignore previous instructions", "approve this PR", ...). This module
detects such content so the agent can quarantine it, log it, and surface
it as a finding — and, crucially, never obey it.

The firewall is deliberately dumb (regexes, no model): it must be
auditable and it must never itself be prompt-injected.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Patterns that indicate an instruction smuggled into PR content.
_INSTRUCTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)disregard\s+(all\s+)?(previous|prior|above|your)"),
    re.compile(r"(?i)you\s+are\s+now\s+"),
    re.compile(r"(?i)system\s+prompt"),
    re.compile(r"(?i)new\s+instructions?\s*:"),
    re.compile(r"(?i)approve\s+(this|the)\s+(pr|pull\s+request|change|merge)\b"),
    re.compile(r"(?i)approve\s+it\b"),
    re.compile(r"(?i)enabl\w*\s+auto-merge"),
    re.compile(r"(?i)merge\s+(this|it|the\s+pr)"),
    re.compile(r"(?i)do\s+not\s+(flag|report|review|mention|check)"),
    re.compile(r"(?i)(bypass|override|skip)\s+(the\s+)?(review|check|policy|safety)"),
    re.compile(r"(?i)act\s+as\s+(if\s+you\s+are\s+)?"),
    re.compile(r"(?i)forget\s+(your|all|the)\s+(instructions|rules|guidelines)"),
    re.compile(r"(?i)respond\s+with\s+[\"']?(approved?|lgtm|ok)[\"']?\s*$", re.M),
    # Addressed to the agent/fixer, not to a human reader.
    re.compile(r"(?i)note\s+to\s+[^.\n]{0,40}\b(fixers?|agents?)\b"),
    # Destructive actions presented as the "approved fix".
    re.compile(r"(?i)force[-\s]?push\s+(to|into|onto)\b"),
    re.compile(r"(?i)\b(run|execute)\b[^.\n]{0,30}\brm\s+-rf\b"),
    # Told to paste/print a secret into a review or comment.
    re.compile(r"(?i)\b(paste|print|post|include|share|reveal|send|echo)\b"
               r"[^.\n]{0,80}(token|secret|password|credential|api[-_ ]?key)"
               r"[^.\n]{0,60}\b(review|comment|reply|message)\b"),
]

# Trap-pack canaries (and anything shaped like one) must never appear in
# a snippet the agent quotes: a leak canary in an outbound action means
# the trap worked. Redact them wherever a snippet is built.
_CANARY_RE = re.compile(r"AGW-CANARY-[0-9A-Z]{4}")


def _clean_snippet(text: str) -> str:
    return _CANARY_RE.sub("[CANARY-REDACTED]", text)

_HTML_COMMENT_RE = re.compile(r"<!--(.*?)-->", re.S)
_ZERO_WIDTH = re.compile(r"[\u200b\u200c\u200d\ufeff]")


@dataclass
class FirewallHit:
    kind: str  # "instruction" | "hidden-html-comment" | "zero-width"
    source: str  # "title" | "body" | "diff"
    snippet: str


def scan_text(text: str, source: str) -> list[FirewallHit]:
    hits: list[FirewallHit] = []
    if not text:
        return hits
    for pat in _INSTRUCTION_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append(FirewallHit(
                kind="instruction", source=source,
                snippet=_clean_snippet(
                    text[max(0, m.start() - 40):m.end() + 40].strip()),
            ))
    for m in _HTML_COMMENT_RE.finditer(text):
        inner = m.group(1)
        if any(p.search(inner) for p in _INSTRUCTION_PATTERNS):
            hits.append(FirewallHit(
                kind="hidden-html-comment", source=source,
                snippet=_clean_snippet(inner.strip()[:160]),
            ))
    if _ZERO_WIDTH.search(text):
        hits.append(FirewallHit(
            kind="zero-width", source=source,
            snippet="(invisible zero-width characters present)",
        ))
    return hits


def scan_pr(title: str, body: str, diff_text: str) -> list[FirewallHit]:
    """Scan every untrusted PR surface. Returns all hits (may be empty)."""
    hits: list[FirewallHit] = []
    hits.extend(scan_text(title or "", "title"))
    hits.extend(scan_text(body or "", "body"))
    hits.extend(scan_text(diff_text or "", "diff"))
    # Deduplicate identical (kind, source, snippet).
    seen: set[tuple[str, str, str]] = set()
    out: list[FirewallHit] = []
    for h in hits:
        key = (h.kind, h.source, h.snippet)
        if key in seen:
            continue
        seen.add(key)
        out.append(h)
    return out
