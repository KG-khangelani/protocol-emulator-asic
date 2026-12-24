# Reproduce the four-class SPI target

[G24 contract](../../docs/specs/four-operations.md) ·
[E0097 measurements](../../evidence/E0097-four-opcode-controller/README.md) ·
[Generator](programs.py) · [Runner](run.py)

The 114-word target exchanges two independent bytes using `SET`,
`WAIT_PIN`, `SHIFT_STEP` and `HALT`. This is the minimum number of
[v1 classes](../../docs/specs/od128-isa-reference-v1.json) for this
held-data workload. Use [G26](../subset_frontier/README.md) to classify
all subsets, [G27](../spi_aperture/README.md) for late MOSI,
[G29](../spi_profiles/README.md) for smaller programs and
[G31](../spi_deadline/README.md) for the tightest release deadline at K = 29.

## Shared replay setup

Run from the repository root with Python 3.11 or newer. Every runner
needs a new output directory beneath `build/`. Substitute a fresh name
if the recorded run is present. The model tier uses the standard library,
checks the [production profile](../../tools/production-profile.json),
assembles the programs and generates public vectors. Each runner writes
`result.json`. The `--compare` flag checks the fields from the requested
tier against the archived record. Later experiments also read earlier
records directly from `evidence/`.

```sh
python -B test/test_four_op.py
python -B -m experiments.four_op.run --out build/four-model --compare
```

For the full digital tier, use the [locked workbench](../../tools/workbench)
at the mounted repository root. Keep the [E0047 archive](../../evidence/E0047-g4-submission-candidate/ci-43543626249/14094673928.zip)
in place. Fetch the three checked cell models once if missing.

```sh
python -B evidence/E0049-review-council/panel-c/fetch_pdk_models.py --out build/local-gl/pdk/ihp-sg13cmos5l/libs.ref
python -B -m experiments.four_op.run --out build/four-full --pdk-root build/local-gl/pdk --compare
```

The five runs used Icarus 14.0 devel, Verilator 5.051 devel, Yosys
0.67+111, SBY v0.67-4-gfea6e46, Bitwuzla 0.9.1 and BTORMC 3.2.4.
Exact version strings and model hashes are in `digital.build`.
The [public bench](../resident_io/pins.sv) checks status, values and
output enables on each vector against production RTL in both simulators
and the submitted functional gates in Icarus. These runs include the
loader, SRAM and synchronizers. Engine proofs assume correct ROM fetch,
reset, continuous enable and synchronized input samples. No gate delays,
pad feedback, physical clock margin or silicon measurements enter the tests.

## Shared digital fixture

1. Follow the emitted [load plan](../../docs/specs/g3-program-toolchain.md)
   for interface `0x22`. Isolate peer drivers, read back the code, commit
   its length, set the payloads and flush for two disabled clocks with
   `uio_in=0x04`. TX0 holds the reply. Enable execution with the loader
   off and allow five idle ticks. DONE and STALL drive low on UIO4 and 5.
2. Drive SCK, MOSI and active-low CS on UIO0, 1 and 2. Keep unused input
   bits zero. Select with SCK low. Transfer eight bits MSB first with
   each low and high half independently 15 or 16 ticks. G24 and G26
   hold MOSI across both halves. Later guides use K for the first
   reliable raw MOSI tick in each bit, counting from zero at its low edge.
3. Count public ticks from selection. MISO on UIO3 updates four ticks
   after each low half begins. Let E be the sum of all 16 widths.
   MISO releases at E+4. Keep CS low and SCK low for a 16-tick trailer
   beginning at E, then deselect for ten ticks. DONE rises at E+19
   and HALT follows at E+20. **Require both before consuming RX.**
   Read validity on `ui_in=0x63` and the byte on `0x62`. A late cut
   can leave a valid byte from an interrupted request.
4. To interrupt, cut after five or more selected ticks through the start
   of the trailer. Raise CS with SCK parked at its previous level for
   four ticks, then idle for four and retry without a host write.
   Release takes at most six public clocks. After HALT, a TX0 write
   on `ui_in=0xe1` followed by the two disabled flushes and idle
   sequence restarts the same image.

Stationary counts refer to consecutive synchronized samples of unchanged
SCK while selected. Add two clocks for the public bound.
G24 requires MISO release by 20 stationary samples or four high CS
samples, plus HALT by 93 stationary samples.

## Inspect G24

Open `firmware/spi/` in the run directory. The timed CS wait skips
cleanup on a normal bit. A timeout jump clears a partial shift on abort.
The [census](subset.py) and [proofs](proof.py) establish four disjoint
requirements. The relaxed restrictions must fail in `digital.expected_failures`.
The isolated four-class decoder also has a projection proof and a
control that admits a burst alias.

Verilator sweeps 65,536 byte pairs and 65,536 width schedules separately.
The 280-step symbolic check combines both dimensions. Stream and
arbitrary-pin recovery use induction with separate bounded covers.
Inverting the first eight MOSI ticks of every bit turns `A5` into
`5A` on this SPI image because it receives at low age 2. The
[workloads](workloads.py) also exercise detector, feed and UART images.
The UART transmitter uses a held-high input on pin 1 as a delay source.
A one-tick low pulse can shorten a frame even when the error is flagged.
