# Reproduce the compact B1 I²C transfer

[Contract](../../docs/specs/compact-i2c.md) ·
[Evidence](../../evidence/E0129-compact-i2c/README.md) ·
[Decision](../../docs/decisions/0131-compact-i2c.md)

## Load and run

Use the [B1 assembler](../timed_rows/assembler.py) on
[combined.asm](combined.asm). Run these commands from the repository
root with Python 3.11 or newer.

```sh
python -B -m experiments.timed_rows.assembler experiments/compact_i2c/combined.asm --out build/compact_i2c_image
python -B test/test_compact_i2c.py Program -v
```

TX0 is twice the ordinary 7-bit address. TX1 is the byte to write.
Set the two `.data` declarations or supply equivalent loader writes
and readback expectations. Address and payload changes preserve all
128 instruction words. Device ID must be `0xb1`. Follow the
[G2 isolation rules](../../docs/specs/p-i2c-controller-100k.md)
through both reset and warm programming. Use `--all-bytes` on an
image patch. [cases.py](cases.py) gives complete loader transactions,
including a change from a previous successful receive without reset.

The controller uses UIO0 for SCL and UIO1 for SDA. Resolve both with
ideal pull-ups and feed the resolved levels back to the controller.
The program uses its own synchronized SCL to distinguish a low hold
from a high hold. It requires actual digital bus feedback. The contract
assumes uninterrupted execution and the specified two-register input
latency. Read the byte and valid flag through selectors 0x62 and 0x63.
Accept a reply only on the OK marker at HALT after a checked transaction.
A completed byte can precede a later TIMEOUT.

## Replay

```sh
python -B -m experiments.compact_i2c.run
python -B test/test_compact_i2c.py -v
```

These use the standard library. [certificate.py](certificate.py)
walks raw row encodings and independently enumerates the receipt of
every possible byte. [replay.py](replay.py) checks the common XZ
stream, reapplies the G2 oracle and compares the accepted transfer
histories with [G55](../rows_i2c/README.md). Each JSON line holds
the case name, instruction hash, TX0, TX1 and observations in
`cases.FIELDS` order. To inspect one warm interrupted read, use the
following code in a Python session.

```python
from experiments.compact_i2c import cases, replay, run
lines = run.rows.seven.unpack(run.EVIDENCE).splitlines()
for case, line in zip(cases.cases(), lines, strict=True):
    if case.name == "partial-3":
        trace, report, hidden = replay.measured(case, line)
        print(report["outcome"], trace[-1], hidden)
```

The event fixture reads full PC when a public change or target event
wakes it. Ordinary status exposes only five PC bits. The host projection
permits eight named PC-only changes invisible at this boundary.
[selectors.py](selectors.py) separately replays eight transactions
through the [public bench](../dense_store/public.sv). It compares
the complete PC, initialized count, sticky error, RX and valid on
**every** edge. A negative vector changes only a hidden PC bit.

## Hardware reproduction

Use the [locked workbench and PDK](../routed_pareto/REPRODUCE.md#prepare-a-full-rebuild).
Inside `protocol-emulator-asic-workbench:2026-07-29` with networking
disabled, use fresh output directories. The RTL run uses up to three
CPUs and 3 GiB. Each gate job uses one CPU and 2 GiB. Both gate tests
check the selected [E0126](../../evidence/E0126-rows-route/result.json)
functional netlist, the cell libraries and pinned SRAM models.

```sh
nl=build/routed_pareto/rows-a/b1/src/runs/routed/final/nl
nl=$nl/tt_um_khangelani_protocol_emulator.nl.v
hash=625de628c906bf160ea3138e975016adcaa5a37a8e47be0f629565f8f01aa91b
python -Bu -m experiments.compact_i2c.simulate --out build/compact_i2c_rtl
python -Bu -m experiments.compact_i2c.simulate --out build/compact_i2c_gates \
  --pdk-root build/local-gl/pdk --netlist "$nl" --qualified "$hash"
python -Bu -m experiments.compact_i2c.selectors --out build/compact_i2c_selectors \
  --pdk-root build/local-gl/pdk --netlist "$nl" --qualified "$hash"
python -Bu -m experiments.compact_i2c.run --simulation build/compact_i2c_rtl \
  --selectors build/compact_i2c_selectors --gates build/compact_i2c_gates --out build/compact_i2c_record
```

For a shorter diagnostic simulation, add `--smoke --only icarus`
to the first command. Packaging requires the complete matrix.
For an RTL-only report, omit the gate simulation and all three
gate arguments to the selector test, then omit `--gates` when
packaging. Functional gates use no annotated delays.
