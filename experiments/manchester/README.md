# Self-clocking Manchester TX and per-bit CDR RX on frozen `v0.1.0`

Two zero-RTL firmware programs demonstrate **self-clocking bi-phase (G.E. Thomas Manchester) line coding and per-bit clock-and-data recovery (CDR)** on the exact unchanged frozen `v0.1.0` silicon candidate (`od128-sram-v1`, interface `0x22`, zero changes to the 20 locked physical inputs).

## Programs

| Program | Words | Rate (at 50 MHz target) | Paradigm & ISA mechanism |
| --- | ---: | --- | --- |
| [`manchester_tx.asm`](manchester_tx.asm) | 92 / 128 | 1.000 Mbit/s (`H = 25` clocks / 500 ns) | Arbitrary 8-bit `TX0` (`0x00`..`0xFF`) with **0-clock half-bit skew** and constant-time execution (HALT edge 539). Combines non-destructive mid-shift `WAIT_PIN(on_timeout=skip)`, non-destructive `LOOP(count=0)` forward jumps, and bidirectional CMOS pad self-sensing (`uio_in[0] == uio_out[0]` while `uio_oe[0] == 1`, 420 ns settling margin). |
| [`manchester_rx.asm`](manchester_rx.asm) | 65 / 128 | 1.000 Mbit/s nominal (`H = 21..29` tracked) | Single-wire self-clocking CDR receiver (`uio_oe & 0x03 == 0` on every edge — zero self-sensing, zero external clock wire). Re-locks phase on **every bit's** mid-bit transition, tracking **+19.0% fast (`H=21`) to −13.8% slow (`H=29`)** clock drift while rejecting missing mid-bit transitions (Manchester coding violations) with `FRAME_ERR=1`. |

## Reproducing locally

```powershell
# Offline assembler & independent oracle unit tests (host Python, < 1 s)
python -m unittest discover -s test -p "test_manchester_oracles.py" -v

# Dual-simulator RTL qualification in the locked Docker workbench
docker run --rm --pull=never --network=none --init --env HOME=/tmp `
  --mount "type=bind,source=$PWD,target=/workspace" --workdir /workspace `
  protocol-emulator-asic-workbench:2026-07-29 `
  python3 experiments/manchester/run.py --out build/manchester-local

# Add --with-netlist when CMOS5L stdcell Verilog views are staged at build/local-gl/pdk
```

## Boundaries

- Digital public-pin RTL and zero-delay functional gate-level netlist evidence only (50 MHz flow target).
- `manchester_tx.asm` transmits one arbitrary byte (`TX0`) per run and assumes bidirectional CMOS pad feedback settles within 420 ns without external bus contention (tested explicitly as a negative control).
- 1.000 Mbit/s baseband Manchester demonstrates self-clocking bi-phase TX and per-bit CDR on `v0.1.0`; it is **not** a 10BASE-T Ethernet PHY (which requires 10 Mbit/s = 2.5 clocks/half-bit at 50 MHz, differential line drivers, and CRC-32).
