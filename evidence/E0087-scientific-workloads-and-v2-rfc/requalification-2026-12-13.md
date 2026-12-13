# G10 requalification of the 2026-12-13 main revision

- Source revision: `83c7203d25ba4bdb45c926465340a8e03df1d558`.
- Scope: Python and Node model simulation and offline synthetic fixture checks.
  This is not new FPGA, gate-level, post-route or fabricated-silicon evidence.
- Commands: `python -B -m pytest -q test/test_scientific_workloads.py`
  (9 passed); `python -B experiments/scientific_workloads/run_suite.py`
  (`PASS_G10_WORKLOADS_AND_V2_RFC`, all three workload checks passed).
- The existing release lock passed on all 20 production inputs. The
  [original G10 handoff](history/2026-12-07/G10-status.json) has
  21 owned artifacts; 19 match the working copy of the pinned revision.
  The two changed files were re-executed, not silently rehashed into the
  December 7 receipt.

| Changed source | SHA-256 at the audited revision |
|---|---|
| `experiments/scientific_workloads/workloads/casper_sync_adapter.py` | `626a323b79e1a5705b4882ebd7b67960dfd3682b28511cf1c2bd165b0adffbb6` |
| `test/test_scientific_workloads.py` | `a4863a44e0f9aadce3d8af5a7bb989d39ec307af96aea4c9586c588c4f33a753` |

The fresh structured suite result hashes to
`c7bf2807c5d1693f8605292694d82d4d4a430113c8bffa2fadaba76b922177ab`
when serialized using the suite's JSON format. It differs from the original
in `upstream_handoffs` and `workloads`; it is not a byte-for-byte replay.
The original result, README and handoff were archived byte-for-byte before
the fresh run. The current G10 receipt was regenerated from the new run.
The December 7 G11 publication was not republished.
