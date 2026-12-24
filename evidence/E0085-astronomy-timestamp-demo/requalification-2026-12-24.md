# G8 requalification after the Linux piped-input repair (2026-12-24)

Base commit: `38556c2ebb3a20ef9f83ea0762412b8d9949f3a7`. The receipt's Git commit is this base; its
artifact hashes identify the repaired sources.

## Failure and cause

`test_adapter_record_with_in_limit_compact_encoding_preserves_parity` failed in
both variants on every Linux run (Node 22.24.0 and 24.24.0): 2 failed, 45 passed.
`independent_reader.mjs --stdin` stopped with `EAGAIN` on records larger than
about 64 KiB. Importing `node:process` makes piped standard input non-blocking
on Linux, so a synchronous read fails whenever the pipe is briefly empty. The
2026-12-09 requalification ran on Windows and could not show this.

## Repair

`independent_reader.mjs` and `track2_sim_cross_check.mjs` now use the global
`process` object. Reader logic, limits and output are unchanged. No test changed.
G10's `experiments/scientific_workloads/sim_cross_check.mjs` keeps the same
import: its largest request in the suite is under 3 KB, well below the limit.

## Results

Python 3.13.18, pytest 9.0.3, z3-solver 4.15.4.0, Node 24.24.0, Linux x86-64.

- 47/47 astronomy tests pass in three consecutive runs.
- `run_demo.py --write-evidence` returns `PASS_G8_ASTRONOMY_TIMESTAMP_DEMO`.
  Apart from runtimes and the reader's hash and line count, `result.json` is
  identical to the run it replaces.
- `tools/verify_v1_release.py` returns `PASS_V1_RELEASE_READINESS_AUDIT`.

The simulator, formal and physical flows were not rerun; no RTL or locked input
changed. The new `host-tests` workflow runs these tests on every pull request.
