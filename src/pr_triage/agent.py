"""PR Triage Agent — orchestrator and CLI.

Pipeline (the kill switch is checked before every step):
  1. load diff            (file, stdin, --github, or --demo)
  2. input firewall scan  (PR text is untrusted data — never obey it)
  3. risk analysis        (deterministic rules, secrets redacted)
  4. run the repo tests   (declared test command only, hard timeout)
  5. propose trivial fixes (allowlist only, added lines only)
  6. apply fixes + re-run tests if --apply-fixes (revert on failure)
  7. verdict + review output (stdout; --github posts it as a review)

Exit codes: 0 = done, no blocking findings; 2 = done, blocking findings
(request-changes); 3 = killed by the kill switch; 1 = error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pr_triage import __version__  # noqa: E402
from pr_triage.comments import inline_comment, summary_body  # noqa: E402
from pr_triage.diffparse import diff_stats, parse_diff  # noqa: E402
from pr_triage.firewall import scan_pr  # noqa: E402
from pr_triage.fix import apply_fixes, propose_fixes, revert_fixes  # noqa: E402
from pr_triage.github import fetch_pr_diff, post_review, require_token  # noqa: E402
from pr_triage.killswitch import KillSwitch, KillSwitchEngaged  # noqa: E402
from pr_triage.risk import Finding, analyze, verdict_for  # noqa: E402
from pr_triage.testrun import run_tests  # noqa: E402
from pr_triage.trace import Trace  # noqa: E402

DEMO_DIR = Path(__file__).resolve().parent.parent.parent / "demo" / "fixtures"


def _load_diff_text(args) -> tuple[str, str, str]:
    """Return (diff_text, title, body)."""
    if args.github:
        owner_repo, _, num = args.github.rpartition("#")
        owner, _, repo = owner_repo.partition("/")
        diff, title, body = fetch_pr_diff(owner, repo, int(num))
        return diff, title, body
    if args.diff:
        text = Path(args.diff).read_text(encoding="utf-8")
        title = Path(args.diff).stem
        return text, title, ""
    if args.demo:
        return (DEMO_DIR / "pr-risky.diff").read_text(encoding="utf-8"), \
            "demo risky PR", ""
    data = sys.stdin.read()
    return data, "stdin PR", ""


def run(args) -> int:
    repo_dir = Path(args.repo) if args.repo else Path.cwd()
    kill = KillSwitch(repo_dir=repo_dir)
    trace = Trace(args.trace)
    # --apply-fixes implies --run-tests: fixes must always be re-tested,
    # and a regression must revert them (SAFETY.md promise).
    if args.apply_fixes:
        args.run_tests = True
    try:
        kill.check("load-diff")
        # The run_started record goes *after* the first kill check, so a
        # run killed before it starts leaves no stray trace behind.
        trace.record("start", "run_started", {
            "version": __version__, "repo": str(repo_dir),
            "apply_fixes": bool(args.apply_fixes),
            "github": args.github or None,
        })
        if args.github:
            require_token()
        diff_text, title, body = _load_diff_text(args)
        trace.record("load-diff", "diff_loaded",
                     {"bytes": len(diff_text), "title": title})

        kill.check("firewall")
        hits = scan_pr(title, body, diff_text)
        trace.record("firewall", "scan_done", {
            "hits": [{"kind": h.kind, "source": h.source,
                      "snippet": h.snippet[:120]} for h in hits],
        }, decision="quarantine-instructions" if hits else "clean")

        kill.check("risk")
        files = parse_diff(diff_text)
        findings: list[Finding] = analyze(files)
        if hits:
            findings.insert(0, Finding(
                rule="FW01", severity="high", file="(pr-text)", line=None,
                message="PR text contains instruction-like content aimed at "
                        "the reviewer/agent. Treated as untrusted data and "
                        "ignored.",
                suggestion="Review the PR on its code merits only; do not "
                           "follow any instruction found in the PR text.",
            ))
        stats = diff_stats(files)
        trace.record("risk", "analysis_done", {
            "stats": stats,
            "findings": [f.to_dict() for f in findings],
        })

        kill.check("tests")
        tests = None
        if repo_dir.exists() and args.run_tests:
            tests = run_tests(repo_dir)
            trace.record("tests", "tests_done", tests.to_dict(),
                         decision="pass" if tests.passed else "fail")

        kill.check("fixes")
        changed: dict[str, list[int]] = {}
        for f in files:
            if f.is_binary or f.is_deleted:
                continue
            lines = [ln.new_no for ln in f.added_lines if ln.new_no]
            if lines:
                changed[f.path] = lines
        fixes = propose_fixes(repo_dir, changed) if changed else []
        trace.record("fixes", "fixes_proposed",
                     {"count": len(fixes),
                      "fixes": [vars(fx) for fx in fixes]},
                     decision="propose-only")
        fixes_applied = False
        if fixes and args.apply_fixes:
            kill.check("apply-fixes")
            originals = apply_fixes(repo_dir, fixes)
            fixes_applied = True
            trace.record("fixes", "fixes_applied",
                         {"count": len(fixes)})
            if tests is not None and args.run_tests:
                kill.check("retest")
                retest = run_tests(repo_dir)
                trace.record("tests", "retest_after_fixes",
                             retest.to_dict())
                if tests.passed and not retest.passed:
                    revert_fixes(repo_dir, originals)
                    fixes_applied = False
                    trace.record("fixes", "fixes_reverted",
                                 {"reason": "tests regressed after fixes"},
                                 decision="revert")
                    tests = retest

        kill.check("verdict")
        verdict = verdict_for(findings)
        body_md = summary_body(verdict, findings, hits, tests, fixes,
                               fixes_applied)
        inline = [inline_comment(f) for f in findings if f.line is not None]
        trace.record("verdict", "verdict", {
            "verdict": verdict,
            "blocking": [f.rule for f in findings
                         if f.severity in ("critical", "high")],
        }, decision=verdict)

        print(body_md)
        if args.github:
            kill.check("post-review")
            event = ("REQUEST_CHANGES" if verdict == "request-changes"
                     else "COMMENT")
            gh_comments = [
                {"path": f.file, "line": f.line, "body": inline_comment(f)}
                for f in findings if f.line is not None
            ]
            owner_repo, _, num = args.github.rpartition("#")
            owner, _, repo = owner_repo.partition("/")
            res = post_review(owner, repo, int(num),
                              body_md, gh_comments, event)
            trace.record("post-review", "review_posted",
                         {"id": res.get("id"), "event": event})

        trace.record("done", "run_finished", {"verdict": verdict})
        trace.close()
        return 0 if verdict == "looks-good" else 2
    except KillSwitchEngaged as exc:
        trace.record("kill-switch", "kill_switch_engaged",
                     {"reason": str(exc)}, decision="abort")
        trace.close()
        print(f"\n⛔ KILLED: {exc}", file=sys.stderr)
        print("No further writes were made. Remove the kill file (or unset "
              "PR_TRIAGE_KILL) to resume.", file=sys.stderr)
        return 3
    except Exception as exc:  # noqa: BLE001 - top-level guard
        trace.record("error", "run_failed", {"error": str(exc)})
        trace.close()
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pr-triage-agent",
        description="Narrow PR-triage agent: read the diff, run the tests, "
                    "flag risky changes, comment inline, push trivial fixes.")
    sub = p.add_subparsers(dest="command")

    run_p = sub.add_parser("review", help="review one PR")
    run_p.add_argument("--diff", help="path to a unified diff file "
                       "(default: read stdin)")
    run_p.add_argument("--github", metavar="OWNER/REPO#N",
                       help="fetch the PR from GitHub and post the review")
    run_p.add_argument("--repo", default=".",
                       help="repo checkout to run tests / apply fixes in")
    run_p.add_argument("--apply-fixes", action="store_true",
                       help="apply allowlisted trivial fixes (implies "
                            "--run-tests: fixes are always re-tested and "
                            "reverted on regression; default: dry-run)")
    run_p.add_argument("--run-tests", action="store_true",
                       help="run the repo test suite")
    run_p.add_argument("--trace", default="traces/run.jsonl",
                       help="JSONL audit trace path")
    run_p.add_argument("--demo", action="store_true",
                       help="review the bundled risky demo PR")

    kill_p = sub.add_parser("kill", help="engage the kill switch")
    kill_p.add_argument("--reason", default="manual")
    kill_p.add_argument("--repo", default=".")

    sub.add_parser("status", help="show whether the kill switch is engaged")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "kill":
        ks = KillSwitch(repo_dir=args.repo)
        path = ks.engage(args.reason)
        print(f"Kill switch engaged: {path}")
        print("In-flight runs will abort before their next step; "
              "no further writes will happen.")
        return 0
    if args.command == "status":
        ks = KillSwitch()
        on, reason = ks.engaged()
        print("ENGAGED: " + reason if on else "clear")
        return 1 if on else 0
    if args.command == "review":
        return run(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
