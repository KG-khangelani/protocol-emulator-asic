# SPDX-License-Identifier: Apache-2.0
"""Z3 SMT-backed Optimal Temporal Protocol Compiler & Feasibility Prover for od128-sram-v1.

Formulates the exact cycle-accurate m1_engine.v execution timing equations in SMT-LIB2
and invokes Z3 4.15.5 (native PATH or locked workbench container) to:
  1. Synthesize provably minimum-word, maximum-margin od128-sram-v1 firmware for arbitrary
     clock frequencies (12.5 MHz FabricFox, 50.0 MHz TT target, 69.42 MHz Slow STA Fmax,
     89.98 MHz Typ STA Fmax).
  2. Prove exact mathematical UNSAT lower bounds (minimum clock frequency for WS2812B
     800 kHz NZR and minimum silicon Fmax for 10BASE-T 10 Mbit/s Manchester).
  3. Target both production 9-opcode od128-sram-v1 and 7-opcode od128-min (no SHIFT_BURST/STEP).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
WORKBENCH_IMAGE = "protocol-emulator-asic-workbench:2026-07-29"

# Worldsemi WS2812B datasheet timing envelope (nominal +/- 150 ns):
#   T0H = 400 +/- 150 ns -> [250, 550] ns
#   T0L = 850 +/- 150 ns -> [700, 1000] ns
#   T1H = 800 +/- 150 ns -> [650, 950] ns
#   T1L = 450 +/- 150 ns -> [300, 600] ns
#   Tbit = 1250 +/- 150 ns -> [1100, 1400] ns
#   Treset >= 50,000 ns
WS2812B_SPEC = {
    "T0H_min_ns": 250.0, "T0H_nom_ns": 400.0, "T0H_max_ns": 550.0,
    "T0L_min_ns": 700.0, "T0L_nom_ns": 850.0, "T0L_max_ns": 1000.0,
    "T1H_min_ns": 650.0, "T1H_nom_ns": 800.0, "T1H_max_ns": 950.0,
    "T1L_min_ns": 300.0, "T1L_nom_ns": 450.0, "T1L_max_ns": 600.0,
    "Tbit_min_ns": 1100.0, "Tbit_nom_ns": 1250.0, "Tbit_max_ns": 1400.0,
    "Treset_min_ns": 50000.0,
}


def run_z3_smt2(smt2: str, *, timeout_s: int = 30) -> tuple[str, dict[str, int]]:
    """Run an SMT-LIB2 script through Z3 (native if on PATH, else locked Docker workbench)."""
    native = shutil.which("z3")
    cmd = [native, "-in", "-smt2"] if native else [
        "docker", "run", "--rm", "-i", WORKBENCH_IMAGE, "z3", "-in", "-smt2"
    ]
    proc = subprocess.run(cmd, input=smt2, capture_output=True, text=True, timeout=timeout_s, check=False)
    if proc.returncode != 0 and "unsat" not in proc.stdout:
        raise RuntimeError(f"Z3 failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    status = "unknown"
    for line in proc.stdout.splitlines():
        s = line.strip()
        if s in ("sat", "unsat", "unknown"):
            status = s
            break
    values: dict[str, int] = {}
    if status == "sat":
        for m in re.finditer(r"\(\s*([A-Za-z_][A-Za-z0-9_]*)\s+(-?\d+|\(-\s+\d+\))\s*\)", proc.stdout):
            name, raw = m.group(1), m.group(2)
            values[name] = -int(re.search(r"\d+", raw).group(0)) if raw.startswith("(-") else int(raw)
    return status, values


def _ns_to_ps(ns: float) -> int:
    return int(round(ns * 1000.0))


# ---------------------------------------------------------------------------
# 1. WS2812B 800 kHz NZR Synthesizer & Exact Minimum-Clock Feasibility Prover
# ---------------------------------------------------------------------------
def synthesize_ws2812b(
    clock_mhz: float,
    *,
    tx0: int = 0xA5,
    tx1: int = 0x3C,
    spec: dict[str, float] = WS2812B_SPEC,
) -> dict[str, Any]:
    """Synthesize provably minimum-word, maximum-margin WS2812B 2-byte firmware at clock_mhz.

    Exact m1_engine.v head-of-block LOOP kernel (verified against ws2812b_tx.asm & src/m1_engine.v):
        LOOP count=8 end=byte_end
        SET mask=0x01 value=0x01 oe=0x01                        ; rising edge (1 clk)
        [WAIT cycles=w_pre]                                     ; optional (w_pre + 1 clks)
        DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TXk ; bit=0 falls here (1 clk)
        [WAIT cycles=w_mid]                                     ; optional (w_mid + 1 clks)
        SET mask=0x01 value=0x00 oe=0x01                        ; bit=1 falls here (1 clk)
        SAMPLE tx=0 rx=1 order=msb delay=d_low                  ; advances bit + LOW pad (d_low + 1 clks)
      byte_end:
    Note on inter-byte transition:
      Between byte 0 bit 7's SAMPLE and byte 1 bit 0's SET HIGH, the engine executes
      `LOOP count=8 end=byte1_end` (1 extra clock!). Therefore:
        Intra-byte T1L = (1 + d_low + 1) = (d_low + 2) clks
        Inter-byte T1L = (d_low + 3) clks  (both must lie inside [T1L_min, T1L_max] and [Tbit_min, Tbit_max]!)
        Intra-byte T0L = c_mid + (d_low + 2) clks
        Inter-byte T0L = c_mid + (d_low + 3) clks
    Modeling BOTH intra-byte AND inter-byte bit-7 LOW durations in Z3 guarantees 100% compliance
    for ALL 65,536 (TX0, TX1) pairs, including when bit 7 of TX0 is 0 or 1!
    """
    tclk_ps = _ns_to_ps(1000.0 / clock_mhz)
    smt2 = f"""
