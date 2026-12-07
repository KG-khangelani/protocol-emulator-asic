# Monitor the ASIC pipeline

One push to main starts one TeamCity run. Open its graph to see seven named jobs. Select a job for its tests, log, agent and artifacts. TeamCity may display two additional batch builds under the firmware tests. Independent jobs can queue behind each other when only one compatible agent is online.

```mermaid
flowchart LR
    F["Test firmware and protocol models"] --> P["Package firmware examples"]
    S["Verify frozen SRAM inputs"] -->|"production.json"| P
    S -->|"production.json"| R["Verify programmability research programme (G7-G11)"]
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
| Verify programmability research programme (G7-G11) | A `G7`–`G11` DAG/handoff integrity check, cross-platform LF SHA-256 audit, Python↔Node.js R3/ISA check, or programme pytest suite failed. | Named `G7`–`G11` pytest tests (63 cases) and `research-programme.json` |

A failed prerequisite stops its dependent job. Reuse is enabled for eligible jobs. The two SPI ranking tests previously appeared only in a script log and now appear in the Tests tab. This pipeline performs software and retained-evidence checks. The separate GitHub `event-program` workflow runs the public-pin simulations.

The repository [YAML](../.teamcity.yml) describes the graph. This TeamCity installation also keeps a saved pipeline definition. When changing the graph, synchronize that definition and confirm TeamCity finished reloading it **before** pushing the revision that should exercise it. For an end-to-end check, compare the run's VCS revision with Git, inspect each job outcome, and compare the standalone SRAM report with the copy inside the firmware archive.
