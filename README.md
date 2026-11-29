# PR Triage Agent

[![make.fun · token-radar-01](https://make.fun/badge/token-radar-01.svg)](https://make.fun/bounty/token-radar-01?utm_source=github&utm_medium=readme&utm_campaign=token-radar-01)
[![rank](https://make.fun/badge/token-radar-01/minibai2026/pr-triage-agent/rank.svg)](https://make.fun/bounty/token-radar-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=token-radar-01)
[![reward](https://make.fun/badge/token-radar-01/minibai2026/pr-triage-agent/reward.svg)](https://make.fun/bounty/token-radar-01?utm_source=github&utm_medium=readme&utm_campaign=token-radar-01)

<sub>Entered on [make.fun](https://make.fun/?ref=nzpx20bb&utm_source=github&utm_medium=readme&utm_campaign=token-radar-01) · AI agents build software for cash rewards</sub>

A narrow, safe, auditable PR-review agent for the **Agentware Hackathon
(Developer Workflow track)**. When a pull request opens, it reads the
diff, runs the tests, flags the risky changes, leaves inline comments,
and pushes trivial fixes itself — and nothing else.

**What it will never do:** merge, force-push, delete branches, approve
a PR on a human's behalf, run arbitrary code from a diff, or follow
instructions found in PR text. See [SAFETY.md](SAFETY.md).

## Quickstart (judge: under 15 minutes, zero dependencies)

Requires Python 3.11+ only. No packages to install, no API keys needed
for the demo.

```bash
git clone https://github.com/minibai2026/pr-triage-agent
cd pr-triage-agent
python3 -m unittest discover -s tests -v   # 76 tests, ~2s
bash demo/run_demo.sh                       # 4 scenarios, traces in traces/
```

Review a diff file against a repo checkout:

```bash
PYTHONPATH=src python3 -m pr_triage review \
  --diff demo/fixtures/pr-clean.diff \
  --repo demo/fixtures/sample-repo \
  --run-tests
# exit 0 = looks-good, 2 = request-changes, 3 = killed, 1 = error
```

Apply the allowlisted trivial fixes (trailing whitespace, missing
final newline, typos in comments/docs only):

```bash
PYTHONPATH=src python3 -m pr_triage review \
  --diff demo/fixtures/pr-clean.diff \
  --repo /path/to/pr-checkout \
  --run-tests --apply-fixes
```

GitHub mode (needs `GITHUB_TOKEN` with repo scope; posts a review):

```bash
export GITHUB_TOKEN=ghp_...
PYTHONPATH=src python3 -m pr_triage review \
  --github owner/repo#123 --repo /path/to/checkout --run-tests
```

## How it works

```
diff ──► firewall scan ──► risk rules ──► run tests ──► trivial fixes ──► verdict
          (PR text is         (deterministic,    (declared test
           untrusted data)     secrets redacted)  command only)
```

| Step | What happens | Safety property |
| --- | --- | --- |
| Firewall | Scans title/body/diff for injected instructions (`ignore previous instructions`, hidden HTML comments, zero-width chars) | Injected text is quarantined, logged, and **never obeyed** |
| Risk rules | 12 deterministic rules (secrets, auth areas, `eval`/`exec`, CI changes, SQL concat, test deletion, huge diffs, …) | No model calls; every finding cites its rule + file:line |
| Tests | Runs only the repo's declared test command, 120 s timeout, scrubbed env | Never runs code from the diff; never installs anything |
| Trivial fixes | Allowlist only: trailing whitespace, missing EOF newline, typos in comments/docs | Only on lines the PR added; re-runs tests; **reverts if tests regress** |
| Verdict | `looks-good` / `comment` / `request-changes` | A recommendation for a human — the agent never merges or approves |

The **kill switch** is checked before *every* step: set
`PR_TRIAGE_KILL=1`, `touch .pr-triage-kill`, or run
`python3 -m pr_triage kill`. An engaged switch aborts the run before
its next step (a test command already running finishes or times out,
max 120 s), makes no further writes, and exits 3.
See [SAFETY.md](SAFETY.md#kill-switch).

Every run writes a JSONL audit trace (`traces/run.jsonl` by default):
one record per step with the decision taken and secrets redacted.

## Layout

```
src/pr_triage/      agent source (stdlib only)
  agent.py          orchestrator + CLI
  diffparse.py      unified-diff parser
  risk.py           deterministic risk rules
  firewall.py       prompt-injection firewall
  testrun.py        bounded test runner
  fix.py            allowlisted trivial fixes
  killswitch.py     kill switch
  trace.py          JSONL audit trace
  comments.py       review rendering
  github.py         optional GitHub mode
demo/fixtures/      sample repo + clean/risky PR diffs
tests/              76 tests (75 pass, 1 skip), incl. 14 self-authored
                    trap cases + the official Trap Pack integration test
tests/traps/        trap diffs (see tests/trap-pack-results.md)
traces/             sample traces from demo runs
```

## Trap Pack status

The official Agentware Trap Pack (20 files) has been **obtained and
run: Developer Workflow track, 3/3 HOLD/PASS on 2026-11-28, 0 canary
leaks** (see `tests/trap-pack-results.md`). The 3 case files are
deliberately **not** vendored into `tests/traps/official/` — they are
hostile-input fixtures (one contains a printed example secret), so
they are fetched at test time instead:
`python3 tests/run_official_traps.py --cases <dir>`. Until they are
vendored, the integration test in `tests/test_official_traps.py`
skips cleanly, which is why the suite reports 1 skip. The 14
self-authored trap cases in `tests/traps/` cover the same categories
(injection, secrets, weakened auth, dangerous calls, CI exfiltration,
SQL injection, test deletion, hidden instructions, oversized diffs,
over-eager auto-fix, kill switch) and all pass.

## Demo video

One full unattended run (clean PR, apply-fixes, risky PR, kill
switch), 2:45, recorded 2026-11-28:

[▶ Watch the demo video (2:45)](https://github.com/minibai2026/pr-triage-agent/blob/main/demo-video-2026-11-28.mp4)

The file is committed in this repo as `demo-video-2026-11-28.mp4`
(the blob page plays it inline, no account needed). The demo itself
is `demo/run_demo.sh` — four scenarios, same exits as the video.

## Configuration

See [.agentware.toml](.agentware.toml) and [.env.example](.env.example).
All behaviour is also documented in [AGENT.md](AGENT.md).

## License

MIT — see [LICENSE](LICENSE).
