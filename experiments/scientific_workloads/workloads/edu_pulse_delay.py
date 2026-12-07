# SPDX-License-Identifier: Apache-2.0
"""Workload A (Educational Laboratory): Programmable Pulse-Delay &
Logic-Analyzer Stimulus-Response Bench.

R1 Classification: REPRESENTABLE_ON_V1
R4 Provenance Tier: MODEL_SIMULATION (50 MHz flow target; 0 RTL changes)
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.assembler import CAPACITY, AssemblyError, assemble

from ..registry import WorkloadAdapter
from ..sim_bridge import (
    cross_verify_asm_program,
    cross_verify_raw_words,
    driven_high_runs,
)

HERE = Path(__file__).resolve().parent
ASM_PATH = HERE.parent / "firmware" / "edu_pulse_delay_bench.asm"

PIN_STIM_A = 0
PIN_STIM_B = 1
PIN_BENCH_CLK = 2
PIN_STATUS = 3
PIN_PROBE_TX = 4
PIN_PROBE_RX = 5
PIN_DUT_ECHO = 6
PIN_TRIG_IN = 7


def _dut_serial_reply_stimulus(
    reply_byte: int,
    first_clk_rise_edge: int,
    *,
    bit_period: int = 10,
) -> list[dict[str, int]]:
    """Build deterministic MSB-first DUT reply pulses on PROBE_RX (pin 5)."""
    pulses: list[dict[str, int]] = []
    for bit_idx in range(8):
        bit = (reply_byte >> (7 - bit_idx)) & 1
        if bit:
            rise = first_clk_rise_edge + bit_idx * bit_period
            pulses.append({
                "pin": PIN_PROBE_RX,
                "start_edge": rise - 1,
                "end_edge": rise + 3,
            })
    return pulses


def _build_scenarios() -> list[dict[str, Any]]:
    return [
        {
            "name": "nominal_stimulus_and_echo_pass",
            "description": (
                "Trigger arrives at edge 8; emits 12-clk STIM_A, 6-clk zero-overlap dead-time, "
                "12-clk STIM_B; DUT echoes at edge 50; shifts challenge TX0=0x5A while capturing "
                "DUT reply 0xC3 into RX; emits 1x 6-clk PASS status strobe."
            ),
            "tx0": 0x5A,
            "tx1": 0x00,
            "max_edges": 300,
            "stimulus": [
                {"pin": PIN_TRIG_IN, "start_edge": 8, "end_edge": 12},
                {"pin": PIN_DUT_ECHO, "start_edge": 50, "end_edge": 54},
                *_dut_serial_reply_stimulus(0xC3, first_clk_rise_edge=59),
            ],
            "expected": {
                "terminal_state": "HALTED",
                "stim_a_widths": [12],
                "stim_b_widths": [12],
                "deadtime_clocks": 6,
                "clk_pulse_count": 8,
                "clk_high_width": 5,
                "clk_period": 10,
                "challenge_tx_byte": 0x5A,
                "rx_result": 0xC3,
                "rx_valid": 1,
                "status_widths": [6],
            },
        },
        {
            "name": "reprogrammed_challenge_0xa5_rx_0x3c",
            "description": (
                "Same frozen binary reloaded with TX0=0xA5 (0 RTL / 0 program edits); "
                "shifts challenge 0xA5 and captures DUT reply 0x3C into RX."
            ),
            "tx0": 0xA5,
            "tx1": 0x00,
            "max_edges": 300,
            "stimulus": [
                {"pin": PIN_TRIG_IN, "start_edge": 10, "end_edge": 14},
                {"pin": PIN_DUT_ECHO, "start_edge": 52, "end_edge": 56},
                *_dut_serial_reply_stimulus(0x3C, first_clk_rise_edge=61),
            ],
            "expected": {
                "terminal_state": "HALTED",
                "stim_a_widths": [12],
                "stim_b_widths": [12],
                "deadtime_clocks": 6,
                "clk_pulse_count": 8,
                "clk_high_width": 5,
                "clk_period": 10,
                "challenge_tx_byte": 0xA5,
                "rx_result": 0x3C,
                "rx_valid": 1,
                "status_widths": [6],
            },
        },
        {
            "name": "trigger_timeout_fault",
            "description": (
                "TRIG_IN absent within 30-clock bound; suppresses STIM_A/STIM_B and BENCH_CLK, "
                "emits 2x 3-clk fault code on BENCH_STATUS, and releases all pins."
            ),
            "tx0": 0x5A,
            "tx1": 0x00,
            "max_edges": 200,
            "stimulus": [],
            "expected": {
                "terminal_state": "HALTED",
                "stim_a_widths": [],
                "stim_b_widths": [],
                "deadtime_clocks": None,
                "clk_pulse_count": 0,
                "clk_high_width": None,
                "clk_period": None,
                "challenge_tx_byte": None,
                "rx_result": 0x00,
                "rx_valid": 0,
                "status_widths": [3, 3],
            },
        },
        {
            "name": "dut_echo_timeout_fault",
            "description": (
                "TRIG_IN triggers STIM_A + dead-time + STIM_B, but DUT_ECHO_IN misses 24-clock "
                "deadline; suppresses probe clock and emits 3x 3-clk fault code on BENCH_STATUS."
            ),
            "tx0": 0x5A,
            "tx1": 0x00,
            "max_edges": 250,
            "stimulus": [
                {"pin": PIN_TRIG_IN, "start_edge": 8, "end_edge": 12},
            ],
            "expected": {
                "terminal_state": "HALTED",
                "stim_a_widths": [12],
                "stim_b_widths": [12],
                "deadtime_clocks": 6,
                "clk_pulse_count": 0,
                "clk_high_width": None,
                "clk_period": None,
                "challenge_tx_byte": None,
                "rx_result": 0x00,
                "rx_valid": 0,
                "status_widths": [3, 3, 3],
            },
        },
    ]


def _analyze_trace(py_run: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    trace = py_run["trace"]
    stim_a_runs = driven_high_runs(trace, PIN_STIM_A)
    stim_b_runs = driven_high_runs(trace, PIN_STIM_B)
    clk_runs = driven_high_runs(trace, PIN_BENCH_CLK)
    status_runs = driven_high_runs(trace, PIN_STATUS)

    stim_a_widths = [w for _, w in stim_a_runs]
    stim_b_widths = [w for _, w in stim_b_runs]
    status_widths = [w for _, w in status_runs]

    deadtime: int | None = None
    if stim_a_runs and stim_b_runs:
        deadtime = stim_b_runs[0][0] - (stim_a_runs[0][0] + stim_a_runs[0][1])

    overlap_detected = any(
        bool((row["oe"] & (1 << PIN_STIM_A)) and (row["out"] & (1 << PIN_STIM_A)))
        and bool((row["oe"] & (1 << PIN_STIM_B)) and (row["out"] & (1 << PIN_STIM_B)))
        for row in trace
    )
    input_pins_driven = any((row["oe"] & 0xE0) != 0 for row in trace)

    by_edge = {row["edge"]: row for row in trace}
    decoded_tx: int | None = None
    clk_periods: list[int] = []
    if clk_runs:
        clk_periods = [clk_runs[i + 1][0] - clk_runs[i][0] for i in range(len(clk_runs) - 1)]
        val = 0
        for rise_edge, _ in clk_runs:
            row = by_edge[rise_edge]
            if not (row["oe"] & (1 << PIN_PROBE_TX)):
                raise AssertionError(f"PROBE_TX not driven on BENCH_CLK rise edge {rise_edge}")
            val = (val << 1) | (1 if (row["out"] & (1 << PIN_PROBE_TX)) else 0)
        decoded_tx = val

    clk_high_ok = (
        all(w == expected["clk_high_width"] for _, w in clk_runs)
        if expected["clk_high_width"] is not None
        else len(clk_runs) == 0
    )
    clk_period_ok = (
        all(p == expected["clk_period"] for p in clk_periods)
        if expected["clk_period"] is not None
        else len(clk_periods) == 0
    )

    checks = {
        "terminal_state_match": py_run["terminal_state"] == expected["terminal_state"],
        "stim_a_widths_match": stim_a_widths == expected["stim_a_widths"],
        "stim_b_widths_match": stim_b_widths == expected["stim_b_widths"],
        "deadtime_match": deadtime == expected["deadtime_clocks"],
        "zero_stim_ab_overlap": not overlap_detected,
        "clk_pulse_count_match": len(clk_runs) == expected["clk_pulse_count"],
        "clk_duty_and_period_exact": clk_high_ok and clk_period_ok,
        "challenge_tx_byte_match": decoded_tx == expected["challenge_tx_byte"],
        "dut_rx_result_match": py_run["final_rx_result"] == expected["rx_result"],
        "dut_rx_valid_match": py_run["final_rx_valid"] == expected["rx_valid"],
        "status_code_widths_match": status_widths == expected["status_widths"],
        "final_pins_released": trace[-1]["oe"] == 0,
        "input_pins_never_driven": not input_pins_driven,
    }
    return {
        "stim_a_runs": [{"start_edge": s, "width_clocks": w} for s, w in stim_a_runs],
        "stim_b_runs": [{"start_edge": s, "width_clocks": w} for s, w in stim_b_runs],
        "deadtime_clocks": deadtime,
        "clk_pulse_count": len(clk_runs),
        "decoded_challenge_tx_hex": None if decoded_tx is None else f"0x{decoded_tx:02x}",
        "captured_dut_rx_hex": f"0x{py_run['final_rx_result']:02x}",
        "rx_valid": py_run["final_rx_valid"],
        "status_runs": [{"start_edge": s, "width_clocks": w} for s, w in status_runs],
        "final_uio_oe": trace[-1]["oe"],
        "checks": checks,
        "all_checks_passed": all(checks.values()),
    }


def _run_negative_controls() -> list[dict[str, Any]]:
    controls: list[dict[str, Any]] = []

    # Negative Control 1: Over-capacity (130 > 128 words) bench program rejected fail-closed by assembler
    over_cap_src = "\n".join(
        [".target od128-sram-v1"]
        + ["SET mask=0x01 value=0x01 oe=0x01"] * (CAPACITY + 1)
        + ["HALT"]
    )
    over_cap_rejected = False
    over_cap_msg = ""
    try:
        assemble(over_cap_src)
    except AssemblyError as exc:
        over_cap_rejected = True
        over_cap_msg = str(exc)
    controls.append({
        "control": "over_capacity_130_words_rejected",
        "expected": "AssemblyError fail-closed rejection (> 128 words)",
        "rejected": over_cap_rejected,
        "error_message": over_cap_msg,
        "ok": over_cap_rejected,
    })

    # Negative Control 2: Illegal raw SET instruction (reserved bits [29:24] != 0) traps into FAULTED on Py & JS
    ill_run = cross_verify_raw_words(
        ["01000000", "80000000"],
        [{"name": "illegal_set_reserved_bits", "max_edges": 10}],
    )
    pair = ill_run["paired_scenarios"][0]
    faulted_ok = (
        ill_run["all_bit_exact"]
        and pair["python"]["terminal_state"] == "FAULTED"
        and pair["node"]["terminal_state"] == "FAULTED"
        and pair["python"]["final_pc"] == 0
    )
    controls.append({
        "control": "illegal_reserved_set_traps_faulted_py_and_js",
        "expected": "Both Python and Node simulators enter FAULTED at pc=0 with bit-exact traces",
        "terminal_state_python": pair["python"]["terminal_state"],
        "terminal_state_node": pair["node"]["terminal_state"],
        "final_pc": pair["python"]["final_pc"],
        "bit_exact": ill_run["all_bit_exact"],
        "ok": faulted_ok,
    })
    return controls


class EduPulseDelayBenchWorkload(WorkloadAdapter):
    """Workload A: Educational Laboratory Pulse-Delay & Logic-Analyzer Bench."""

    workload_id = "WL_EDU_PULSE_DELAY_BENCH"
    domain = "educational_laboratory_timing_bench"
    title = "Educational Lab — Programmable Pulse-Delay & Logic-Analyzer Stimulus-Response Bench"
    r1_label = "REPRESENTABLE_ON_V1"
    provenance_tier = "MODEL_SIMULATION"
    distinctness_signature = (
        "dual-channel-deadtime-stimulus+dut-echo-watchdog+full-duplex-drive-sample-challenge-rx"
    )

    def execute(self) -> dict[str, Any]:
        scenarios = _build_scenarios()
        sim = cross_verify_asm_program(ASM_PATH, scenarios)

        scenario_reports: list[dict[str, Any]] = []
        all_scenarios_ok = sim["all_bit_exact"]
        for sc, pair in zip(scenarios, sim["paired_scenarios"]):
            py_r = pair["python"]
            js_r = pair["node"]
            analysis = _analyze_trace(py_r, sc["expected"])
            sc_ok = (
                pair["words_exact_match"]
                and pair["trace_bit_exact_match"]
                and analysis["all_checks_passed"]
            )
            if not sc_ok:
                all_scenarios_ok = False
            scenario_reports.append({
                "name": sc["name"],
                "description": sc["description"],
                "tx0_hex": f"0x{py_r['tx0']:02x}",
                "terminal_state": py_r["terminal_state"],
                "terminal_edge": py_r["terminal_edge"],
                "runtime_edges": py_r["runtime_edges"],
                "final_pc": py_r["final_pc"],
                "interface_id": py_r["interface_id"],
                "assembler_words_exact_match": pair["words_exact_match"],
                "sim_trace_bit_exact_match": pair["trace_bit_exact_match"],
                "trace_sha256_python": py_r["trace_sha256"],
                "trace_sha256_node": js_r["trace_sha256"],
                "analysis": analysis,
                "ok": sc_ok,
            })

        neg_controls = _run_negative_controls()
        all_neg_ok = all(nc["ok"] for nc in neg_controls)
        all_passed = all_scenarios_ok and all_neg_ok

        return {
            **self.metadata(),
            "execution_status": "PASS" if all_passed else "FAIL",
            "rtl_delta_lines": 0,
            "host_adapter_contract": None,
            "firmware": {
                "target": sim["target"],
                "interface_id": sim["interface_id"],
                "asm_path": sim["asm_path"],
                "source_sha256": sim["source_sha256"],
                "binary_sha256": sim["binary_sha256"],
                "word_count": sim["word_count"],
                "capacity_words": sim["capacity_words"],
                "utilization_pct": sim["utilization_pct"],
                "assembler_warnings": sim["assembler_warnings"],
                "backends_compared": sim["backends_compared"],
                "all_bit_exact": sim["all_bit_exact"],
            },
            "scenarios": scenario_reports,
            "negative_controls": neg_controls,
            "v1_boundary_notes": (
                "Single-shot bounded lab test executes completely on frozen v1.0.0 in 34/128 words "
                "(26.56%) with zero RTL changes, exact 6-clock zero-overlap dead-time, 50%-duty 5 MHz "
                "synchronous probe clock, and hardware RX byte capture. Multi-trial sweeps or waveform "
                "plotting require an external host harness between single-shot runs."
            ),
            "all_checks_passed": all_passed,
        }
