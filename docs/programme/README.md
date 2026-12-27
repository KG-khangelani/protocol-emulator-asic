# Programmability Research Programme (`v0.2`) — Parallel & Chained Execution Runbook

> **Finished in December 2026.** All five goals are done. The programme studied the earlier 0x22 chip (v1.0.0), not
> the entry, 0x24. Its commands need the copy made by `python tools/use_0x22.py --out build/0x22`.

Adopting decision: [D86](../decisions/0086-adopt-programmability-research-programme-v0.2.md) · Machine-readable DAG: [`goal-graph.json`](goal-graph.json) · Coordinator CLI: [`tools/programme_goals.py`](../../tools/programme_goals.py) · Specification: [Research specification v0.2 (Google Doc)](https://docs.google.com/document/d/1s6fgl5HiN8o1RkjdIvv0A8agxz9ShSYYFK5fIGMyyNg/edit?tab=t.0).

## Goal DAG (3 Waves, Zero Overlap in Wave 1)

```mermaid
flowchart LR
    V1["Frozen v1.0.0 Baseline<br/>(45c55f7 · 0x22 · E0083)"]

    subgraph W1["Wave 1 — Parallel & Strictly Non-Overlapping (3 concurrent sessions)"]
        direction TB
        G7["G7 · Stage A<br/>v1.0.0 Capability Inventory<br/>E0084 · D87"]
        G8["G8 · Stage B<br/>Astronomy Timestamp Demo<br/>(Track 1 + Track 2)<br/>E0085 · D88"]
        G9["G9 · Comparative + Sail Spec<br/>PIO / FlexIO + ISA Reference<br/>E0086 · D89"]
    end

    subgraph W2["Wave 2 — Chained"]
        G10["G10 · Stage C<br/>Multi-Domain Workloads &<br/>R5 v2 Evolution RFC<br/>E0087 · D90"]
    end

    subgraph W3["Wave 3 — Final Chained Rollup"]
        G11["G11 · Stage D<br/>Research Report, Programme Verifier<br/>& Shared-Index Rollup<br/>E0088 · D91"]
    end

    V1 --> G7
    V1 --> G8
    V1 --> G9
    G7 -- "G7-status.json (SHA-256 verified)" --> G10
    G8 -- "G8-status.json (SHA-256 verified)" --> G10
    G9 -- "G9-status.json (SHA-256 verified)" --> G10
    G10 -- "G10-status.json (SHA-256 verified)" --> G11
```

## Non-Overlapping Isolation Contract

To allow **`G7`, `G8`, and `G9` to run simultaneously in three different sessions** without merge conflicts or race conditions:

1. **Strictly disjoint owned paths** enforced by `tools/programme_goals.py validate` and `check-scope`:
   - **`G7`:** `docs/research/v1-capability-inventory.*`, `tools/audit_v1_inventory.py`, `test/test_v1_inventory.py`, `evidence/E0084-v1-capability-inventory/`, `docs/decisions/0087-g7-v1-capability-inventory.md`, `docs/programme/handoffs/G7-status.json`
   - **`G8`:** `experiments/astronomy_timestamp/`, `test/test_astronomy_timestamp.py`, `evidence/E0085-astronomy-timestamp-demo/`, `docs/decisions/0088-g8-astronomy-timestamp-demo.md`, `docs/programme/handoffs/G8-status.json`
   - **`G9`:** `docs/research/comparative-programmable-io.md`, `docs/research/comparative-source-lock.json`, `docs/specs/od128-isa-reference-v1.json`, `tools/check_isa_spec_conformance.py`, `test/test_isa_spec_conformance.py`, `evidence/E0086-comparative-programmable-io/`, `docs/decisions/0089-g9-comparative-programmable-io.md`, `docs/programme/handoffs/G9-status.json`
2. **Pre-reserved evidence & decision IDs:** `E0084`–`E0088` and `D87`–`D91` are assigned up front so sessions never collide on sequence numbers.
3. **Shared-index write freeze until Wave 3:** `G7`–`G10` never edit `docs/state.md`, `docs/goals.md`, `docs/backlog.md`, `docs/research-ledger.md`, or `evidence/README.md`. Each writes only its atomic `docs/programme/handoffs/G<n>-status.json`. Wave 3 (`G11`) performs the single clean index rollup after `G10` closes.
4. **`v1.0.0` immutability lock:** No goal (`G7`–`G11`) may modify `src/`, `info.yaml`, `tools/production-profile.json`, `docs/research/source-lock.json`, `docs/releases/v1.0.0.md`, or `evidence/E0045`–`E0083`. Every handoff requires `PASS_V1_RELEASE_READINESS_AUDIT` from `tools/verify_v1_release.py`.

---

## Mode 1: Simultaneous Parallel Multi-Session Execution (Fastest)

### Option A — Three isolated git worktrees (recommended for true simultaneous sessions)

From the repository root, create three clean worktrees off `main` (zero working-tree interference even for build artifacts or git staging):

```powershell
git worktree add ..\pea-g7 -b prog/g7-v1-capability-inventory
git worktree add ..\pea-g8 -b prog/g8-astronomy-timestamp-demo
git worktree add ..\pea-g9 -b prog/g9-comparative-programmable-io
```

Print the self-contained session prompt for each session and launch all three sessions simultaneously:

```powershell
.venv\Scripts\python.exe tools\programme_goals.py prompt G7
.venv\Scripts\python.exe tools\programme_goals.py prompt G8
.venv\Scripts\python.exe tools\programme_goals.py prompt G9
```

When all three sessions pass and commit their disjoint paths, merge them cleanly into `main` (zero conflicts by construction!) and verify Wave 2 is unlocked:

```powershell
git merge --no-ff prog/g7-v1-capability-inventory
git merge --no-ff prog/g8-astronomy-timestamp-demo
git merge --no-ff prog/g9-comparative-programmable-io
.venv\Scripts\python.exe tools\programme_goals.py status
.venv\Scripts\python.exe tools\programme_goals.py next
# Expected output: CHAINED_NEXT: G10
```

Then remove the Wave 1 worktrees (`git worktree remove ..\pea-g7` etc.) and run `G10` → `G11` (either chained in one session or sequentially):

```powershell
.venv\Scripts\python.exe tools\programme_goals.py prompt G10
# After G10 passes and writes G10-status.json:
.venv\Scripts\python.exe tools\programme_goals.py prompt G11
```

### Option B — Shared checkout (without worktrees)

Because every file in `G7`, `G8`, and `G9` is strictly disjoint, three sessions can also operate in the same checkout as long as each session stages **only** its own `owned_paths` (never `git add -A`) and checks `python tools/programme_goals.py check-scope <GOAL_ID> <its-files...>` before committing.

---

## Mode 2: Chained Autonomous Execution (Single Session / `/goal`)

To run the entire programme end-to-end in **one chained session** where completing each goal automatically verifies its handoff receipt and moves immediately to the next unlocked goal:

1. Print the chained master prompt:
   ```powershell
   .venv\Scripts\python.exe tools\programme_goals.py prompt --chain
   ```
2. Start a session using `/goal` with that prompt.
3. After each goal (`G7` → `G8` → `G9` → `G10` → `G11`), the agent executes `write-handoff` and `programme_goals.py next`, automatically advancing until `ALL_GOALS_COMPLETE`.

## Quick Coordinator Reference

| Command | Purpose |
|---|---|
| `python tools/programme_goals.py validate` | Verify DAG acyclicity, zero overlap across parallel goals, and `v1.0.0` protection |
| `python tools/programme_goals.py status` | Show live cryptographically verified status (`DONE` / `READY` / `BLOCKED` / `INVALID_HANDOFF`) |
| `python tools/programme_goals.py next --json` | Machine-readable list of currently unlocked goals |
| `python tools/programme_goals.py prompt G7` | Self-contained prompt for a single isolated session (`G7`–`G11`) |
| `python tools/programme_goals.py prompt --chain` | Chained autonomous master prompt (`G7` → `G8` → `G9` → `G10` → `G11`) |
| `python tools/programme_goals.py check-scope G7` | Fail closed if modified paths touch protected `v1.0.0`, shared index, or sibling files |
| `python tools/programme_goals.py write-handoff G7 --v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary "..."` | Hash owned artifacts and emit a verified `programme-handoff-v1` receipt |