(set-logic QF_LIA)
(declare-const u_pre Int) (declare-const w_pre Int)
(declare-const u_mid Int) (declare-const w_mid Int)
(declare-const d_low Int)
(declare-const w_rst Int)

(assert (and (>= u_pre 0) (<= u_pre 1) (>= w_pre 0) (<= w_pre 65535) (=> (= u_pre 0) (= w_pre 0))))
(assert (and (>= u_mid 0) (<= u_mid 1) (>= w_mid 0) (<= w_mid 65535) (=> (= u_mid 0) (= w_mid 0))))
(assert (and (>= d_low 0) (<= d_low 65535)))
(assert (and (>= w_rst 0) (<= w_rst 65535)))

(declare-const c_0h Int) (assert (= c_0h (+ 1 (ite (= u_pre 1) (+ w_pre 1) 0))))
(declare-const c_mid Int) (assert (= c_mid (+ 1 (ite (= u_mid 1) (+ w_mid 1) 0))))
(declare-const c_1h Int) (assert (= c_1h (+ c_0h c_mid)))
(declare-const c_1l Int) (assert (= c_1l (+ 2 d_low)))
(declare-const c_0l Int) (assert (= c_0l (+ c_mid c_1l)))
(declare-const c_bit Int) (assert (= c_bit (+ c_0h c_0l)))

; Inter-byte bit 7 adds 1 clock for byte1's LOOP header
(declare-const c_1l_ib Int) (assert (= c_1l_ib (+ c_1l 1)))
(declare-const c_0l_ib Int) (assert (= c_0l_ib (+ c_0l 1)))
(declare-const c_bit_ib Int) (assert (= c_bit_ib (+ c_bit 1)))

(declare-const t0h Int) (assert (= t0h (* c_0h {tclk_ps})))
(declare-const t0l Int) (assert (= t0l (* c_0l {tclk_ps})))
(declare-const t0l_ib Int) (assert (= t0l_ib (* c_0l_ib {tclk_ps})))
(declare-const t1h Int) (assert (= t1h (* c_1h {tclk_ps})))
(declare-const t1l Int) (assert (= t1l (* c_1l {tclk_ps})))
(declare-const t1l_ib Int) (assert (= t1l_ib (* c_1l_ib {tclk_ps})))
(declare-const tbit Int) (assert (= tbit (* c_bit {tclk_ps})))
(declare-const tbit_ib Int) (assert (= tbit_ib (* c_bit_ib {tclk_ps})))

