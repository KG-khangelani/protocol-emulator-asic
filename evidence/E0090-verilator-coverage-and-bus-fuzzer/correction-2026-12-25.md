# E0090 correction: expression coverage was overstated (2026-12-25)

## What was wrong

`coverage_parser.py` skipped every coverage point whose text contains an
apostrophe, such as `pc <= 8'hfd`. It dropped 66 of 4,170 points: 46 in
`src/*.v` and 20 in the vendor SRAM model. Five of the 46 were never hit, so the
report said 18 uncovered points when there were 23.

| Metric | Published 7 December | Corrected |
| --- | ---: | ---: |
| Expression, `src/*.v` | 173/180 (96.11%) | 214/226 (94.69%) |
| Uncovered points, `src/*.v` | 18 | 23 |
| Expression, vendor SRAM model | N/A (0) | 12/20 (60.00%) |

Line, branch and toggle coverage, the 282,271 compared edges, the 0 mismatches,
the 63 covergroup bins and the stimulus trace hash are unchanged.

## The five points

| Point | Why it cannot be hit |
| --- | --- |
| `m1_engine.v:125`, `m1_engine.v:131` | They need `COMPACT_PHASE` to be 0. The parameter is 1 in the frozen chip. |
| `m1_engine.v:318`, `m1_engine.v:460` | They need `pc` of 254 or more. A decoded or waiting instruction has `pc` below 128. |
| `m1_program_store.v:95` | It needs `pc` to be nonzero and differ from the prefetch address. |

The last two rows are not argued from reading alone.
`experiments/dv_coverage_fuzzer/prove_unreachable.py` proves them by k-induction
on copies of the frozen sources, with the SRAM returning any value on any
cycle and only an initial reset assumed. The same run proves the invariants
behind the older explanations for `m1_engine.v:279`, `m1_engine.v:347` and
`m1_program_store.v:91`. Five controls, one per invariant, must fail and do.

## Repair

The parser now accepts apostrophes and raises an error on any point it cannot
read. `test/test_dv_coverage_fuzzer.py` covers both.

`result.json` and `README.md` were regenerated with Verilator
`5.051 devel rev v5.050-108-gcac2c3df1` from the pinned OSS CAD Suite archive,
run directly on Linux and not in the workbench container. The replaced files are
in Git at `bb951ed`. No RTL or locked input changed.
