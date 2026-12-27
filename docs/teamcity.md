# Monitor the ASIC pipeline

> These jobs check the earlier 0x22 chip. [`teamcity-python.sh`](../tools/ci/teamcity-python.sh), which every job
> runs first, puts it back in the job's checkout. The entry, 0x24, is checked on GitHub by `checks` and `gds`.

One push to main starts one TeamCity run. Open its graph to see twelve named, independently reusable jobs (`allow-reuse: true`). Select a job for its tests, log, agent and artifacts. TeamCity may display two additional batch builds under the firmware tests. Independent jobs can queue behind each other when only one compatible agent is online.

G10 and G11 check each transferred receipt against the SHA-256 published by its successful dependency through a [TeamCity job parameter](https://www.jetbrains.com/help/teamcity/pipelines-yaml-syntax.html). Missing or mismatched values fail the job. Rerun producers if a reused build predates this parameter. This trusts TeamCity, the producer code and its agent. A downloaded receipt alone cannot establish provenance.

```mermaid
flowchart LR
    F["Test firmware and protocol models"] --> P["Package firmware examples"]
    S["Verify frozen SRAM inputs"] -->|"production.json"| P
    S -->|"production.json"| G7["Verify G7 capability inventory"]
    G7 -->|"g7-inventory.json"| G10["Verify G10 scientific workloads and R5 RFC"]
    G8["Verify G8 astronomy timestamp verifier"] -->|"g8-astronomy.json"| G10
    G9["Verify G9 comparative study and ISA spec"] -->|"g9-comparative.json"| G10
    G10 -->|"g10-workloads.json"| G11["Verify G11 programme report and rollup"]
    S -->|"production.json"| G11
    S -->|"production.json"| DV["Verify DV mutation matrix and coverage audits (E0089-E0090)"]
    E["Test event compiler"] --> B["Package event programs"]
    X["Reproduce SPI timing experiment"]
```

| Job | What a failure means | What it publishes |
| --- | --- | --- |
| Test firmware and protocol models | A firmware tool, model or protocol test failed. Open the failed batch. | Named Python tests, with two batches when TeamCity has suitable test history |
| Verify frozen SRAM inputs | A qualification check failed or the checkout differs from the locked production profile. | Named tests and `production.json`, shared with the firmware packaging job |
| Package firmware examples | The SRAM report was unavailable, a firmware example differed from its reviewed bytes, or packaging failed. | `firmware-checks.tar.gz`, including the upstream report and assembled examples |
| Test event compiler | A program encoding, pin ownership, capacity or load-plan check failed. | Named compiler tests |
| Package event programs | Compiling or packaging the detector or feed fixture failed. | `event-programs.tar.gz`, including both loadable images |
| Reproduce SPI timing experiment | A ranking test failed or the regenerated report differed from the retained result. | Named ranking tests and `spi-selection.json` |
| Verify G7 capability inventory | `v1.0.0` inventory audit, release tag check, or `E0084` handoff failed. | Named `G7` pytest tests (8 cases) and `g7-inventory.json` (shared with `G10`) |
| Verify G8 astronomy timestamp verifier | `astro-ts-v1` R2/R3 dual-reader check, Track 2 witness, or `E0085` handoff failed. | Named `G8` pytest tests (22 cases) and `g8-astronomy.json` (shared with `G10`) |
| Verify G9 comparative study and ISA spec | Sail ISA conformance (`od128-isa-reference-v1.json`) or `E0086` handoff failed. | Named `G9` pytest tests (7 cases) and `g9-comparative.json` (shared with `G10`) |
| Verify G10 scientific workloads and R5 RFC | Stage C workload adapter check, R5 RFC check, or `E0087` handoff failed. | Named `G10` pytest tests (9 cases) and `g10-workloads.json` (shared with `G11`) |
| Verify G11 programme report and rollup | Programme DAG/tamper control, rollup audit, or `E0088` handoff failed. | Named DAG/`G11` pytest tests (17 cases) and `research-programme.json` (shared & published) |
| Verify DV mutation matrix and coverage audits (E0089-E0090) | `E0089` RTL mutation hook/audit check or `E0090` 282,271-edge bus-fuzzer/covergroup host replay failed. | Named DV pytest tests (15 cases) and `dv-signoff.json` (shared & published) |

All five programme jobs reuse the same generic helpers ([`tools/ci/teamcity-pytest.sh`](../tools/ci/teamcity-pytest.sh) taking suite paths as `"$@"` and [`tools/ci/teamcity-goal.sh`](../tools/ci/teamcity-goal.sh) / [`tools/ci/run_goal_ci.py`](../tools/ci/run_goal_ci.py) reading [`docs/programme/goal-graph.json`](programme/goal-graph.json) dynamically), so future goals (`G12+` / `v2`) plug directly into `.teamcity.yml` without modifying the CI scripts.

A failed prerequisite stops its dependent job. Reuse is enabled for eligible jobs. The two SPI ranking tests previously appeared only in a script log and now appear in the Tests tab. This pipeline performs software and retained-evidence checks. The separate GitHub `event-program` workflow runs the public-pin simulations.

The repository [YAML](../.teamcity.yml) describes the graph. This TeamCity installation also keeps a saved pipeline definition. When changing the graph, synchronize that definition and confirm TeamCity finished reloading it **before** pushing the revision that should exercise it. For an end-to-end check, compare the run's VCS revision with Git, inspect each job outcome, and compare the standalone SRAM report with the copy inside the firmware archive.