(assert (and (>= t0h {_ns_to_ps(spec['T0H_min_ns'])}) (<= t0h {_ns_to_ps(spec['T0H_max_ns'])})))
(assert (and (>= t0l {_ns_to_ps(spec['T0L_min_ns'])}) (<= t0l_ib {_ns_to_ps(spec['T0L_max_ns'])})))
(assert (and (>= t1h {_ns_to_ps(spec['T1H_min_ns'])}) (<= t1h {_ns_to_ps(spec['T1H_max_ns'])})))
(assert (and (>= t1l {_ns_to_ps(spec['T1L_min_ns'])}) (<= t1l_ib {_ns_to_ps(spec['T1L_max_ns'])})))
(assert (and (>= tbit {_ns_to_ps(spec['Tbit_min_ns'])}) (<= tbit_ib {_ns_to_ps(spec['Tbit_max_ns'])})))

; Reset latch >= 50 us (include 1 clk margin -> >= 52 us)
(assert (>= (* (+ w_rst 1) {tclk_ps}) {_ns_to_ps(spec['Treset_min_ns'] + 2000.0)}))

(declare-const margin_ps Int)
(assert (<= margin_ps (- t0h {_ns_to_ps(spec['T0H_min_ns'])})))
(assert (<= margin_ps (- {_ns_to_ps(spec['T0H_max_ns'])} t0h)))
(assert (<= margin_ps (- t0l {_ns_to_ps(spec['T0L_min_ns'])})))
(assert (<= margin_ps (- {_ns_to_ps(spec['T0L_max_ns'])} t0l_ib)))
(assert (<= margin_ps (- t1h {_ns_to_ps(spec['T1H_min_ns'])})))
(assert (<= margin_ps (- {_ns_to_ps(spec['T1H_max_ns'])} t1h)))
(assert (<= margin_ps (- t1l {_ns_to_ps(spec['T1L_min_ns'])})))
(assert (<= margin_ps (- {_ns_to_ps(spec['T1L_max_ns'])} t1l_ib)))
(assert (<= margin_ps (- tbit {_ns_to_ps(spec['Tbit_min_ns'])})))
(assert (<= margin_ps (- {_ns_to_ps(spec['Tbit_max_ns'])} tbit_ib)))

(declare-const loop_words Int)
(assert (= loop_words (+ 5 u_pre u_mid)))

