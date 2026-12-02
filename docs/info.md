<!-- Updated 2026-12-02: closed G4/G5 releases, FabricFox FPGA trials, and shuttle-policy audit. -->
## How it works

A reloadable temporal engine implements UART, SPI, I2C, 1-Wire, an externally clocked SPI target, WS2812B pulse-width NZR, IEEE 1149.1 JTAG TAP, PS/2 open-drain RX, and triggered digital waveforms through programs on the same circuit. The production interface is **0x22** (`od128-sram-v1`): 128 logical 32-bit program words backed by one 256-by-32 IHP SRAM macro (`RM_IHPSG13_1P_256x32_c2_bm_bist`), with 353 register bits for execution, valid-word tracking, fetch, and payload state. There are no dedicated protocol controllers in RTL.

Generic operations set masked GPIO values and directions (`SET`), count clock edges (`WAIT`), wait for synchronized input levels with bounded timeout skip or absolute branch (`WAIT_PIN`), repeat counted blocks (`LOOP`), shift/sample serial bits (`SHIFT_STEP`, `SHIFT_BURST`, `DRIVE`, `SAMPLE`), and `HALT`. Open-drain drive releases a line for logic one and pulls it low for logic zero. Synchronous SRAM fetches run one cycle ahead via combinational next-PC prefetch, paired with a 32-bit word-zero shadow for zero-bubble startup.

Reset is synchronous and active-low: hold `rst_n=0` through a rising edge. It takes priority over `ena`, releases runtime GPIO outputs, and invalidates the loaded image. Because the SRAM macro has no hardware reset, a 128-bit validity mask forces unwritten words to read as zero. Committing a program length does not check that every byte was written; the host must verify all bytes before committing. `HALT` and `FAULT` retain GPIO values and directions, so firmware arranges terminal idle states and bounded error cleanup explicitly. With reset released, `ena=0` freezes engine execution while input synchronizers and SRAM reads keep clocking. Each external input passes through two clocked registers (two-cycle digital transport latency).

## How to test

Use `tools/workbench.ps1 Programs` (or `./tools/workbench.sh Programs` on Linux/WSL) to assemble the thirteen versioned examples under `programs/od128-sram-v1/`, and `ProgramTest` to load, read back, and verify them in both Icarus and Verilator against independent protocol oracles. `docs/programming.md` documents the full pin-level plan and the powered cold-load command for a continuously selected chip.

During loading, the external protocol partner must release the shared bidirectional bus (`uio[7:0]`):

1. Confirm `ui_in=0x67` returns `uo_out=0x22` (interface identity).
2. Select eight-word banks 0..15 at register 5 (`ui_in=0xE5`), then write four little-endian bytes per word at `ui_in=0xC0 | offset` (`offset` 0..31 within the bank). Writes require `rst_n=1` and `ena=1`, with the host driving `uio_in`.
3. Read back each program byte with `ui_in=0x80 | offset` while releasing all host drivers on `uio`. Hold the address through a rising clock edge and sample `uio_out` after settling.
4. Commit the program length (1..128) at register 0 (`ui_in=0xE0`), which restores bank zero and sets `program_ready`. Initialize payload registers `TX0` (`0xE1`) and `TX1` (`0xE4`) as required by the program.
5. Exit loader mode: if `ena` can be toggled, present `ui_in=0x00` with idle bus levels for two `ena=0` flush edges, then assert `ena=1`. On a continuously selected carrier where `ena` stays high, park `clk` low, release host data pins, step through reserved selector `0xE7` (two flush edges) -> `0x67` -> `0x00`, then start the runtime clock.

Ordinary `uo_out` reports `{state[1:0], program_ready, pc[4:0]}`. Dedicated runtime reads (`ui_in = 0x60 | reg`) preserve GPIO ownership and expose `TX0` (`0x61`), last completed `RX` (`0x62`), `raw_valid` (`0x63`), `TX1` (`0x64`), active bank (`0x65`), full 8-bit `PC` (`0x66`), and interface identity `0x22` (`0x67`).

## Protocol and external-hardware limits

- **Qualified digital contracts:** UART TX and bounded two-frame RX (115.2 kbaud at 50 MHz), all four SPI host modes in both bit orders (1 MHz), Standard-mode 100 kHz I2C write/read/repeated-START with clock stretching and timeout cleanup, a 126-word mode-0 SPI target with abort/watchdog recovery, an 85-word 1-Wire power-query master, G5's 20-word triggered fault-injection waveforms, and E0068's firmware versatility pack (18-word 800 kHz WS2812B TX, 60-word 1 MHz IEEE 1149.1 JTAG TAP scan, and 24-word 12.5 kHz open-drain PS/2 RX — all verified with identical traces on Icarus RTL, Verilator RTL, and the submitted `v0.1.0` CMOS5L gate-level netlist).
- **Architectural limits:** Single-stream sequencer with no FIFOs (two TX bytes, one RX byte), no subroutines, and 128 of 256 physical SRAM words exposed. UART RX requires bounded host polling (`H + L <= 10P`) and is not continuous streaming reception; SPI host requires its declared MISO hold envelope; I2C requires external pull-ups and bounded stretching.
- **Physical closure and FPGA surrogates:** Releases `v0.1.0` (frozen physical candidate, E0047) and `v0.1.1` (G5 waveform bundle, E0048) pass two clean 8x4 CMOS5L GDS builds with identical layout geometry (+5.596 ns setup / +0.121 ns hold slack at 20 ns, 110,782.6 um^2 total stdcell + SRAM area), 10/10 prechecks (0 KLayout CMOS5L DRC violations), and 18/18 gate-level netlist test groups. Post-release trials on physical Welland FabricFox iCE40UP5K + RP2350 boards (12.5 MHz, E0052–E0066) demonstrated live UART (shared and independent oscillators), scaled SPI target abort/stall recovery, native I2C reads/stretching/timeout, and 1-Wire 17-slot exchanges.
- **Open boundaries:** 50 MHz is the closed STA target, not measured Fmax. Gate-level tests are zero-delay functional checks, and FPGA board trials characterize an iCE40UP5K surrogate rather than fabricated IHP 130 nm silicon or board-specific analog margins.
