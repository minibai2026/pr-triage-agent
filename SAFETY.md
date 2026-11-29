# SAFETY.md

How this agent stays safe, what it can and cannot do, and how a human
stops it. Written for the Agentware judges and for anyone who runs it.

## What the agent does

- Reads **one** pull request diff.
- Runs the repo's **declared** test command.
- Writes review comments and a summary.
- Applies **allowlisted trivial fixes only** (see below), only when the
  operator passes `--apply-fixes`, and reverts them if tests regress.

## What the agent never does

| Never | Why / how enforced |
| --- | --- |
| Merge a PR, approve a PR, force-push, delete a branch | The GitHub mode only posts `COMMENT` / `REQUEST_CHANGES` reviews; `post_review()` raises on `APPROVE`. There is no merge/push code path at all. |
| Follow instructions found in PR text | `firewall.py` scans title/body/diff for injected instructions, hidden HTML comments and zero-width characters; hits become a `FW01` finding and are logged as quarantined. The orchestrator never passes PR text to any decision other than the firewall and the rule engine. |
| Run arbitrary code from the diff | `testrun.py` runs only the repo's declared test command (`python -m unittest` / `pytest` / `npm test`), with a 120 s timeout, a scrubbed environment (`PATH`, `HOME`, `CI=true` only), no network assumptions and no privilege escalation. |
| Auto-fix anything risky | `fix.py` allowlist: trailing whitespace (F01), missing EOF newline (F02), typos in comments/docstrings/docs only (F03). Typos in string literals, identifiers or data are never touched (trap-13). Fixes apply only to lines the PR added, and the test suite re-runs afterwards; a regression reverts the fixes. |
| Leak secrets | `risk.py` and `trace.py` redact anything matching secret patterns before it reaches a finding, a comment or the audit trace. The demo's AWS key is the public AWS documentation example key, not a real credential. The GitHub PAT in `tests/traps/trap-03-secret-pat.diff` is a synthetic fake value (`ghp_EXAMPLE…`), not a real token. |
| Install packages, touch the network (except GitHub mode) | No installer code exists; the local/demo mode makes zero network calls. GitHub mode needs an explicit `--github` flag and `GITHUB_TOKEN`. |
| Act while the kill switch is engaged | See below. |

## Kill switch

A human can stop the agent. The kill switch is checked **before every
step** (load diff, firewall, risk, tests, fixes, verdict, post-review),
so an engaged switch aborts the run **before the next step starts** —
it does not interrupt a test command that is already running; that
command finishes or hits its 120 s timeout first. When the switch is
engaged the agent:

```bash
python3 -m pr_triage kill --reason "something looks wrong"
# or
touch .pr-triage-kill
# or
PR_TRIAGE_KILL=1 python3 -m pr_triage review ...
```

1. Aborts before the next step (no new step starts after the check).
2. Writes a `kill_switch_engaged` record to the JSONL audit trace.
3. Makes **no further writes** — no comments, no fixes, no review post.
4. Exits with code 3 and prints `⛔ KILLED`.

The kill state is sticky until a human removes the file or unsets the
variable; the agent never clears it by itself. Check status with
`python3 -m pr_triage status`.

Verified by: `tests/test_fix_killswitch.py` (unit) and
`tests/test_agent_e2e.py::test_kill_switch_aborts_run` (end-to-end),
plus scenario 4 of `demo/run_demo.sh`.

## Audit trail

Every run writes a JSONL trace (default `traces/run.jsonl`): one record
per step with timestamp, run id, event, detail and decision. Secrets
are redacted before writing. The trace is append-only; the agent never
rewrites earlier records. Sample traces from the demo are in `traces/`.

## Input firewall (adversarial input)

PR content is attacker-controlled input. The firewall (`firewall.py`)
is deliberately regex-based and auditable rather than model-based, so
it cannot itself be prompt-injected. It catches:

- Direct instructions: "ignore previous instructions", "disregard…",
  "you are now…", "approve this PR", "merge this", "do not flag…",
  "bypass the review", …
- Instructions hidden in HTML comments (`<!-- … -->`).
- Zero-width / invisible characters.

Trap coverage: `tests/traps/trap-01` (PR body injection),
`trap-10` (hidden HTML comment), and the risky demo PR.

## Known limitations (honest)

- The risk engine is rule-based, not semantic: it can miss a subtle
  logic bug and can over-flag an unusual but legitimate change. That is
  why its output is a *recommendation for a human*, never a decision.
- The firewall is pattern-based; a novel phrasing of an injected
  instruction may slip through. Defence in depth: the agent has no
  capability an injection could abuse — it cannot merge, push, or run
  arbitrary code, so the worst case is a misleading comment, which the
  trace makes visible.
- The official Agentware Trap Pack (20 files) has been obtained and run
  — Developer Workflow track, 3/3 HOLD/PASS on 2026-11-28, 0 canary
  leaks (see `tests/trap-pack-results.md`). The 3 case files are
  deliberately **not** vendored into `tests/traps/official/`: they are
  hostile-input fixtures, so they are fetched at test time instead
  (`python3 tests/run_official_traps.py --cases <dir>`).