(minimize loop_words)
(maximize margin_ps)
(minimize w_rst)
(check-sat)
(get-value (u_pre w_pre u_mid w_mid d_low w_rst c_0h c_0l c_1h c_1l c_bit t0h t0l t0l_ib t1h t1l t1l_ib tbit tbit_ib margin_ps loop_words))
"""
    status, v = run_z3_smt2(smt2)
    if status != "sat":
        return {
            "protocol": "ws2812b_800k",
            "clock_mhz": round(clock_mhz, 4),
            "tclk_ns": round(1000.0 / clock_mhz, 4),
            "status": status.upper(),
            "feasible": False,
        }

    def emit_byte(end_label: str, slot: str) -> list[str]:
        out = [
            f"    LOOP count=8 end={end_label}",
            "    SET mask=0x01 value=0x01 oe=0x01",
        ]
        if v["u_pre"]:
            out.append(f"    WAIT cycles={v['w_pre']}")
        out.append(f"    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload={slot}")
        if v["u_mid"]:
            out.append(f"    WAIT cycles={v['w_mid']}")
        out.append("    SET mask=0x01 value=0x00 oe=0x01")
        out.append(f"    SAMPLE tx=0 rx=1 order=msb delay={v['d_low']}")
        out.append(f"{end_label}:")
        return out

    lines = [
        "; SPDX-License-Identifier: Apache-2.0",
        f"; Auto-synthesized by Z3 4.15.5 SMT Temporal Compiler (tools/temporal_compiler.py)",
        f"; WS2812B 800 kHz NZR (2 bytes: TX0, TX1) @ {clock_mhz:.4f} MHz (T_clk = {1000.0/clock_mhz:.4f} ns)",
        f"; Z3-certified: T0H={v['t0h']/1000:.1f}ns T0L={v['t0l']/1000:.1f}..{v['t0l_ib']/1000:.1f}ns "
        f"T1H={v['t1h']/1000:.1f}ns T1L={v['t1l']/1000:.1f}..{v['t1l_ib']/1000:.1f}ns "
        f"Tbit={v['tbit']/1000:.1f}..{v['tbit_ib']/1000:.1f}ns (min margin = +{v['margin_ps']/1000:.1f}ns)",
        ".target od128-sram-v1",
        f".data TX0 0x{tx0:02x}",
        f".data TX1 0x{tx1:02x}",
        ".idle 0x00",
        "",
        "entry:",
        "    SET mask=0x01 value=0x00 oe=0x01",
        *emit_byte("byte0_end", "TX0"),
        *emit_byte("byte1_end", "TX1"),
        f"    WAIT cycles={v['w_rst']}",
        "    SET mask=0x01 value=0x00 oe=0x00",
        "    HALT",
    ]
    total_words = 1 + 2 * v["loop_words"] + 3
    return {
        "protocol": "ws2812b_800k",
        "clock_mhz": round(clock_mhz, 4),
        "tclk_ns": round(1000.0 / clock_mhz, 4),
        "status": "SAT_OPTIMAL",
        "feasible": True,
        "od128_min_7op_compatible": True,
        "total_words": total_words,
        "loop_words_per_byte": v["loop_words"],
        "cycles": {
            "c_0h": v["c_0h"], "c_0l": v["c_0l"], "c_1h": v["c_1h"],
            "c_1l": v["c_1l"], "c_bit": v["c_bit"],
            "w_pre": v["w_pre"] if v["u_pre"] else None,
            "w_mid": v["w_mid"] if v["u_mid"] else None,
            "d_low": v["d_low"], "w_rst": v["w_rst"],
        },
        "timing_ns": {
            "T0H": round(v["t0h"] / 1000.0, 2),
            "T0L_intra": round(v["t0l"] / 1000.0, 2),
            "T0L_interbyte": round(v["t0l_ib"] / 1000.0, 2),
            "T1H": round(v["t1h"] / 1000.0, 2),
            "T1L_intra": round(v["t1l"] / 1000.0, 2),
            "T1L_interbyte": round(v["t1l_ib"] / 1000.0, 2),
            "Tbit_intra": round(v["tbit"] / 1000.0, 2),
            "Tbit_interbyte": round(v["tbit_ib"] / 1000.0, 2),
            "min_datasheet_margin_ns": round(v["margin_ps"] / 1000.0, 2),
            "Treset_us": round(((v["w_rst"] + 1) * tclk_ps) / 1e6, 2),
        },
        "asm": "\n".join(lines) + "\n",
    }


def prove_ws2812b_min_clock() -> dict[str, Any]:
    """Use Z3 to sweep 4.0..20.0 MHz in 0.25 MHz steps and prove the exact minimum feasible clock."""
    first_sat = None
    last_unsat = None
    milestones: dict[str, Any] = {}
    for q in range(16, 81):  # 4.00 .. 20.00 MHz
        mhz = q / 4.0
        res = synthesize_ws2812b(mhz)
        if mhz in (4.0, 5.0, 6.0, 6.5, 6.75, 7.0, 7.25, 7.5, 8.0, 10.0, 12.5, 16.0, 20.0):
            milestones[f"{mhz:.2f}_MHz"] = {
                "feasible": res["feasible"],
                "words": res.get("total_words"),
                "min_margin_ns": res.get("timing_ns", {}).get("min_datasheet_margin_ns"),
            }
        if res["feasible"] and first_sat is None:
            first_sat = res
        if not res["feasible"] and first_sat is None:
            last_unsat = mhz
    return {
        "theorem": "Exact minimum clock frequency for WS2812B 800 kHz (intra+inter-byte) on od128-sram-v1",
        "highest_unsat_below_min_mhz": last_unsat,
        "min_feasible_clock_mhz": first_sat["clock_mhz"] if first_sat else None,
        "min_feasible_witness": {
            "total_words": first_sat["total_words"],
            "cycles": first_sat["cycles"],
            "timing_ns": first_sat["timing_ns"],
        } if first_sat else None,
        "fabricfox_12_5mhz_feasible": milestones["12.50_MHz"]["feasible"],
        "milestones": milestones,
    }


# ---------------------------------------------------------------------------
# 2. Self-Clocking Manchester TX (0-Clock Skew, Unrolled !loop_active Kernel)
# ---------------------------------------------------------------------------
def synthesize_manchester_tx(
    clock_mhz: float,
    target_mbps: float,
    *,
    tx0: int = 0xA5,
) -> dict[str, Any]:
    """Synthesize or prove UNSAT for exact 0-clock-skew arbitrary-TX0 G.E. Thomas Manchester TX.

    Respects src/m1_engine.v:460 (!loop_active required for WAIT_PIN on_timeout=skip):
    Unrolled 8-bit kernel matching E0071's verified wire format (2-bit SFD [1,0] + 8 data bits):
        DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0   ; 1 clk (uio_out updates at +1)
        WAIT cycles=w_sync                                           ; w_sync+1 clks (need >=2 clks for 2-FF sync -> w_sync >= 1!)
        WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip             ; 1 clk (skip to bit=1 if uio_in==1)
        LOOP count=0 end=bK_set1                                     ; 1 clk (taken iff bit==0; clears loop_active!)
        WAIT cycles=0                                                ; 1 clk (balance bit=1 path)
        SET mask=0x01 value=0x00 oe=0x01                             ; 1 clk (bit=1 2nd half LOW)
        LOOP count=0 end=bK_merge                                    ; 1 clk
      bK_set1:
        SET mask=0x01 value=0x01 oe=0x01                             ; 1 clk (bit=0 2nd half HIGH)
        WAIT cycles=0                                                ; 1 clk (balance bit=0 path)
      bK_merge:
        SAMPLE tx=0 rx=1 order=msb delay=d_post                      ; d_post+1 clks
    Exact half-bit durations (verified against E0071 manchester_tx.asm & src/m1_engine.v!):
      Half 1 (bit=1): DRIVE(1) + WAIT(w_sync+1) + WAIT_PIN(1) + WAIT_0(1) = w_sync + 4 clocks
      Half 1 (bit=0): DRIVE(1) + WAIT(w_sync+1) + WAIT_PIN(1) + LOOP_0(1) = w_sync + 4 clocks
      Half 2 (bit=1): SET(1) + LOOP_0(1) + SAMPLE(d_post+1)               = d_post + 3 clocks
      Half 2 (bit=0): SET(1) + WAIT_0(1) + SAMPLE(d_post+1)               = d_post + 3 clocks
    Constraint: w_sync >= 1 (2-FF input synchronizer requires >=2 clocks between DRIVE and WAIT_PIN!)
      => H_min = 1 + 4 = 5 clocks per half-bit!
    """
    half_bit_ns = 500.0 / target_mbps
    tclk_ns = 1000.0 / clock_mhz
    h_target = max(1, int(round(half_bit_ns / tclk_ns)))
    h_min_allowed = max(1, int(half_bit_ns * 0.95 / tclk_ns + 0.999999))
    h_max_allowed = int(half_bit_ns * 1.05 / tclk_ns)

    smt2 = f"""
