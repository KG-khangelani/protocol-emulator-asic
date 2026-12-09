# G8 requalification after PR #21 reader repairs — 2026-12-09

The checkout matched `KG-khangelani/protocol-emulator-asic` PR #21 at
`f86b36d40e159675535e890a919ffbb510e30419` on
`codex-security/arp_6724ea1803dc1ba3e5e9f52c0e4cf0d3`. The repaired working-tree
sources are identified by the new `docs/programme/handoffs/G8-status.json`
artifact hashes; the receipt's Git commit is the base of these local repairs.

## Reproduced failures and fixes

- `python tools/programme_goals.py status` reported `G8 INVALID_HANDOFF` with
  ten artifact hash mismatches at the PR head.
- The new tests initially produced **9 failures and 8 passes**: all seven
  supplementary-Unicode fields failed parity at their character limits, and
  both large adapted records exceeded the transport limit after default JSON
  serialization. The over-limit rejection cases already passed.
- Node now counts Unicode code points with bounded string iteration for all
  seven character limits. The comparator emits compact UTF-8 JSON while
  retaining its preflight bounds, final byte check, and child timeout.
- **43/43 astronomy tests pass**, including 14 Unicode boundary cases, two
  3,500-pair adapter cases (ASCII separator expansion and Unicode escaping),
  and a compact record that still exceeds the byte limit. Existing excessive
  frame-gap, unsafe-integer, timeout, and exact missing-frame diagnostics pass.

## Fresh evidence and reproduction

Host tools: Python **3.13.14**, pytest **9.0.3**, Node **24.18.0**. Python commands
used the existing project virtual environment with `PYTHONUTF8=1` and `-B`.

```text
python -B -m pytest -q -p no:cacheprovider test/test_astronomy_timestamp.py
python -B experiments/astronomy_timestamp/run_demo.py --write-evidence
npm --prefix web ci --ignore-scripts
npm --prefix web run build
python -B tools/verify_v1_release.py
python -B tools/programme_goals.py write-handoff G8 --v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary "G8 requalified after PR #21: 43 astronomy tests pass; Unicode code-point limits and compact UTF-8 transport preserve parity and resource bounds; fresh E0085 run passes both tracks; original 2026-12-07 evidence archived unchanged."
python -B tools/programme_goals.py status
python -B tools/verify_research_programme.py --require-g11-done
```

The fresh demo returned `PASS_G8_ASTRONOMY_TIMESTAMP_DEMO`: all six verdicts,
zero Python/Node numeric delta, R2 adapter parity, negative controls, and all
four 25-word Track 2 scenarios pass. `verify_v1_release.py` returned
`PASS_V1_RELEASE_READINESS_AUDIT`, including all 20 locked production inputs.
The original result (SHA-256
`1dec290af0a29bed340c4fcb1ec7a25e03fdb4b09af8857c1b77c470a89c9398`), README,
and receipt were copied unchanged into `history/2026-12-07/` **before** the fresh
run. E0088 remains the historical programme audit, not a result for this patch.

Native `make` was unavailable. The stock workbench wrapper could not resolve
the Windows worktree Git pointer inside Linux. Mounting the common Git
directory read-only at `/repo-git`, with `GIT_DIR` set to
`/repo-git/worktrees/protocol-emulator-asic1`, `GIT_COMMON_DIR=/repo-git`, and
`GIT_WORK_TREE=/workspace`, allowed the locked
`protocol-emulator-asic-workbench:2026-07-29` image to run `make doctor`.
An initial `make check` rejected concurrent source changes; the final run passed
after source editing stopped (`build/current/runs/20261209T075009074999Z-check`).
The first release audit failed because this clean
worktree lacked `web/dist`; installing locked dependencies and building the
Atlas resolved that prerequisite, after which the full release audit passed.

These are offline software and model-simulation results. No RTL or physical
inputs changed, and no fabricated-silicon or live-observatory result is claimed.

## Lone-surrogate follow-up on base `8c7eb0e` (2026-12-09)

An adapter can parse escaped lone surrogates accepted by both text readers,
but the record handoff's strict UTF-8 encoding raised `UnicodeEncodeError`.
Four new regressions reproduced that failure before repair. The preflight
byte count and compact JSON transport now use `backslashreplace` when encoding
UTF-8: lone surrogates retain their six-byte JSON escapes while ordinary Unicode
remains compact. The final transport byte limit and child timeout remain intact.

All **47 astronomy tests pass**. Coverage includes high and low lone surrogates
in identifiers, descriptions, and nested flags; supplementary Unicode and literal
backslash sequences in the same values; parity between text, JSON-adapted, and
direct Node-record entry points; and rejection at both string and final transport
byte budgets. The fresh `run_demo.py --write-evidence` run passes both tracks with
zero numeric delta. The fresh release audit and Docker `make doctor` / `make check`
also pass. The preceding result, README, and G8 receipt were archived
unchanged under `history/2026-12-09-compact-utf8/` before generating this run.
The new handoff binds the patched sources and fresh output; its Git commit is
the base of this follow-up. The separate G10 stale-hash issue inherited from
`main` is outside this repair; no G10 or historical E0087 result was rewritten.
