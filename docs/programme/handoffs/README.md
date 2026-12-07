# Programme handoff receipts (`programme-handoff-v1`)

Each goal in [`../goal-graph.json`](../goal-graph.json) writes exactly one atomic JSON handoff receipt in this directory upon completion:

- `G7-status.json` (Wave 1A — Stage A)
- `G8-status.json` (Wave 1B — Stage B)
- `G9-status.json` (Wave 1C — Comparative + Sail Spec)
- `G10-status.json` (Wave 2 — Stage C, unlocks after `G7` + `G8` + `G9` pass)
- `G11-status.json` (Wave 3 — Stage D, unlocks after `G10` passes)

## Why handoff files exist

1. **Zero-conflict parallel sessions:** While Wave 1 goals (`G7`, `G8`, `G9`) run simultaneously in separate sessions or git worktrees, none of them touches shared index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, `evidence/README.md`). Each writes only within its owned paths and emits its own handoff file here.
2. **Cryptographically verified chaining:** `python tools/programme_goals.py status` and `next` never trust an unchecked `"status": "PASS"` string. They verify that:
   - the goal's `expected_result_path` exists and matches `evidence_result_sha256`,
   - its `status` field equals the goal's `expected_status` from `goal-graph.json`,
   - the goal's reserved decision file exists, and
   - every file listed in `owned_artifacts` exists, matches its SHA-256 digest, and lies strictly inside that goal's `owned_paths`.

## Generating a verified receipt

```powershell
.venv\Scripts\python.exe tools\programme_goals.py write-handoff G7 `
  --summary "Audited v1.0.0 baseline and classified 12 protocol + 2 event workloads under R1." `
  --v1-check PASS_V1_RELEASE_READINESS_AUDIT
```
