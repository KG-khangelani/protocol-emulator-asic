# Interrupt an SPI transfer and try a different byte

Run the ZIP directly with Python 3.11 or later. No install, network,
repository or board is needed. Work from the directory containing the ZIP.
Use a new output folder for each example.

```sh
python -I -B spi-window.zip --self-test
python -I -B spi-window.zip --out first-try
python -I -B spi-window.zip --compare-retry fault-traces
python -I -B spi-window.zip --widths 15 23 --cut 5 --request 0x96 --reply 0x42
python -I -B spi-window.zip --widths 15 16 16 15 15 16 15 15 16 16 15 15 16 15 16 15 --json
```

The default case loads a 127-word production program once. It interrupts
request `0x96` at tick 296, just as the last falling clock edge was due.
The new request `0x69` must replace the old byte in RX. Read DONE and HALT
together before trusting RX. The reply on MISO should be `0xA5`. The
program uses four instruction classes and releases MISO on the fifth
public sample of this interruption.

## Inspect the experimental failure

`--compare-retry fault-traces` decodes a fixed pair of E0112 public
captures that matched the experimental RTL and functional gates. Open
`legacy.vcd` and `wide.vcd` on a common axis. Both start eight clocks
before CS rises in place of the last fall, at the end of a 66-tick
half-period. At 160 ns the requester interrupts `0x69`. Both release
MISO on sample five. The original program asserts DONE and halts before
the retry starts at 320 ns. The replacement stays ready.

The penultimate status read returns `0x69` on the old image and the new
request `0x96` on the repair. Both valid flags read one. See
`comparison.json` for the decoded clock offsets. The time labels use
the 20 ns digital stimulus period. This fixed comparison contains only
public traces and no experimental firmware.

## Choose your own clock

`--widths` accepts one repeated width, a repeated low/high pair, or all
sixteen integers in transmission order. Each bit starts low. One tick
is one rising edge of the engine clock. Each width can vary independently.
The caller knows the permitted interval before loading the program.
No instruction receives a schedule.

| Profile | Half widths in ticks | Words | MISO timing |
|---|---|---:|---|
| `exact` | 15–16 | 114 | Update and final release at +4 |
| `compact` | 15–21 | 115 | Sample at the requester, final release +3 to +5 |
| `four` | 15–22 | 127 | Sample at the requester, final release +3 to +7 |
| `adaptive` | 15–23 | 127 | Sample at the requester, final release +3 to +5 |

The default `--profile auto` uses `exact` through 16, `four` through 22
and `adaptive` through 23. Ask for `--profile compact` to leave 13 words
free with widths up to 21. With an explicit profile and no widths the
example alternates its minimum and maximum. Out-of-range inputs fail.

`--request` and `--reply` accept decimal or hexadecimal bytes. The first
attempt sends the complement of the request. Use `--cut 0` to send only
the request, or cut after any number of ticks from five through the sum
of the widths. The default cuts at that sum. CS rises for eight ticks.
SCK holds the preceding level for four of them and then idles low.
The retry uses the same widths. There is no reload.

## Inspect a run

- Open `spi.vcd` in a waveform viewer. The first five clocks after
  loading are idle. Inspect `cs_n`, `sck`, `mosi`, `miso`, `drive`,
  `done` and `stall`. Ignore the MISO value while `drive` is zero.
  The time scale assumes the nominal 20 ns cycle.
- `result.json` contains the measured case and the full interval checked
  for that program. `--json` prints the same data. Offsets use zero
  for the event edge. Release sample counts start at one.
- `program.asm`, `program.lst`, `program.bin`, `program.json` and
  `load-plan.json` are the assembler outputs and source. The reply
  resides in TX0. Changing it leaves the executable words unchanged.
- `public.hex` includes the load, retry and readback. Each line is six
  bytes in order, `2*rst_n+ena`, `ui_in`, `uio_in`, `uo_out`,
  `uio_out`, `uio_oe`. The accompanying offsets use zero-based edges.

This is a software replay for the production 0x22 engine. It checks the
archived E0112 receipt, assembles the selected program, reconstructs its
finite controller, checks the timing interval and runs the public
transactions in the separate v1 simulator. The receipt inside the ZIP
contains earlier RTL, induction and functional gate results. The ZIP
does not run those tools. The experimental branch is excluded from
the export. Physical pin timing and board interoperability remain open.
