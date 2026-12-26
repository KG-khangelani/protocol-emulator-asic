# What the demo board does to the chip at start-up

26 December 2026 · [Start-up listing](../../docs/programming.md#start-the-selected-chip-on-the-demo-board) · [Result](result.json)

This page is about the earlier 0x22 chip. The chip in `src/`, 0x24, has a reset that needs no clock.
[Its test](../../test/test_two_channel_start.py) replays the same recorded pin order: in 300 of 300 random
power-up states it never drove a shared pin before a program ran.

**As shipped, the demo board's software does not reset the 0x22 chip.** Reset is sampled on the
rising clock edge, and the board gives no clock edge during its automatic reset. Until a
clocked reset, the chip can drive the shared pins `uio[7:0]`. The listing in the programming
guide avoids both problems.

Tiny Tapeout's software ran unchanged with simulated pins. Every pin change was replayed into
the production RTL from 300 random power-up states:

| Start-up | Clock edges in reset | Drove the shared pins before a clocked reset | Of these, still driving once the clock ran | After the reset |
|---|---:|---:|---:|---:|
| `enable()`, first time | 0 | 299 | 156 | no reset |
| `enable()` again | 0 | 156 | 156 | no reset |
| Commander app, select | 0 | 299 | 156 | no reset |
| Commander app, select then **Reset (R)** | 10 | 299 | 156 | 0 |
| **Listing in the guide** | 10 | **0** | **0** | **0** |
| **Listing, after using the app** | 10 | 156, until `E7` | 0 | **0** |
| **Listing, with settings saved by the app** | 10 | **0** | **0** | **0** |

"Once the clock ran" means at any time after the scenario's first clock edge and before the
reset. After using the app, the chip is already selected and may already be driving when the
listing starts. From the listing's `E7` line on, no run drove the pins.

After every start, the documented load read back correctly in 300 of 300 runs, and the UART
program sent its two bytes. So the gap matters to whatever is wired to the pins, not to a
program loaded afterwards.

## Why the listing works

- `ui_in=E7` hex selects a loader write. [The pin directions](../../reference/0x22/src/project.v) then depend
  only on `ui_in`, so all eight shared pins are released in any state. The listing sets it
  before it selects the chip. Without that line, 299 of 300 runs drive the pins.
- The chip gets clock edges while it is in reset. One is enough: it gave the same counts as
  ten. The listing gives ten, like the app's button. Without them, 299 of 300 runs drive the
  pins once `ui_in` changes to `67`.
- It ignores saved settings while it runs. The app's "Make default" writes a section for the
  project into `config.ini`. `enable()` would apply it before the reset: `ui_in` goes back to
  the switches, `E7` is lost, and the final `67` never reaches the chip.

## Limits

- This is a digital simulation of the RTL. It is not the routed layout, and no fabricated chip exists yet.
- Real chips do not start evenly at random. Read the counts as "this can happen", not as a rate.
- The counts cover only this project's outputs. The board's default project, the factory test,
  drives the shared pins from power-up until another project is selected.
- All input switches are off. With switch 7 on and 6 off, the chip is in loader-read mode and
  drives the shared pins even after a reset.
- An FPGA does not show the problem, because its registers start at zero.
- An unselected project is modeled with its inputs held low, as in
  [Tiny Tapeout's multiplexer](https://github.com/TinyTapeout/tt-multiplexer/blob/885086c/rtl/tt_mux.v).
- The program memory is a [small stand-in](memory.v) for the IHP macro.
- The result holds for [board software v3.1.3](https://github.com/TinyTapeout/tt-micropython-firmware/tree/f2e54eb)
  and [Commander app 2b2a427](https://github.com/TinyTapeout/tt-commander-app/tree/2b2a427). Later
  versions may differ.

## Reproduce

Run this in the copy that `python tools/use_0x22.py --out build/0x22` makes. Python 3.11 or newer, Git, a C++ compiler and the locked Verilator must be on the path.

    git clone --recurse-submodules https://github.com/TinyTapeout/tt-micropython-firmware build/tt-sdk
    git -C build/tt-sdk checkout f2e54eb
    git clone https://github.com/TinyTapeout/tt-commander-app build/tt-app
    git -C build/tt-app checkout 2b2a427
    python3 -B experiments/startup_order/run.py --sdk build/tt-sdk --app build/tt-app --out build/startup-order

The runner takes the listing out of the guide and executes it. It then makes nine wrong edits,
such as removing the `E7` line or never releasing reset, and requires that each one fails.