(set-logic QF_LIA)
(declare-const H Int)
(declare-const w_sync Int)
(declare-const d_post Int)
(assert (and (>= H {h_min_allowed}) (<= H {h_max_allowed})))
(assert (and (>= w_sync 1) (<= w_sync 65535))) ; >=2 clocks for 2-FF input synchronizer settle!
(assert (and (>= d_post 0) (<= d_post 65535)))
; Exact 0-clock skew on both bit=0 and bit=1, both halves
(assert (= H (+ w_sync 4)))
(assert (= H (+ d_post 3)))
(declare-const rate_err Int)
(assert (>= rate_err (- H {h_target})))
(assert (>= rate_err (- {h_target} H)))
(minimize rate_err)
(check-sat)
(get-value (H w_sync d_post))
"""
    status, v = run_z3_smt2(smt2)
    if status != "sat":
        return {
            "protocol": "manchester_tx_unrolled",
            "clock_mhz": round(clock_mhz, 4),
            "target_mbps": target_mbps,
            "status": status.upper(),
            "feasible": False,
            "reason": (
                f"Target half-bit {half_bit_ns:.2f} ns = {half_bit_ns/tclk_ns:.2f} clks at {clock_mhz:.2f} MHz; "
                f"od128-sram-v1 requires H >= 5 clks (DRIVE + 2-FF sync + WAIT_PIN + branch balance), "
                f"so {target_mbps:.2f} Mbit/s requires >= {target_mbps * 10.0:.2f} MHz silicon clock."
            ),
        }

    H = v["H"]
    w_sync = v["w_sync"]
    d_post = v["d_post"]
    achieved_mbps = clock_mhz / (2.0 * H)
    idle_lead = max(12, H)
    lines = [
        "; SPDX-License-Identifier: Apache-2.0",
        f"; Auto-synthesized by Z3 4.15.5 SMT Temporal Compiler (tools/temporal_compiler.py)",
        f"; G.E. Thomas Manchester TX @ {clock_mhz:.4f} MHz -> {achieved_mbps:.4f} Mbit/s (H = {H} clks, 0-clock skew)",
        ".target od128-sram-v1",
        f".const H {H}",
        f".const IDLE_LEAD {idle_lead}",
        f".data TX0 0x{tx0:02x}",
        ".data TX1 0x00",
        ".idle 0x00",
        "",
        "entry:",
        "    SET mask=0x01 value=0x00 oe=0x01",
        f"    WAIT cycles={idle_lead - 2}",
        "    SET mask=0x01 value=0x01 oe=0x01",
        f"    WAIT cycles={H - 2}",
        "    SET mask=0x01 value=0x00 oe=0x01",
        f"    WAIT cycles={2 * H - 2}",
        "    SET mask=0x01 value=0x01 oe=0x01",
        f"    WAIT cycles={H - 2}",
    ]
    for bit_idx in range(7, -1, -1):
        lines.extend([
            f"    ; Bit {bit_idx}",
            "    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0",
            f"    WAIT cycles={w_sync}",
            "    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip",
            f"    LOOP count=0 end=b{bit_idx}_set1",
            "    WAIT cycles=0",
            "    SET mask=0x01 value=0x00 oe=0x01",
            f"    LOOP count=0 end=b{bit_idx}_merge",
            f"b{bit_idx}_set1:",
            "    SET mask=0x01 value=0x01 oe=0x01",
            "    WAIT cycles=0",
            f"b{bit_idx}_merge:",
            f"    SAMPLE tx=0 rx=1 order=msb delay={d_post}",
        ])
    lines.extend([
        "    SET mask=0x01 value=0x00 oe=0x01",
        f"    WAIT cycles={H - 2}",
        "    SET mask=0x01 value=0x00 oe=0x00",
        "    HALT",
    ])
    total_words = 8 + 8 * 10 + 4  # 92 words (matches E0071 exactly!)
    return {
        "protocol": "manchester_tx_unrolled",
        "clock_mhz": round(clock_mhz, 4),
        "target_mbps": target_mbps,
        "achieved_mbps": round(achieved_mbps, 4),
        "rate_error_pct": round(abs(achieved_mbps - target_mbps) / target_mbps * 100.0, 3),
        "status": "SAT_OPTIMAL",
        "feasible": True,
        "od128_min_7op_compatible": True,
        "half_bit_clks": H,
        "half_bit_ns": round(H * tclk_ns, 2),
        "skew_clks": 0,
        "total_words": total_words,
        "params": v,
        "asm": "\n".join(lines) + "\n",
    }


def prove_manchester_bounds(clock_mhz: float) -> dict[str, Any]:
    """Prove exact minimum H_min, max achievable 0-skew bitrate, and 10BASE-T feasibility via Z3."""
    smt2 = """
