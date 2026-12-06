# E0071 — Self-clocking Manchester TX, per-bit CDR RX, and chip-to-chip loopback on unchanged `v0.1.0`

Executed **2026-12-06** inside the locked workbench container (`protocol-emulator-asic-workbench:2026-07-29`, network disabled) against the **exact unchanged `v0.1.0` RTL and submitted CMOS5L gate-level netlist**.

## Question

Can the frozen `v0.1.0` substrate (`od128-sram-v1`, interface `0x22`, zero RTL edits) express **self-clocking bi-phase (G.E. Thomas Manchester) transmission** for arbitrary 8-bit `TX0` payloads with **zero half-bit skew**, plus a **single-wire per-bit clock-and-data recovery (CDR) receiver** that tracks wide transmitter clock drift without an external clock wire and rejects Manchester coding violations?

## Result summary

- **Status:** `PASS_MANCHESTER_RTL_AND_SUBMITTED_NETLIST` ([`result.json`](result.json))
- **Hardware edits:** **Zero.** All twenty SHA-locked inputs in [`tools/production-profile.json`](../../tools/production-profile.json) (`85b0c9620200ef90...`) verified identical before and after execution.
- **Submitted netlist verified:** `tt_submission/tt_um_khangelani_protocol_emulator.v` from [`evidence/E0047-g4-submission-candidate/ci-43543626249/14094673928.zip`](../E0047-g4-submission-candidate/ci-43543626249/14094673928.zip) (SHA-256 `2a0304aebbb2c9a287cc16ac0e61221116c4f2001420baa7df9c0ab1f035cd2e`).
- **Cross-backend agreement:** All 24 public-pin case trace SHA-256 digests match **byte for byte** across:
  - **Icarus Verilog RTL:** 24/24 cases PASS (`7.05 s`)
  - **Verilator RTL:** 24/24 cases PASS (`39.48 s`)
  - **Submitted `v0.1.0` CMOS5L gate-level netlist (Icarus):** 24/24 cases PASS (`11.45 s`)

## Assembled programs (`od128-sram-v1`, interface `0x22`)

| Program | Words | Bytes | Warnings | Source SHA-256 (prefix) | Binary SHA-256 (prefix) |
|---|---:|---:|---:|---|---|
| [`manchester_tx.asm`](../../experiments/manchester/manchester_tx.asm) | 92 / 128 | 368 | 0 | `9cad7203bdc09d20` | `c0c678e2ca845521` |
| [`manchester_rx.asm`](../../experiments/manchester/manchester_rx.asm) | 65 / 128 | 260 | 0 | `42473f7a838b3931` | `248e445d0a1335a3` |

## Scored public-pin matrix (24 cases per backend)

| Suite | Positive cases | Negative controls | Key independent oracle checks |
|---|---:|---:|---|
| **Manchester TX** (1.000 Mbit/s, `H = 25` clocks) | 5 (`0xA5`, `0x5A`, `0x00`, `0xFF`, `0x81`) | 3 (`contention-fault` → `manchester_coding_violation`; `asymmetric-skew-fault` → `non_uniform_first_half`; `loader-corrupt-readback` rejected at step 425 before commit) | Pure wire-level decoder on `uio_out[0]`/`uio_oe[0]`: exact `[25, 50, 25]` sync/SFD widths, exact `(25, 25)` clocks for all 8 bits (0-clock skew), constant-time `HALT` at exact edge **539** across all payloads, clean release (`oe = 0`) at `HALT`. |
| **Manchester CDR RX** (single-wire, `oe & 0x03 == 0`) | 7 (5 nominal `H = 25`: `0xA5`, `0x5A`, `0x00`, `0xFF`, `0x3C`; plus **+19.0% fast** `H = 21` / 1.190 Mbit/s on `0xA5` and **−13.8% slow** `H = 29` / 0.862 Mbit/s on `0x5A`) | 5 (`coding-violation-bit3`, `coding-violation-bit7` with raw `rx_valid = 1` yet `FRAME_ERR = 1` / `host_accepted = False`, `missing-sfd`, `excessive-slow-drift` at `H = 36`, `loader-corrupt-readback` rejected at step 297 before commit) | Enforces `uio_oe & 0x03 == 0` on every edge, per-bit phase lock, `FRAME_OK`/`FRAME_ERR` status markers, and `rx_result` (`0x62`/`0x63`) agreement. |
| **TX → RX self-loopback** (zero external clock wire) | 4 (`0x00`, `0xFF`, `0xA5`, `0x3C`) | — | Raw public-pin waveform emitted by `manchester_tx.asm` fed directly into freshly loaded `manchester_rx.asm` on the same DUT; decoded `rx_byte == TX0` with `FRAME_OK = 1`, `FRAME_ERR = 0`. |

## Key architectural finding

Although `od128-sram-v1` has no ALU, no branch-on-data opcode, and no dedicated unconditional jump opcode, combining three existing ISA properties enables **constant-time, data-dependent arbitrary-byte line coding** with zero RTL changes:

1. Outside an active `LOOP`, `WAIT_PIN ... timeout=0 on_timeout=skip` (`src/m1_engine.v:460`) performs a non-destructive conditional skip without invoking `abort_to`, preserving active `DRIVE`/`SAMPLE` shift state.
2. Outside an active `LOOP`, `LOOP count=0 end=label` (`src/m1_engine.v:349-351`) performs a 1-cycle non-destructive forward jump (+2..+32 words), preserving active shift state.
3. On `manchester_tx.asm`, standard bidirectional CMOS pad feedback (`uio_in[0] == uio_out[0]` while `uio_oe[0] == 1`) lets `WAIT_PIN` read back the bit driven by `DRIVE` after 420 ns of settling and emit its exact complement at clock `H = 25` with zero skew. `manchester_rx.asm` uses no self-sensing at all (`uio_oe & 0x03 == 0` on every cycle).

## Reproducing locally

```powershell
# Offline assembler & independent oracle unit tests (host Python, < 1 s)
python -m unittest discover -s test -p "test_manchester_oracles.py" -v

# Dual-simulator RTL qualification inside the locked workbench
docker run --rm --pull=never --network=none --init --env HOME=/tmp `
  --mount "type=bind,source=$PWD,target=/workspace" --workdir /workspace `
  protocol-emulator-asic-workbench:2026-07-29 `
  python3 experiments/manchester/run.py --out build/manchester-replay

# Add --with-netlist when CMOS5L stdcell Verilog views are staged at build/local-gl/pdk
```

## Boundaries

- Digital public-pin RTL and zero-delay functional gate-level netlist simulation at the 50 MHz (20 ns) flow target; no fabricated-silicon, measured-Fmax, or analog settling claim.
- `manchester_tx.asm` encodes one arbitrary byte (`TX0`) per run and requires an uncontested bidirectional pad settling within 420 ns (explicitly falsified by `manchester-tx-contention-fault`).
- 1.000 Mbit/s baseband Manchester is **not** a 10BASE-T Ethernet PHY (which requires 2.5 clocks/half-bit at 50 MHz, differential line drivers, and CRC-32).
