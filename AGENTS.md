# Protocol Emulator ASIC — agent instructions

Research question: **What is the smallest computational substrate that can
efficiently express useful digital communication protocols under hard temporal constraints?**

Hard deadline: **18 January 2027**. Work toward an open-source, reprogrammable
ASIC for Jane Street's competition. UART, SPI and I2C were the starting protocols. The
entry, interface 0x24, also runs the two stretch goals, USB low-speed and 10 Mbit/s Ethernet
frames, in simulation. The temporal VM is a hypothesis.

## Start every session

1. Read `docs/state.md` and the requirement check in `docs/submission.md`, then the open tasks in
   `docs/backlog.md`. `docs/goals.md` holds the goals of the earlier chips.
2. Read the relevant specification under `docs/specs/` before changing RTL.
3. Inspect `git status`; preserve unrelated work.
4. Run `make doctor` and the checks needed for the change.

## Work loop

Formalize → execute → attempt to falsify → measure → record → converge.
Keep verified facts, hypotheses, decisions, results, open questions and rejected
approaches distinct. Link architectural claims to inspectable evidence.
AI-generated explanations are not proofs. Failed or unavailable tools are not passes.

## Commands

- `make setup`: install Python verification dependencies into `.venv`.
- `make doctor`: report tools without installing anything.
- `make check`: the chip files equal their sources, and the metadata, source list, clocks and workflow filters fit
  together. No simulator.
- `make test`: the 514 tests of the 0x24 chip. Needs Verilator, and a network on the first run for the
  designs of others that judge it.
- `make formal`: its 15 proofs. Needs SymbiYosys and Bitwuzla.
- `make synth`: generic Yosys sanity synthesis; NOT IHP area or timing evidence.
- `make lint`, `make test-verilator`, `make evidence`, `make programs`, `make program-test`: for 0x22 only,
  in the copy made by `tools/use_0x22.py`.
- `.github/workflows/gds.yaml`: official CMOS5L hardening, precheck and gate-level test.

## Implementation constraints

- `src/`, `info.yaml`, `docs/info.md` and `librelane_plugin_two_channel/` are the **0x24** chip (D136).
  Edit it in `experiments/two_channel/`, then run `python -m experiments.two_channel.flow.official`.
  `make check`, `make test` and `make formal` check it. The earlier 0x22 chip is locked in
  `reference/0x22`; its checks run in the copy made by `tools/use_0x22.py`. The
  qualification rules below apply to 0x22.
- Preserve the official Tiny Tapeout interface and `src/config.json` unless a
  documented, evidence-backed change is needed. `info.yaml` targets **8x4**
  under D33. D48 adopts the exact E0045-qualified SRAM production files after
  combined regression and fresh physical acceptance. `tools/production-profile.json`
  binds all twenty physical inputs and supporting evidence; changed files require
  explicit requalification. D35/E0031 and D34 remain the separate compact10
  experimental qualification. Historical M0 results and their lock entry retain
  the original **6x4** conditions.
- M0 is a deterministic GPIO counter, not a protocol VM. Close the physical-flow
  gate before broadening the architecture; draft M1 semantics separately.
- Use synthesizable Verilog, explicit widths, nonblocking clocked assignments,
  and `default_nettype none`. No inferred latches or internally generated clocks.
- Define reset, enable, latency, pin direction and timing at the specification level.
- Test observable behavior against independent expectations; retain failing seeds.
- Synchronizers, open-drain behavior, contention and bounded external waits must
  be specified before protocol input/output is implemented.
- A 50 MHz clock constraint is a target, not a demonstrated maximum frequency.
- Never mark M0 complete without GDS, timing/area, precheck and clean rerun evidence.
- Keep generated bulk output under ignored `build/` or `runs/`; retain curated,
  small evidence under `evidence/`. Do not commit credentials or PDK bulk data.

## Finish a task

Update `docs/state.md` and the relevant backlog row. Record meaningful decisions
in `docs/decisions/`, experiments in `evidence/`, and affected claims in the
research ledger. Report exactly what ran, what failed or was blocked, and the
next executable action. Commit cohesive changes when requested or part of setup.
Do not rewrite historical failed evidence to make a result look successful.
