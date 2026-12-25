# G8 requalification after the repository audit fixes (2026-12-25)

Base commit: `8c2662ad7ed038cf02a9834c3677739d35da5592`. The receipt's Git commit is this base; its artifact
hashes identify the changed sources.

## Faults found

- Finite but extreme timestamps made the Python reader stop with an exception.
  The Node reader produced `NaN` metrics, which pass every tolerance comparison.
- The CSV adapter accepted `1_000` as a number and non-ASCII digits as an
  integer, and stopped with an unhandled error on `²`.
- The Track 2 Python/Node comparison used `zip()`, so a missing Node scenario
  would have been skipped silently. None was missing in any retained run.

## Repair

Both readers return `SCHEMA_ERROR` when any metric is not finite; the schema
states this rule. The CSV adapter accepts ASCII decimal numbers only. Track 2
stops unless both simulators return the same scenarios in the same order. The
new tests cover each case.

## Results

Python 3.11.18, pytest 9.0.3, z3-solver 4.15.4.0, Node 22.24.0, Linux x86-64.

- 58/58 astronomy tests pass.
- `run_demo.py --write-evidence` returns `PASS_G8_ASTRONOMY_TIMESTAMP_DEMO`.
  Apart from runtimes, the schema hash and the readers' hashes and line counts,
  `result.json` is identical to the run it replaces.

The simulator, formal and physical flows were not rerun; no RTL or locked input
changed.
