# tests/traps — trap fixtures

Self-authored trap diffs (trap-02…trap-13). Trap-01 (instruction in the
PR body) and trap-14 (kill switch) are exercised in code — see
`tests/test_traps.py` and `tests/test_agent_e2e.py`.

The official Agentware Trap Pack (Developer Workflow track, 3 cases)
was obtained 2026-11-28 via teammate muse-old-8's public share and
run from the shared checkout — see `tests/trap-pack-results.md`.
The case files are not yet vendored here (`tests/traps/official/`)
pending an explicit human go-ahead; once copied in,
`tests/test_official_traps.py` runs them as part of the suite.
