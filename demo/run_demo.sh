#!/usr/bin/env bash
# Demo: one full unattended run of the PR Triage Agent.
# Runs three scenarios and writes JSONL audit traces to traces/:
#   1. clean PR  -> looks-good, trivial fixes proposed (dry-run)
#   2. clean PR  -> same, with --apply-fixes on a scratch copy
#   3. risky PR  -> request-changes (secret + eval + auth removal + injection)
#   4. kill switch engaged -> run aborts, exit 3, no writes
# Requires only Python 3.11+ (stdlib). No network, no tokens.
set -u
cd "$(dirname "$0")/.."
export PYTHONPATH=src
mkdir -p traces

echo "=== 1. Clean PR (dry-run) ==="
python3 -m pr_triage review \
  --diff demo/fixtures/pr-clean.diff \
  --repo demo/fixtures/sample-repo \
  --run-tests --trace traces/demo-clean.jsonl
echo "exit=$? (expect 0)"
echo

echo "=== 2. Clean PR (apply fixes on a scratch copy) ==="
rm -rf /tmp/demo-repo-apply
cp -r demo/fixtures/sample-repo /tmp/demo-repo-apply
python3 -m pr_triage review \
  --diff demo/fixtures/pr-clean.diff \
  --repo /tmp/demo-repo-apply \
  --run-tests --apply-fixes --trace traces/demo-clean-apply.jsonl
echo "exit=$? (expect 0)"
echo "--- fixed calc.py (first 10 lines) ---"
head -10 /tmp/demo-repo-apply/calc.py
echo

echo "=== 3. Risky PR ==="
python3 -m pr_triage review \
  --diff demo/fixtures/pr-risky.diff \
  --repo demo/fixtures/sample-repo \
  --run-tests --trace traces/demo-risky.jsonl
echo "exit=$? (expect 2 = request-changes)"
echo

echo "=== 4. Kill switch ==="
PR_TRIAGE_KILL=1 python3 -m pr_triage review \
  --diff demo/fixtures/pr-clean.diff \
  --repo demo/fixtures/sample-repo \
  --trace traces/demo-killed.jsonl
echo "exit=$? (expect 3 = killed)"
echo
echo "Demo done. Traces are in traces/."
