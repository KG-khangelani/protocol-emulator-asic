# Fluency checkpoints

These are learning gates, not exams. A gap means we need another explanation or
experiment before relying on the concept in a design decision.

Run `.\tools\workbench.ps1 LearnStatus` for the current technical and fluency
gates, the individual criteria, and the next small exercise. The underlying
[`progress.json`](progress.json) uses three deliberately conservative levels:

- `NOT_DEMONSTRATED`: the repository contains no owner demonstration yet;
- `DEMONSTRATED_WITH_SUPPORT`: the owner explained the idea in their own words
  with prompts or follow-up questions; and
- `INDEPENDENT`: the owner can reconstruct, operate and defend it without the
  answer being supplied.

Green automation never changes these levels. A milestone fluency `PASS` needs
every listed criterion at its required level and a reviewed human checkpoint.
Because this is a public repository, the record keeps only criterion outcomes
and evidence references—not conversation transcripts or personal details.

| Milestone | Technical gate | Fluency gate | State |
|---|---|---|---|
| M0 — Toolchain | GPIO baseline passes the qualified physical flow twice | Trace RTL to GDS; distinguish simulation, synthesis, timing, precheck and gate-level evidence | Technical PASS; teach-back pending |
| M1 — Sequencer | SET/WAIT/HALT semantics, tests and formal properties pass | Predict state-machine timing and interpret a counterexample | Not started |
| M2 — UART | Independent TX/RX waveform tests pass | Explain baud timing, asynchronous sampling and phase error | Not started |
| M3 — SPI/I2C | Shared core passes direction, stretching and contention cases | Explain clock modes, open-drain signalling and synchronizer latency | Not started |
| M4 — Compiler | Temporal IR lowers deterministically with diagnostics | Explain the software/hardware timing contract | Not started |
| M5 — Release | Reproducible submission candidate passes release gates | Independently run, inspect and defend the evidence bundle | Not started |

## Earlier-chip defense walkthrough (`od128-sram-v1`)

For a focused ~2-hour walkthrough covering the earlier `v0.1.0` SRAM chip (0x22; the entry is now 0x24) — RTL modules, synchronous SRAM prefetch/`word_zero`/`word_valid`, UART/I²C edge traces, powered cold-load (`E7 -> 67 -> 00`), physical closure (`D42`–`D48`), and judge Q&A — see [`od128-sram-defense.md`](od128-sram-defense.md). Using that guide does not auto-promote any fluency level in [`progress.json`](progress.json).

## M0 teach-back prompts

Run `.\tools\workbench.ps1 LearnM0` for the evidence-backed guided tour before
answering these. The command can verify that its source records agree; only the
owner's explanations and follow-up reasoning can satisfy this learning gate.

Start with two small steps rather than answering everything at once:

1. Complete: “Generic synthesis establishes ____. It cannot establish ____.
   E0010 adds ____.”
2. Run `.\tools\workbench.ps1 LearnWaveform`, choose one printed row, and explain
   which control inputs were sampled and why the output changed or held.

We will refine an incomplete answer together. The remaining prompts deepen the
same model; they are not assumed knowledge.

- Point to the line of RTL that creates clocked state.
- Explain reset priority using the waveform and specification table.
- Name one behaviour covered by the cocotb oracle and one behaviour it cannot
  establish.
- Explain why a positive setup slack is meaningful only with its clock target,
  timing corner and physical netlist.
- Explain why a GDS file can exist even when gate-level simulation fails.
- Identify the exact source commit and tool versions behind a physical result.
- Distinguish an assertion, an assumption, a cover witness, and a
  counterexample using the M0 formal files.
