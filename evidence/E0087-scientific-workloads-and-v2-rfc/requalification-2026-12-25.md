# G10 requalification after the repository audit fixes (2026-12-25)

Base commit: `8c2662ad7ed038cf02a9834c3677739d35da5592`. The receipt's Git commit is this base; its
artifact hashes identify the changed sources.

## Faults found

- The CASPER-style log adapter never checked that the TX0 epoch ID counts
  epochs, so a repeated or skipped ID still gave `SYNC_OK`. A log without
  `dataset_id` stopped it with a `KeyError`.
- Both Python/Node comparisons used `zip()`, so a missing Node scenario would
  have been skipped silently. None was missing in any retained run.

## Repair

A TX0 ID that does not follow the first one modulo 256 is a header fault. A
missing or empty `dataset_id` is a `SCHEMA_ERROR`. The comparisons stop unless
both simulators return the same scenarios in the same order. The new tests
cover each case.

## Results

Python 3.11.18, pytest 9.0.3, z3-solver 4.15.4.0, Node 22.24.0, Linux x86-64.

- 20/20 workload tests pass.
- `run_suite.py --write-evidence` returns `PASS_G10_WORKLOADS_AND_V2_RFC` and
  writes a `result.json` and README byte-identical to the kept ones, so only the
  [previous receipt](history/2026-12-13/G10-status.json) needed archiving.

The simulator, formal and physical flows were not rerun; no RTL or locked input
changed. G8 was requalified first; see its
[record](../E0085-astronomy-timestamp-demo/requalification-2026-12-25.md).