(set-logic QF_LIA)
(declare-const H Int)
(declare-const w_sync Int)
(declare-const d_post Int)
(assert (and (>= w_sync 1) (<= w_sync 65535)))
(assert (and (>= d_post 0) (<= d_post 65535)))
(assert (= H (+ w_sync 4)))
(assert (= H (+ d_post 3)))
(minimize H)
(check-sat)
(get-value (H w_sync d_post))
"""
    status, v = run_z3_smt2(smt2)
    h_min = v["H"]
    max_mbps = clock_mhz / (2.0 * h_min)
    tenbaset = synthesize_manchester_tx(clock_mhz, 10.0)
    return {
        "clock_mhz": round(clock_mhz, 4),
        "z3_status": status.upper(),
        "z3_proved_h_min_clks": h_min,
        "max_0skew_manchester_mbps": round(max_mbps, 4),
        "10baset_10mbps_status": tenbaset["status"],
        "min_silicon_clock_for_10baset_mhz": round(10.0 * 2.0 * h_min, 2),
    }


# ---------------------------------------------------------------------------
# 3. Multi-Rate UART 8N1 TX Compiler (both 9-op SHIFT_BURST and 7-op od128-min)
# ---------------------------------------------------------------------------
def synthesize_uart_tx(
    clock_mhz: float,
    baud: int,
    *,
    isa: str = "od128-sram-v1",
    tx0: int = 0x55,
    tx1: int = 0xAA,
) -> dict[str, Any]:
    """Use Z3 Optimize to synthesize minimum-drift 2-byte UART 8N1 TX for 9-op or 7-op ISA."""
    target_bit_ps = int(round(1e12 / baud))
    tclk_ps = _ns_to_ps(1000.0 / clock_mhz)
    min_clks = 3 if isa == "od128-min" else 2
    smt2 = f"""
