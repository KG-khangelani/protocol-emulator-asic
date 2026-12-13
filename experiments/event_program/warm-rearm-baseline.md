# Warm-rearm baseline before changing silicon

`python -B -m experiments.event_program.host_restart_probe` exercises the
frozen `0x22` in Python and Node. Both tools agree bit-for-bit on four
64-edge scenarios (256 compared edges). Each scenario loads and verifies the
program exactly once. No host service leaves the engine in HALT, missing the
second event. One host write on the loader edge restarts the engine with the
resident program; the following two edges are quiet before the next event.

| Fixture | One initial load | Expected drive widths on each successful event |
|---|---:|---|
| Detector | 126 edges | Exposure 7 clocks; latch 2 clocks |
| Primary feed fixture | 118 edges | Primary marker 1 clock |

The host-induced restart resets the **execution engine**, not the program
store. This TX0 write clears `rx_valid`, changes TX0, and releases the
shared I/O bus while in loader write mode. Use it only after HALT, with a
quiescent peer and input values that cannot masquerade as an event. An
external peer's real electrical behaviour, maximum sustainable rate and
events during the service window were not tested. This is not autonomous
rearm, continuous streaming, or a pin-glitch measurement on hardware.

The same four scenarios also passed an independent cocotb oracle at the
public pins of the frozen production RTL with hash-verified SRAM models,
under Icarus 14.0 (devel) and Verilator 5.051 in the locked workbench.
The oracle checks output value/direction, program-ready and HALT on every
clock, including the loader edge. Reproduce from the repository root
inside the locked workbench, using a fresh build folder:

```sh
mkdir -p build/rearm-rtl
python -c 'from pathlib import Path; from experiments.protocol_pack.run import prepare_models; from tools.production_sram import verify; prepare_models(Path("build/rearm-rtl"), verify(Path.cwd()))'
for sim in icarus verilator; do
  make -C test GENERAL_IO=yes G2_CURRENT=yes G2_SRAM=yes SIM="$sim" \
    SRAM_MODEL_DIR="$PWD/build/rearm-rtl/models" SIM_BUILD="$PWD/build/rearm-rtl/$sim" \
    COCOTB_TEST_MODULES=test_host_restart_public \
    COCOTB_RESULTS_FILE="$PWD/build/rearm-rtl/$sim.xml" FST= COCOTB_PLUSARGS=+NO_DUMP
done
```

## First v2 comparison (post-submission)

Keep the 7-op routed control as specified in the
[v2 RFC](../../docs/research/v2-evolution-rfc.md) and add a **rearm-only**
variant before the existing rearm-plus-buffer candidate. Retain the program
and payload, wait for deassertion after each event, and re-enter the normal
wait state without a host transaction. Do not add a FIFO, a counter or a
timestamp capture in this ablation.

Replay a gap sweep for detector and sensor-sync events across the terminal
boundary, including simultaneous arm/reset, event held high, and events
during the busy period. Compare against the host-service control; report
the first lossless gap per workload, misses/duplicates, pulse widths, and
pad direction changes. Require unchanged outcomes for ordinary HALT and
external reset. Use the existing routed area/setup/hold gates before
claiming the design is an improvement. For workloads that can tolerate
host service, v2 must earn its added complexity against the resident v1
baseline, not against a full reload that v1 no longer needs for these cases.
