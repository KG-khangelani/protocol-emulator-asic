# Replaying the seven-operation serial comparison

[G44 contract](../../docs/specs/seven-serial.md) ·
[E0116 measurements](../../evidence/E0116-seven-serial/README.md) ·
[D118 decision](../../docs/decisions/0118-separate-uart-wire-and-capture.md)

## Offline checks

From the repository root, use Python 3.11 or newer. These commands
read the retained public samples, with no simulator or PDK required.

~~~sh
python -B -m experiments.seven_serial.run
python -B test/test_seven_serial.py -v
~~~

The first command regenerates the programs and stimulus, checks the
production inputs and experimental engine, validates simulator receipts,
and applies the public oracles to the retained trace. It reconstructs
`result.json` and demands byte equality. This can take several seconds.
The second command adds independent chip-model checks and injected
evidence errors. Both commands are read-only.

## Run the hardware simulations

Use the [locked workbench and cell files](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild).
Use a fresh output directory for each command. A full rebuild of the
experimental route is only needed if its original netlist is unavailable.
The matching [E0096](../../evidence/E0096-repaired-routes/README.md)
entry is `seven-triple`. The SHA-256 of its functional netlist must be
`f09b49289796e8f03c799a00d0c6a34ec4e2958ea1ea3f1fbc7b08d1fe8f501a`.

~~~sh
nl=build/routed_pareto/rebalance-seven-d/minimal_complete_7op
nl="$nl/src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v"
docker run --rm --init --network none --cpus=3 --memory=3g \
  --user "$(id -u):$(id -g)" --env HOME=/tmp \
  --mount "type=bind,source=$PWD,target=/workspace" --workdir /workspace \
  protocol-emulator-asic-workbench:2026-07-29 \
  python -Bu -m experiments.seven_serial.hdl --out build/seven_serial_replay \
  --pdk-root build/local-gl/pdk --netlist "$nl"
python -B -m experiments.seven_serial.run --capture build/seven_serial_replay \
  --out build/seven_serial_compact --compare
~~~

The first command builds the E0072 engine from the unchanged generator,
compiles both RTL simulators and the Icarus gate replay, and runs all
three. It also runs the short-period Verilator pair sweeps. The second
command checks the build and run records and all the generated output
files. It retains a single copy of the identical public samples and
checks the new result against E0116. The failed first sweep is copied
from its historical record, separate from the new simulation. These
functional gate runs have no annotated delay.

## What each file does

- [firmware.py](firmware.py) reads the original SPI sources and E0072 TX
  string, assembles the UART replacements, and builds the decoder controls.
  The UART images use 40 words to keep the normal terminal status `0xa7`.
  Their full terminal PC is 39.
- [cases.py](cases.py) builds each public loader sequence and the quarter
  ticks for SPI responses and UART input. Every trial begins from reset.
- [serial.sv](serial.sv) connects only the eight Tiny Tapeout ports. The
  48-bit stimulus contains control, UI and four successive UIO samples
  per cycle. The control bits select reset deassertion, enable and runtime
  readback. The 20 ns cycle includes time for all readback selectors.
  For loader writes the bench stores zero in place of the value behind
  the disabled UIO driver. It checks direction on every loader operation.
- [judge.py](judge.py) reads seven bytes per edge in the order status,
  UIO output, UIO direction, raw receive register, valid, full PC and
  the dedicated output before changing selectors. During loader steps
  the three extra runtime fields are zero. The original SPI record
  hashes also cover RUN versus WAIT. UART checks use the original
  [frame functions](../../tools/uart_rx_oracle.py) and
  [bounded host](../../tools/uart_rx_host_service.py). Two pure transmit
  functions are extracted from the original tests so an offline replay
  needs no cocotb installation.
- [timing.py](timing.py) expands the finite loops of these UART images
  directly from the 32-bit words. It labels transmitted coordinates,
  checks the sample selected in each received bit, and compares the
  public event edges with the reference. It makes no statement about
  other programs.
- [run.py](run.py) exposes `replay_audit(folder)` for a caller that
  needs the reconstructed dictionary. The checked-in capture supports
  rejudging the common tests. Separate Verilator sweeps check pairs
  inside the bench and retain only their completion receipts.
