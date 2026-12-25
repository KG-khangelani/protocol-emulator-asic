# SPDX-License-Identifier: Apache-2.0
"""Track 2 frozen v1.0.0 optical-witness trigger verification & dual-simulator parity.

Assembles experiments/astronomy_timestamp/optical_witness_trigger.asm with
tools/assembler.py (<= 128 words, zero RTL changes), runs four deterministic
trigger/timeout/reprogramming scenarios on Python tools/od128_sim.py, independently
cross-checks bit-exact cycle-by-cycle pin traces against Node.js
web/src/studio/od128_engine.mjs, and validates all optical pulse/tag/alarm invariants.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.assembler import CAPACITY, TARGET, assemble
from tools.od128_sim import FAULTED, HALTED, STATE_NAMES, Od128Chip

HERE = Path(__file__).resolve().parent
ASM_PATH = HERE / "optical_witness_trigger.asm"
NODE_RUNNER = HERE / "track2_sim_cross_check.mjs"

PIN_LED = 0
PIN_ARMED = 1
PIN_DONE = 2
PIN_ALARM = 3
PIN_TAG = 4
PIN_SHUTTER = 6
PIN_PPS = 7

DEFAULT_SCENARIOS: list[dict[str, Any]] = [
    {
        "name": "trigger_matched_default_tx0",
        "description": "GPS 1PPS arrives at edge 10 and shutter gate at edge 18; emits 3 LED pulses + 0xA5 tag + WITNESS_DONE.",
        "tx0": 0xA5,
        "tx1": 0x00,
        "max_edges": 300,
        "stimulus": [
            {"pin": PIN_PPS, "start_edge": 10, "end_edge": 14},
            {"pin": PIN_SHUTTER, "start_edge": 18, "end_edge": 22},
        ],
        "expected": {
            "terminal_state": "HALTED",
            "led_pulse_widths": [10, 10, 10],
            "led_low_gaps": [10, 10],
            "tag_byte": 0xA5,
            "done_pulse_widths": [4],
            "alarm_pulse_widths": [],
        },
    },
    {
        "name": "pps_timeout_no_trigger",
        "description": "GPS 1PPS never arrives within 40-clock bound; emits 1x 8-clock TIMEOUT_ALARM and zero LED pulses.",
        "tx0": 0xA5,
        "tx1": 0x00,
        "max_edges": 300,
        "stimulus": [],
        "expected": {
            "terminal_state": "HALTED",
            "led_pulse_widths": [],
            "led_low_gaps": [],
            "tag_byte": None,
            "done_pulse_widths": [],
            "alarm_pulse_widths": [8],
        },
    },
    {
        "name": "shutter_timeout_after_pps",
        "description": "GPS 1PPS arrives at edge 10 but camera shutter never opens within 20-clock bound; emits 2x 4-clock TIMEOUT_ALARM and zero LED pulses.",
        "tx0": 0xA5,
        "tx1": 0x00,
        "max_edges": 300,
        "stimulus": [
            {"pin": PIN_PPS, "start_edge": 10, "end_edge": 14},
        ],
        "expected": {
            "terminal_state": "HALTED",
            "led_pulse_widths": [],
            "led_low_gaps": [],
            "tag_byte": None,
            "done_pulse_widths": [],
            "alarm_pulse_widths": [4, 4],
        },
    },
    {
        "name": "reprogrammed_witness_tag_0x5c",
        "description": "Same frozen assembled program reloaded via public pins with TX0=0x5C (zero RTL/binary change).",
        "tx0": 0x5C,
        "tx1": 0x00,
        "max_edges": 300,
        "stimulus": [
            {"pin": PIN_PPS, "start_edge": 12, "end_edge": 16},
            {"pin": PIN_SHUTTER, "start_edge": 20, "end_edge": 24},
        ],
        "expected": {
            "terminal_state": "HALTED",
            "led_pulse_widths": [10, 10, 10],
            "led_low_gaps": [10, 10],
            "tag_byte": 0x5C,
            "done_pulse_widths": [4],
            "alarm_pulse_widths": [],
        },
    },
]


def _uio_in_for_edge(edge: int, stimulus: list[dict[str, int]], idle_inputs: int) -> int:
    val = idle_inputs & 0xFF
    for pulse in stimulus:
        if pulse["start_edge"] <= edge <= pulse["end_edge"]:
            val |= 1 << pulse["pin"]
    return val & 0xFF


def _driven_high_runs(trace: list[dict[str, int]], pin: int) -> list[tuple[int, int]]:
    """Return list of (start_edge, width_clocks) for intervals where pin is driven HIGH (oe=1 and out=1)."""
    mask = 1 << pin
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for row in trace:
        high = bool((row["oe"] & mask) and (row["out"] & mask))
        if high and start is None:
            start = row["edge"]
        elif not high and start is not None:
            runs.append((start, row["edge"] - start))
            start = None
    if start is not None:
        runs.append((start, trace[-1]["edge"] - start + 1))
    return runs


def _decode_msb_tag(trace: list[dict[str, int]], start_edge: int, period: int = 8) -> int:
    """Decode an 8-bit MSB-first serial tag on PIN_TAG starting at start_edge, verifying uniform bit hold."""
    by_edge = {row["edge"]: row for row in trace}
    mask = 1 << PIN_TAG
    byte_val = 0
    for bit_idx in range(8):
        samples = []
        for offset in range(period):
            row = by_edge[start_edge + bit_idx * period + offset]
            if not (row["oe"] & mask):
                raise AssertionError(f"TAG_TX_OUT not driven at edge {row['edge']}")
            samples.append(1 if (row["out"] & mask) else 0)
        if len(set(samples)) != 1:
            raise AssertionError(f"Non-uniform TAG bit {bit_idx} samples: {samples}")
        byte_val = (byte_val << 1) | samples[0]
    return byte_val


def _analyze_trace(trace: list[dict[str, int]], expected: dict[str, Any]) -> dict[str, Any]:
    led_runs = _driven_high_runs(trace, PIN_LED)
    done_runs = _driven_high_runs(trace, PIN_DONE)
    alarm_runs = _driven_high_runs(trace, PIN_ALARM)
    armed_runs = _driven_high_runs(trace, PIN_ARMED)

    led_widths = [w for _, w in led_runs]
    led_low_gaps = [
        led_runs[i + 1][0] - (led_runs[i][0] + led_runs[i][1])
        for i in range(len(led_runs) - 1)
    ]
    done_widths = [w for _, w in done_runs]
    alarm_widths = [w for _, w in alarm_runs]

    decoded_tag: int | None = None
    tag_start_edge: int | None = None
    if len(led_runs) == 3:
        # 3rd LED pulse ends at last_high_end; 10-clock LOW completes, then SHIFT_BURST begins
        tag_start_edge = led_runs[-1][0] + led_runs[-1][1] + 10
        decoded_tag = _decode_msb_tag(trace, tag_start_edge, period=8)

    final_oe = trace[-1]["oe"]
    # Verify inputs pins 5,6,7 are never driven by chip during execution
    input_pins_driven = any((row["oe"] & 0xE0) != 0 for row in trace)

    checks = {
        "led_widths_match": led_widths == expected["led_pulse_widths"],
        "led_low_gaps_match": led_low_gaps == expected["led_low_gaps"],
        "tag_byte_match": decoded_tag == expected["tag_byte"],
        "done_widths_match": done_widths == expected["done_pulse_widths"],
        "alarm_widths_match": alarm_widths == expected["alarm_pulse_widths"],
        "final_pins_released": final_oe == 0,
        "input_pins_never_driven": not input_pins_driven,
        "armed_asserted_at_start": len(armed_runs) == 1 and armed_runs[0][0] == 1,
    }

    return {
        "led_runs": [{"start_edge": s, "width_clocks": w} for s, w in led_runs],
        "led_low_gaps_clocks": led_low_gaps,
        "tag_start_edge": tag_start_edge,
        "decoded_tag_hex": None if decoded_tag is None else f"0x{decoded_tag:02x}",
        "done_runs": [{"start_edge": s, "width_clocks": w} for s, w in done_runs],
        "alarm_runs": [{"start_edge": s, "width_clocks": w} for s, w in alarm_runs],
        "final_uio_oe": final_oe,
        "checks": checks,
        "all_checks_passed": all(checks.values()),
    }


def run_python_scenario(image: dict[str, Any], scenario: dict[str, Any]) -> dict[str, Any]:
    tx0 = scenario.get("tx0", image["payloads"]["TX0"]) & 0xFF
    tx1 = scenario.get("tx1", image["payloads"]["TX1"]) & 0xFF
    chip = Od128Chip()
    load_steps = chip.load_program(image, payloads={"TX0": tx0, "TX1": tx1})

    rows: list[dict[str, int]] = []
    halt_edge: int | None = None
    halted_seen = 0
    max_edges = int(scenario.get("max_edges", 500))
    for edge in range(1, max_edges + 1):
        pad_in = _uio_in_for_edge(edge, scenario.get("stimulus", []), image["idle_inputs"])
        out = chip.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=pad_in)
        rows.append({
            "edge": edge,
            "in": pad_in,
            "out": out["uio_out"],
            "oe": out["uio_oe"],
            "status": out["uo_out"],
            "pc": chip.pc,
            "state": chip.state,
        })
        if chip.state in (HALTED, FAULTED):
            if halt_edge is None:
                halt_edge = edge
            halted_seen += 1
            if halted_seen >= 4:
                break

    trace_canonical = json.dumps(rows, separators=(",", ":"))
    trace_sha256 = hashlib.sha256(trace_canonical.encode("utf-8")).hexdigest()
    return {
        "name": scenario["name"],
        "tx0": tx0,
        "tx1": tx1,
        "words": image["words"],
        "word_count": len(image["words"]),
        "load_steps": load_steps,
        "runtime_edges": len(rows),
        "terminal_edge": halt_edge,
        "terminal_state": STATE_NAMES[chip.state],
        "final_pc": chip.pc,
        "interface_id": f"0x{chip.read_runtime_register(7):02x}",
        "trace_sha256": trace_sha256,
        "trace": rows,
    }


def run_track2_verification(
    asm_path: Path = ASM_PATH,
    scenarios: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble and cross-verify Track 2 optical-witness trigger on Python & Node simulators."""
    scenarios = DEFAULT_SCENARIOS if scenarios is None else scenarios
    asm_source = asm_path.read_text(encoding="utf-8")
    image = assemble(asm_source)

    if len(image["words"]) > CAPACITY:
        raise ValueError(f"Program exceeds {CAPACITY} words")

    py_results = [run_python_scenario(image, sc) for sc in scenarios]

    rel_asm = asm_path.resolve().relative_to(ROOT).as_posix()
    node_req = json.dumps({"asm_path": rel_asm, "scenarios": scenarios})
    proc = subprocess.run(
        ["node", str(NODE_RUNNER)],
        input=node_req,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    node_payload = json.loads(proc.stdout)
    js_results = node_payload["results"]
    names = [sc["name"] for sc in scenarios]
    node_names = [r["name"] for r in js_results]
    if not names or names != node_names:
        raise ValueError(f"Python ran scenarios {names}, Node returned {node_names}")

    scenario_reports: list[dict[str, Any]] = []
    all_ok = True
    for sc, py_r, js_r in zip(scenarios, py_results, js_results, strict=True):
        words_match = py_r["words"] == js_r["words"]
        trace_exact = py_r["trace"] == js_r["trace"] and py_r["trace_sha256"] == js_r["trace_sha256"]
        terminal_match = (
            py_r["terminal_state"] == js_r["terminal_state"] == sc["expected"]["terminal_state"]
            and py_r["terminal_edge"] == js_r["terminal_edge"]
            and py_r["final_pc"] == js_r["final_pc"]
        )
        analysis = _analyze_trace(py_r["trace"], sc["expected"])
        sc_ok = words_match and trace_exact and terminal_match and analysis["all_checks_passed"]
        if not sc_ok:
            all_ok = False
        scenario_reports.append({
            "name": sc["name"],
            "description": sc["description"],
            "tx0_hex": f"0x{py_r['tx0']:02x}",
            "terminal_state": py_r["terminal_state"],
            "terminal_edge": py_r["terminal_edge"],
            "runtime_edges": py_r["runtime_edges"],
            "final_pc": py_r["final_pc"],
            "interface_id": py_r["interface_id"],
            "assembler_words_exact_match": words_match,
            "sim_trace_bit_exact_match": trace_exact,
            "trace_sha256_python": py_r["trace_sha256"],
            "trace_sha256_node": js_r["trace_sha256"],
            "analysis": analysis,
            "ok": sc_ok,
        })

    return {
        "provenance": "MODEL_SIMULATION",
        "target": TARGET,
        "interface_id": "0x22",
        "asm_path": rel_asm,
        "source_sha256": image["source_sha256"],
        "binary_sha256": image["binary_sha256"],
        "word_count": len(image["words"]),
        "capacity_words": CAPACITY,
        "utilization_pct": round(100.0 * len(image["words"]) / CAPACITY, 2),
        "assembler_warnings": image["warnings"],
        "rtl_files_modified": 0,
        "backends_compared": ["tools/od128_sim.py", "web/src/studio/od128_engine.mjs"],
        "scenarios": scenario_reports,
        "all_scenarios_passed": all_ok and len(image["warnings"]) == 0,
        "v1_substrate_boundary": {
            "REPRESENTABLE_ON_V1": [
                "Bounded GPS-1PPS + camera-shutter gated optical LED calibration flash sequence (10-clk HIGH / 10-clk LOW, 0-cycle jitter at 50 MHz flow target)",
                "Bounded timeout alarm differentiation (1x 8-clk pulse for absent GPS 1PPS; 2x 4-clk pulse for absent shutter gate)",
                "Reprogrammable 8-bit serial witness event tag via TX0 without RTL or program-binary edits",
            ],
            "REPRESENTABLE_WITH_HOST_ADAPTER": [
                "Multi-exposure calibration campaigns where host MCU/PC reloads TX0 event tags and re-arms chip between exposures while recording host UTC metadata",
            ],
            "UNSUPPORTED_BY_V1_ISA": [
                "Long-duration monotonic UTC wall-clock timekeeping (no free-running 32/64-bit hardware timestamp counter; WAIT is 16-bit max 65,536 cycles = 1.31 ms at 50 MHz)",
                "Continuous streaming multi-frame capture/re-arming without host reload (1-byte RX register, no FIFO/DMA, single-shot HALT boundary)",
                "FITS header parsing, CSV/JSON log ingestion, and floating-point OLS drift regression (no ALU, memory indexing, or FP support; belongs in Track 1 software)",
                "In-loop non-aborting timeout polling (T3 Abort-Coupling Obstruction documented in E0075)",
            ],
        },
    }


if __name__ == "__main__":
    summary = run_track2_verification()
    print(json.dumps(summary, indent=2))
    raise SystemExit(0 if summary["all_scenarios_passed"] else 1)
