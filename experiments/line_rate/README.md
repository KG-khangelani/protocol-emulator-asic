# Manchester byte transmission and digital Ethernet frames

[Contract](../../docs/specs/manchester-pipeline.md) · [Measurements](../../evidence/E0095-manchester-pipeline/README.md) · [Decision](../../docs/decisions/0098-manchester-and-frame-timing.md)

Use `byte` for a new unencoded TX0 on each run. Use `frame` to replay a
specific precomputed packet each time a trigger arrives. These are
single-ended digital tests. They lack the electrical interface needed
to drive an Ethernet cable.

## Build an example

Run from the repository root with Python 3.11+ and the standard library.
Each output directory must be new.

```sh
python -B -m experiments.line_rate.build --out build/thomas-byte byte --tx0 0xa5
python -B -m experiments.line_rate.build --out build/prefix-byte byte --ethernet --tx0 0x69
python -B -m experiments.line_rate.build --out build/gpio-55 frame --strategy gpio --fill 0x55
python -B -m experiments.line_rate.build --out build/slots-69 frame --strategy rotate --fill 0x69
python -B -m experiments.line_rate.build --out build/search-55 frame --strategy search --fill 0x55
```

Each directory contains `program.asm`, `program.bin`, `program.lst`,
`program.json`, `load-plan.json`, `cost.json` and `parameters.json`.
Follow the [public loading contract](../../docs/specs/g3-program-toolchain.md).
Let the host read back every byte with the peer isolated. Stop on any
mismatch. Keep both disabled idle clocks. During execution use `rst_n=1`,
`ena=1` and `ui_in=0`.

### Dynamic byte

- Observe Manchester data on UIO 0. Feed UIO 1's driven value back to
  its own input during execution, low when released. UIO 2 stays released.
  It supplies the unused receive side of DRIVE and SAMPLE. Never drive
  against either output.
- In the default Thomas format, a one has a falling midpoint. The byte
  follows 12 low clocks and sync bits `1,0`, MSB first. With `--ethernet`
  a one has a rising midpoint. The first arbitrary octet follows seven
  `55` octets and `D5`, LSB first. Both formats take three clocks per half.
- Wait for HALT. To reuse the image, write a new byte on `uio_in` with
  `ui_in=0xe1` for one enabled clock, then give two disabled idle clocks
  with both inputs zero. Release the host pins and enable execution.
  The [bench](rate.sv) implements the feedback directly during the run.

### Complete frame

- `--fill` repeats one byte 46 times. Alternatively `--hex` accepts exactly
  46 octets. `--source` accepts six locally administered unicast address
  octets in hexadecimal. The retained campaign uses `feffffffffff`.
- `gpio` uses literals, waits and loops. `rotate` selects two eight-half-bit
  patterns from rotations of the first payload octet. `search` tries all
  ordered pairs of eight-half-bit windows appearing in the packet. Both
  slot strategies use pre-encoded TX0 and TX1. The compiler also computes
  FCS. Generate and load a new image when changing the frame. An overflow
  rejects this layout. The search prunes loop choices and can miss other
  layouts.
- Leave UIO 3 low for six enabled clocks after loading. Pulse it high for
  one clock and keep it low for 2,687 clocks. Repeat that schedule for
  the second transmission. UIO 0 drives for 2,304 clocks beginning four
  clocks after each trigger. The other pins stay released. Use 40 MHz
  for the nominal 10 Mbit/s digital waveform. No self-sensing is required.
- Keep the trigger spacing. An early pulse can be missed or cause a
  released HALT. A continuously high request waits for a return to low.
  The [boundary regression](../../test/test_line_rate.py) checks the
  two one-clock changes immediately below the working interval.

## Reproduce

```sh
python -B test/test_line_rate.py
python -B -m experiments.line_rate.run --out build/rate-model --timing evidence/E0095-manchester-pipeline/timing --compare
```

The second command regenerates byte and frame vectors and `fills.json`.
It reparses the retained timing reports. To run fresh OpenSTA on the
host, use the [pinned LibreLane image and PDK](../silicon_characterization/analyze_v010.py)
and the local Docker volume `protocol-emulator-g1-pdk-89d42ee6`. This
command creates a separate copy of the clock constraint under `build/`.

```sh
python -B -m experiments.line_rate.timing --out build/rate-sta-a
```

For the full digital run, prepare the [locked workbench and PDK
models](../resident_io/README.md#reproduce). The `--gpio-netlist` path
requires the eleven-buffer [E0092 route](../routed_pareto/REPRODUCE.md).
Run inside the workbench from the mounted repository root.

```sh
python -B -m experiments.line_rate.run --out build/rate-full \
  --pdk-root build/local-gl/pdk --timing build/rate-sta-a \
  --gpio-netlist build/routed_pareto/wide-gpio/gpio_only_5op_floor/src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v \
  --compare
```

Omit `--gpio-netlist` to skip the additional five-operation gate comparison.
Use `--timing evidence/E0095-manchester-pipeline/timing` to substitute the
retained reports, or omit `--timing` to skip timing entirely. `--compare`
checks the tiers requested. The delayed-feedback proof must fail at
step 27. Each positive proof must pass through its final bound. The
full reports, vectors and proof traces remain under the fresh output
directory.