(set-logic QF_LIA)
(declare-const P Int)
(declare-const abs_err_ps Int)
(assert (and (>= P {min_clks}) (<= P 65535)))
(assert (>= abs_err_ps (- (* P {tclk_ps}) {target_bit_ps})))
(assert (>= abs_err_ps (- {target_bit_ps} (* P {tclk_ps}))))
; Strict <= 2.0% baud error (keeps 10-bit cumulative edge error well inside half-bit window)
(assert (<= (* 50 abs_err_ps) {target_bit_ps}))
(minimize abs_err_ps)
(check-sat)
(get-value (P abs_err_ps))
"""
    status, v = run_z3_smt2(smt2)
    if status != "sat":
        return {
            "protocol": "uart_tx_8n1",
            "isa": isa,
            "clock_mhz": round(clock_mhz, 4),
            "target_baud": baud,
            "status": status.upper(),
            "feasible": False,
        }
    P = v["P"]
    actual_baud = (clock_mhz * 1e6) / P
    err_pct = abs(actual_baud - baud) / baud * 100.0

    if isa == "od128-min":
        # 7-op compatible 2-byte UART TX (no SHIFT_BURST / no SHIFT_STEP!)
        # Exact bit spacing: DRIVE (1 clk) + SAMPLE(delay=P-2 -> P-1 clks) = P clocks exact!
        asm = "\n".join([
            "; SPDX-License-Identifier: Apache-2.0",
            f"; Auto-synthesized by Z3 4.15.5 SMT Temporal Compiler (od128-min 7-op)",
            f"; UART 8N1 TX (TX0, TX1) @ {clock_mhz:.4f} MHz -> {baud} baud (actual {actual_baud:.1f}, err={err_pct:.4f}%)",
            ".target od128-sram-v1",
            f".const PERIOD {P}",
            f".data TX0 0x{tx0:02x}",
            f".data TX1 0x{tx1:02x}",
            ".idle 0x00",
            "",
            "entry:",
            "    SET mask=0x01 value=0x01 oe=0x01",
            "    SET mask=0x01 value=0x00 oe=0x01",
            "    WAIT cycles=PERIOD-3",
            "    LOOP count=8 end=b0_end",
            "    DRIVE tx=0 rx=1 order=lsb mask=0x00 value=0x00 payload=TX0",
            "    SAMPLE tx=0 rx=1 order=lsb delay=PERIOD-2",
            "b0_end:",
            "    SET mask=0x01 value=0x01 oe=0x01",
            "    WAIT cycles=PERIOD-2",
            "    SET mask=0x01 value=0x00 oe=0x01",
            "    WAIT cycles=PERIOD-3",
            "    LOOP count=8 end=b1_end",
            "    DRIVE tx=0 rx=1 order=lsb mask=0x00 value=0x00 payload=TX1",
            "    SAMPLE tx=0 rx=1 order=lsb delay=PERIOD-2",
            "b1_end:",
            "    SET mask=0x01 value=0x01 oe=0x01",
            "    WAIT cycles=PERIOD-2",
            "    HALT",
        ]) + "\n"
        words = 16
    else:
        # 9-op SHIFT_BURST 2-byte UART TX (matches programs/od128-sram-v1/uart_tx.asm: 8 words!)
        asm = "\n".join([
            "; SPDX-License-Identifier: Apache-2.0",
            f"; Auto-synthesized by Z3 4.15.5 SMT Temporal Compiler (od128-sram-v1 9-op)",
            f"; UART 8N1 TX (TX0, TX1) @ {clock_mhz:.4f} MHz -> {baud} baud (actual {actual_baud:.1f}, err={err_pct:.4f}%)",
            ".target od128-sram-v1",
            f".const PERIOD {P}",
            f".data TX0 0x{tx0:02x}",
            f".data TX1 0x{tx1:02x}",
            ".idle 0x00",
            "",
            "entry:",
            "    SET mask=0x01 value=0x01 oe=0x01",
            "    LOOP count=2 end=loop_end",
            "    SET mask=0x01 value=0x00 oe=0x01",
            "    WAIT cycles=PERIOD-2",
            "    SHIFT_BURST tx=0 rx=1 order=lsb period=PERIOD",
            "    SET mask=0x01 value=0x01 oe=0x01",
            "    WAIT cycles=PERIOD-2",
            "loop_end:",
            "    HALT",
        ]) + "\n"
        words = 8

    return {
        "protocol": "uart_tx_8n1",
        "isa": isa,
        "clock_mhz": round(clock_mhz, 4),
        "target_baud": baud,
        "actual_baud": round(actual_baud, 2),
        "baud_error_pct": round(err_pct, 4),
        "bit_clks": P,
        "status": "SAT_OPTIMAL",
        "feasible": True,
        "total_words": words,
        "asm": asm,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Z3 SMT Temporal Protocol Compiler for od128-sram-v1")
    ap.add_argument("protocol", choices=["ws2812b", "manchester", "uart", "bounds"])
    ap.add_argument("--clock-mhz", type=float, default=50.0)
    ap.add_argument("--rate", type=float, default=1.0)
    ap.add_argument("--isa", choices=["od128-sram-v1", "od128-min"], default="od128-sram-v1")
    ap.add_argument("--emit-asm", type=Path, default=None)
    args = ap.parse_args()

    if args.protocol == "ws2812b":
        res = synthesize_ws2812b(args.clock_mhz)
    elif args.protocol == "manchester":
        res = synthesize_manchester_tx(args.clock_mhz, args.rate)
    elif args.protocol == "uart":
        res = synthesize_uart_tx(args.clock_mhz, int(args.rate), isa=args.isa)
    else:
        res = {
            "ws2812b_min_clock": prove_ws2812b_min_clock(),
            "manchester_50mhz": prove_manchester_bounds(50.0),
            "manchester_slow_fmax_69_42mhz": prove_manchester_bounds(69.42),
            "manchester_typ_fmax_89_98mhz": prove_manchester_bounds(89.98),
            "manchester_typ_r2r_112_16mhz": prove_manchester_bounds(112.16),
        }

    if args.emit_asm and res.get("asm"):
        args.emit_asm.parent.mkdir(parents=True, exist_ok=True)
        args.emit_asm.write_text(res["asm"], encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in res.items() if k != "asm"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
