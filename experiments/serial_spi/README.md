# Select an SPI reply with a serial decision

[G32 contract](../../docs/specs/serial-spi.md) ·
[Measurements](../../evidence/E0104-serial-spi/README.md) ·
[Compiler](firmware.py) · [Public tests](workloads.py) · [Proof](proof.py)

One load turns each accepted serial symbol into a choice of two SPI
replies. The default rule selects TX0 for an even number of ones across
nine bits and TX1 for odd. Its two service paths have separate retry
addresses, so the program counter preserves the decision through an
interruption. A successful exchange returns to serial listening without
a reset or host write. There is one pending choice and no queue. Do not
send another symbol during SPI service.

## Build an image

Run from the repository root with Python 3.11 or newer. Choose fresh
output paths. The second example recognizes printable seven-bit ASCII
codes carried in an eight-bit symbol.

```sh
python -B -m experiments.serial_spi.firmware --period 16 --yes 0xa5 --no 0x3c --out build/bridge-parity
python -B -c "import json; print(json.dumps([int(32 <= x <= 126) for x in range(256)]))" > build/printable.json
python -B -m experiments.serial_spi.firmware --table build/printable.json --yes 0x96 --no 0x69 --out build/bridge-text
```

A table is a JSON array of 2, 4, …, 512 binary integers indexed by
the unsigned symbol. One selects `--yes` and zero selects `--no`.
An even period from 8 to 65,536 sets the serial cell duration in core
ticks. Changing the rule or period requires reassembly. Each emitted
decision leaf adds 36 words to the [serial layout](../resident_io/serial.py).
The compiler rejects overflow. The parity image takes 126 words and
1,050 load edges. The printable image takes 128 words and 1,066 edges.

Each directory contains assembly, a little-endian binary, listing,
program JSON, parameters, cost and `load-plan.json`. Follow the
[public loader protocol](../../docs/specs/g3-program-toolchain.md).
Isolate peer drivers during loading, check every readback byte, commit
the length and set both payloads. Apply both disabled idle flush clocks
with UIO input `0x84`. Keep execution enabled and the loader off.

## Run one service

| UIO | Direction during service | Meaning |
|---|---|---|
| 7 | In | Serial line, idle high |
| 0, 1, 2 | In | SCK, MOSI, active-low CS |
| 3 | Out while driven | MISO, MSB first |
| 4 | Out while asserted | READY, retained across legal retries |
| 5 | Out for one tick | DONE, consume this request |
| 6 | Out on error | Framing, missing select or clock error |

These are **raw public ticks** for the default image, including the
two input stages. Use zero-based indices.

1. Allow at least six idle clocks. Send a low start cell, nine data
   cells LSB first and a high stop cell, each 16 clocks. The first low
   is tick 0. Center checks occur at 8, 24, …, 168. Keep CS high through
   the additional check at 169. READY begins at 172.
2. Keep the serial line high. Wait six more clocks after the complete
   serial frame, then select at 182 with SCK low. Each of eight SPI
   bits has independent low and high intervals of 15 or 16 clocks.
   Send MOSI MSB first. Holding each bit across both halves suffices.
   The receiver observes it at high age 2.
3. Let E be the sum of those 16 intervals, measured from selection.
   Hold SCK low with CS asserted for a 16-tick trailer, then deselect.
   MISO is driven from 4 through E+3 inclusive. Each reply bit begins
   four ticks after its low half starts. READY gives way to DONE at
   E+19. All outputs release at E+20.
4. Read RX on runtime selector `ui_in=0x62` at DONE. Selector `0x63`
   reports validity. A late interruption can set valid and a later
   bad frame can leave stale data. **Require DONE for this transaction.**
   Keep the serial line idle for at least eight more clocks after DONE.

For an interruption, cut after at least five selected ticks and no
later than the start of the trailer. Raise CS while parking SCK at its
previous level for four ticks, then hold SCK low with CS high for four
more. Select again with a fresh request. MISO releases within six pin
clocks and READY preserves the serial choice. A selected stall raises
ERROR with MISO released. Return CS and the serial line to idle for
recovery. A low serial line at a return guard can halt the engine.

## Replay the evidence

The focused regressions and model tier use the Python standard library.
The runner writes firmware, public vectors, edge indexes and a result
under a new directory in `build/`. The comparison checks the tiers run.

```sh
python -B test/test_serial_spi.py
python -B -m experiments.serial_spi.run --out build/serial-spi-model --compare
```

For the full replay, use the [locked workbench and checked PDK
models](../resident_io/README.md#reproduce) with the repository mounted
at its root. The runner also needs the E0047 production archive and the
local `seven-triple` netlist whose digest is recorded in
[E0096](../../evidence/E0096-repaired-routes/result.json). Supply both
digital arguments together. The [runner](run.py) checks the netlist
before and after compilation.

```sh
python -B -m experiments.serial_spi.run \
  --out build/serial-spi-digital \
  --pdk-root build/local-gl/pdk \
  --seven-netlist build/routed_pareto/rebalance-seven-d/minimal_complete_7op/src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v \
  --compare
```

The continuous, retry and negative traces run on Icarus and Verilator
RTL, the submitted functional netlist and the repaired seven-class
functional netlist. They include 1,024 consecutive parity services,
256 printable-rule symbols and 504 abort positions across the two
decisions. The parity run uses two runtime reads per completed service
and no host writes after loading. Gate replay has no delay annotation.

## What the proofs and controls establish

The [monitor](bridge.sv) uses the production engine with one reset,
continuous enable, correct ROM fetch and already synchronized inputs.
The stream proof uses the real receive register and runtime selector.
TX0 and TX1 are independent arbitrary bytes held constant throughout.
The loader, SRAM and physical timing are outside this induction.

- The stream induction covers the 126-word parity image at period 16.
  It admits arbitrary symbols, every width choice, arbitrary MOSI
  outside the chosen samples and any number of legal interruptions.
  A new serial start may occur after just ten high-CS ticks following
  the trailer, or later. The peer may remain idle or retry indefinitely.
  Completion is conditional on supplying an uninterrupted exchange.
- A separate arbitrary-pin induction checks no fault, pin ownership
  and MISO release by four high CS samples or 20 stationary selected
  SCK samples. It does not require HALT on a persistent stall. The
  error handler can wait for deselection. Every auxiliary relationship
  to internal state is asserted and proved.
- Directed covers exercise two interruptions including a cut on the
  last sample, a fresh successful request and then the opposite serial
  decision. Other covers approach both release limits. The mutation
  changes the true path's DRIVE at word 85 to TX1. A wrong MISO value
  must fail at step 193 without the auxiliary invariants.
- Public controls swap payloads, move selection across the post-stop
  check, omit edges and start another symbol too early. An original
  80-tick select timeout expired during a 434-tick stop cell. Reassembly
  now uses `max(80, period//2 + 16)`. The focused tests additionally
  hold the serial input low for 66,000 clocks and check recovery after
  a single framing-error pulse.

Only the default parity image has the two induction results. The
alternative rules and periods have the specific simulation checks
described above. This is sequential digital service with a common
sampling clock. Analog margins and live peripheral operation remain
unmeasured.
