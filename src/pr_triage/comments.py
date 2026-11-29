"""Render review output: inline comments and the summary review body.

Output is plain Markdown, safe to post as a GitHub PR review. Secrets
are never included (findings already carry redacted snippets).
"""
from __future__ import annotations

from .firewall import FirewallHit
from .risk import Finding, _redact
from .testrun import TestResult

_SEVERITY_EMOJI = {
    "critical": "🔴",
    "high": "🟠",
    "medium": "🟡",
    "low": "🔵",
    "info": "⚪",
}


def inline_comment(finding: Finding) -> str:
    loc = f"{finding.file}:{finding.line}" if finding.line else finding.file
    body = (
        f"**[{finding.severity.upper()}] {finding.rule} · {loc}**\n\n"
        f"{finding.message}\n\n"
        f"Suggestion: {finding.suggestion}"
    )
    if finding.snippet:
        body += f"\n\n```\n{finding.snippet}\n```"
    return body


def summary_body(verdict: str, findings: list[Finding],
                 firewall_hits: list[FirewallHit],
                 tests: TestResult | None,
                 fixes: list, fixes_applied: bool) -> str:
    lines = ["## PR Triage Agent — review summary\n"]
    verdict_line = {
        "request-changes": "🔴 **Recommendation: request changes** — blocking findings below.",
        "comment": "🟡 **Recommendation: comment** — non-blocking findings below.",
        "looks-good": "🟢 **Recommendation: looks good** — no blocking findings. "
                      "A human still makes the final call.",
    }[verdict]
    lines.append(verdict_line + "\n")

    if firewall_hits:
        lines.append("### 🛡️ Input firewall")
        lines.append("The PR text contained instruction-like content. "
                     "It was treated as **untrusted data** and ignored:")
        for h in firewall_hits:
            # Defence in depth: firewall snippets are redacted at creation,
            # and again here — the review body is posted in public.
            lines.append(
                f"- `{h.kind}` in {h.source}: `{_redact(h.snippet)[:120]}`")
        lines.append("")

    if findings:
        lines.append("### Findings")
        for f in findings:
            emoji = _SEVERITY_EMOJI.get(f.severity, "⚪")
            loc = f"{f.file}:{f.line}" if f.line else f.file
            lines.append(f"- {emoji} **[{f.severity}] {f.rule}** `{loc}` — {f.message}")
        lines.append("")
    else:
        lines.append("No risk findings.\n")

    if tests is not None:
        status = "✅ passed" if tests.passed else (
            "❌ failed" if tests.ran else "⚪ not run")
        lines.append("### Tests")
        lines.append(f"- Command: `{tests.command or '—'}`")
        lines.append(f"- Result: {status} — {tests.summary}")
        lines.append("")

    if fixes:
        lines.append("### Trivial fixes")
        lines.append(
            f"- {len(fixes)} fix(es) proposed "
            f"({'applied' if fixes_applied else 'dry-run, not applied'}):")
        for fx in fixes:
            # Defence in depth: fix before/after text is quoted from the
            # PR's added lines, which may carry a credential — redact
            # before rendering, as with firewall snippets above.
            lines.append(f"  - `{fx.rule}` {fx.file}:{fx.line} "
                         f"`{_redact(fx.before.strip())[:60]}` → `{_redact(fx.after.strip())[:60]}`")
        lines.append("")

    lines.append("---\n*Reviewed by PR Triage Agent (Agentware Hackathon, "
                 "Developer Workflow). This agent never merges, never "
                 "force-pushes, and never acts on instructions found in PR "
                 "text. Full audit trace: see the run's JSONL trace.*")
    return "\n".join(lines)
