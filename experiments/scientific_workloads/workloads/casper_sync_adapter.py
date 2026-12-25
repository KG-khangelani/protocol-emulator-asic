# SPDX-License-Identifier: Apache-2.0
"""Workload B (Offline Scientific Sensor-Log / CASPER-Style Sync Adapter):
Bounded Sync-Strobe & 16-Bit Packet-Boundary Header Generator + Host Log Verifier.

R1 Classification: REPRESENTABLE_WITH_HOST_ADAPTER
R4 Provenance Tiers:
  - On-chip single-epoch firmware: MODEL_SIMULATION (0 RTL changes, <= 128 words)
  - Multi-epoch sensor-log verification adapter: OFFLINE_SYNTHETIC_FIXTURE
  - Live radio-astronomy FPGA / fabricated silicon: NOT_EVALUATED
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from ..registry import WorkloadAdapter
from ..sim_bridge import (
    cross_verify_asm_program,
    decode_serial_byte,
    driven_high_runs,
)

HERE = Path(__file__).resolve().parent
ASM_PATH = HERE.parent / "firmware" / "casper_sync_frame.asm"
FIXTURES_DIR = HERE.parent / "fixtures"

PIN_SYNC_STROBE = 0
PIN_FRAME_VALID = 1
PIN_SAMPLE_GATE = 2
PIN_EPOCH_STATUS = 3
PIN_FRAME_TX = 4
PIN_ARM_SYNC = 7

CASPER_LOG_SCHEMA = "casper-sync-log-v1"
CASPER_VERDICTS = (
    "SYNC_OK",
    "MISSING_SYNC_EPOCH",
    "CLOCK_SLIP_DETECTED",
    "FRAME_HEADER_MISMATCH",
    "SCHEMA_ERROR",
)
MAX_CASPER_EPOCH_SEQ = (1 << 32) - 1
# At the documented 100 ms cadence, this permits more than a day of missing
# epochs while rejecting implausible gaps before cadence arithmetic.
MAX_CASPER_EPOCH_GAP = 1_000_000


def _is_finite_int(val: Any) -> bool:
    return type(val) is int


def audit_casper_sensor_log(record: Any) -> dict[str, Any]:
    """Fail-closed offline host adapter auditing recorded multi-epoch CASPER-style sensor logs.

    Validates what frozen v1.0.0 cannot hold on-chip:
    - Multi-second monotonic cycle accounting across epochs (5,000,000 cycles = 100 ms/epoch)
    - Missing integration sync boundaries (epoch sequence gaps)
    - Integration cadence clock slips exceeding declared cycle tolerance
    - Per-epoch TX0/TX1 16-bit header consistency (TX0 must count epochs modulo 256) and
      sub-integration gate counts
    """
    if not isinstance(record, dict):
        return {"verdict": "SCHEMA_ERROR", "errors": ["Top-level record must be a JSON object"]}

    errors: list[str] = []
    if record.get("schema") != CASPER_LOG_SCHEMA:
        errors.append(f"Unexpected schema {record.get('schema')!r}; expected {CASPER_LOG_SCHEMA!r}")
    if record.get("provenance") != "OFFLINE_SYNTHETIC_FIXTURE":
        errors.append(f"Provenance must be 'OFFLINE_SYNTHETIC_FIXTURE', got {record.get('provenance')!r}")

    dataset_id = record.get("dataset_id")
    if not isinstance(dataset_id, str) or not dataset_id.strip():
        errors.append(f"dataset_id must be a non-empty string, got {dataset_id!r}")

    required_ints = (
        "clock_hz",
        "nominal_epoch_period_cycles",
        "max_cycle_slip",
        "expected_sub_gates_per_epoch",
        "expected_subband_mask",
    )
    for key in required_ints:
        val = record.get(key)
        if not _is_finite_int(val) or val < 0:
            errors.append(f"Field {key!r} must be a non-negative integer, got {val!r}")
    if _is_finite_int(record.get("clock_hz")) and record["clock_hz"] <= 0:
        errors.append("clock_hz must be > 0")
    if _is_finite_int(record.get("nominal_epoch_period_cycles")) and record["nominal_epoch_period_cycles"] <= 0:
        errors.append("nominal_epoch_period_cycles must be > 0")
    if _is_finite_int(record.get("expected_subband_mask")) and not (0 <= record["expected_subband_mask"] <= 255):
        errors.append("expected_subband_mask must be 0..255")

    epochs = record.get("epochs")
    if not isinstance(epochs, list) or len(epochs) < 2:
        errors.append("epochs must be a list with at least 2 entries")
        return {
            "dataset_id": record.get("dataset_id", "<unknown>"),
            "verdict": "SCHEMA_ERROR",
            "errors": errors,
        }

    prev_cycle: int | None = None
    prev_seq: int | None = None
    for idx, ep in enumerate(epochs):
        if not isinstance(ep, dict):
            errors.append(f"epochs[{idx}] must be an object")
            continue
        for f in ("epoch_seq", "tx0_epoch_id", "tx1_subband_mask", "sync_cycle", "sub_gate_count", "sync_strobe_clocks"):
            v = ep.get(f)
            if not _is_finite_int(v) or (isinstance(v, float) and not math.isfinite(v)):
                errors.append(f"epochs[{idx}].{f} must be an integer, got {v!r}")
        if not isinstance(ep.get("epoch_done"), bool):
            errors.append(f"epochs[{idx}].epoch_done must be boolean")
        if _is_finite_int(ep.get("tx0_epoch_id")) and not (0 <= ep["tx0_epoch_id"] <= 255):
            errors.append(f"epochs[{idx}].tx0_epoch_id out of 8-bit TX0 range (0..255): {ep['tx0_epoch_id']}")
        if _is_finite_int(ep.get("tx1_subband_mask")) and not (0 <= ep["tx1_subband_mask"] <= 255):
            errors.append(f"epochs[{idx}].tx1_subband_mask out of 8-bit TX1 range (0..255): {ep['tx1_subband_mask']}")
        if _is_finite_int(ep.get("sync_cycle")):
            if ep["sync_cycle"] < 0:
                errors.append(f"epochs[{idx}].sync_cycle must be >= 0")
            if prev_cycle is not None and ep["sync_cycle"] <= prev_cycle:
                errors.append(
                    f"epochs[{idx}].sync_cycle ({ep['sync_cycle']}) is not strictly monotonic after {prev_cycle}"
                )
            prev_cycle = ep["sync_cycle"]
        if _is_finite_int(ep.get("epoch_seq")):
            epoch_seq = ep["epoch_seq"]
            if epoch_seq < 0:
                errors.append(f"epochs[{idx}].epoch_seq must be >= 0")
            elif epoch_seq > MAX_CASPER_EPOCH_SEQ:
                errors.append(
                    f"epochs[{idx}].epoch_seq must be <= {MAX_CASPER_EPOCH_SEQ}"
                )
            else:
                if prev_seq is not None:
                    if epoch_seq <= prev_seq:
                        errors.append(
                            f"epochs[{idx}].epoch_seq ({epoch_seq}) is not strictly increasing after {prev_seq}"
                        )
                    elif epoch_seq - prev_seq > MAX_CASPER_EPOCH_GAP:
                        errors.append(
                            f"epochs[{idx}].epoch_seq gap after {prev_seq} exceeds "
                            f"{MAX_CASPER_EPOCH_GAP}: {epoch_seq - prev_seq}"
                        )
                prev_seq = epoch_seq

    if errors:
        return {
            "dataset_id": record.get("dataset_id", "<unknown>"),
            "verdict": "SCHEMA_ERROR",
            "errors": errors,
        }

    nominal_period = record["nominal_epoch_period_cycles"]
    max_slip = record["max_cycle_slip"]
    exp_gates = record["expected_sub_gates_per_epoch"]
    exp_mask = record["expected_subband_mask"]

    missing_epoch_ranges: list[dict[str, int]] = []
    missing_epoch_count = 0
    clock_slips: list[dict[str, int]] = []
    header_faults: list[dict[str, Any]] = []
    max_abs_slip = 0

    first = epochs[0]
    for idx, ep in enumerate(epochs):
        # TX0 carries the low 8 bits of a counter that advances with epoch_seq.
        exp_id = (first["tx0_epoch_id"] + ep["epoch_seq"] - first["epoch_seq"]) % 256
        if ep["tx0_epoch_id"] != exp_id or ep["tx1_subband_mask"] != exp_mask or ep["sub_gate_count"] != exp_gates or ep["sync_strobe_clocks"] != 8 or not ep["epoch_done"]:
            header_faults.append({
                "epoch_seq": ep["epoch_seq"],
                "tx0_epoch_id": ep["tx0_epoch_id"],
                "expected_tx0_epoch_id": exp_id,
                "tx1_subband_mask": ep["tx1_subband_mask"],
                "sub_gate_count": ep["sub_gate_count"],
                "sync_strobe_clocks": ep["sync_strobe_clocks"],
                "epoch_done": ep["epoch_done"],
            })
        if idx > 0:
            prev = epochs[idx - 1]
            seq_gap = ep["epoch_seq"] - prev["epoch_seq"]
            if seq_gap > 1:
                missing_count = seq_gap - 1
                missing_epoch_count += missing_count
                missing_epoch_ranges.append({
                    "start_epoch": prev["epoch_seq"] + 1,
                    "end_epoch": ep["epoch_seq"] - 1,
                    "count": missing_count,
                })
            expected_dt = seq_gap * nominal_period
            actual_dt = ep["sync_cycle"] - prev["sync_cycle"]
            slip = actual_dt - expected_dt
            if abs(slip) > max_abs_slip:
                max_abs_slip = abs(slip)
            if abs(slip) > max_slip:
                clock_slips.append({
                    "from_epoch": prev["epoch_seq"],
                    "to_epoch": ep["epoch_seq"],
                    "actual_cycles": actual_dt,
                    "expected_cycles": expected_dt,
                    "slip_cycles": slip,
                })

    if missing_epoch_count:
        verdict = "MISSING_SYNC_EPOCH"
    elif clock_slips:
        verdict = "CLOCK_SLIP_DETECTED"
    elif header_faults:
        verdict = "FRAME_HEADER_MISMATCH"
    else:
        verdict = "SYNC_OK"

    return {
        "dataset_id": record["dataset_id"],
        "verdict": verdict,
        "epoch_count": len(epochs),
        "span_cycles": epochs[-1]["sync_cycle"] - epochs[0]["sync_cycle"],
        "max_abs_slip_cycles": max_abs_slip,
        "missing_epoch_count": missing_epoch_count,
        "missing_epoch_ranges": missing_epoch_ranges,
        "clock_slips": clock_slips,
        "header_faults": header_faults,
        "errors": [],
    }


def _build_firmware_scenarios() -> list[dict[str, Any]]:
    return [
        {
            "name": "nominal_epoch_tx0_0x42_tx1_0xe7",
            "description": (
                "ARM_SYNC_IN arrives at edge 8; emits 8-clk SYNC_STROBE, 97-clk FRAME_VALID "
                "framing 16-bit TX0=0x42 | TX1=0xE7 via alternating SHIFT_BURST, 4x 4-clk "
                "SAMPLE_GATE pulses (20-clk cadence), and 4-clk EPOCH_DONE."
            ),
            "tx0": 0x42,
            "tx1": 0xE7,
            "max_edges": 300,
            "stimulus": [{"pin": PIN_ARM_SYNC, "start_edge": 8, "end_edge": 12}],
            "expected": {
                "terminal_state": "HALTED",
                "sync_widths": [8],
                "frame_valid_widths": [97],
                "decoded_tx0": 0x42,
                "decoded_tx1": 0xE7,
                "sample_gate_widths": [4, 4, 4, 4],
                "sample_gate_periods": [20, 20, 20],
                "status_widths": [4],
            },
        },
        {
            "name": "reprogrammed_epoch_tx0_0x43_tx1_0x99",
            "description": (
                "Same frozen binary reloaded with next-epoch ID TX0=0x43 and sub-band mask "
                "TX1=0x99 (0 RTL / 0 program edits) proving host-orchestrated multi-epoch stepping."
            ),
            "tx0": 0x43,
            "tx1": 0x99,
            "max_edges": 300,
            "stimulus": [{"pin": PIN_ARM_SYNC, "start_edge": 14, "end_edge": 18}],
            "expected": {
                "terminal_state": "HALTED",
                "sync_widths": [8],
                "frame_valid_widths": [97],
                "decoded_tx0": 0x43,
                "decoded_tx1": 0x99,
                "sample_gate_widths": [4, 4, 4, 4],
                "sample_gate_periods": [20, 20, 20],
                "status_widths": [4],
            },
        },
        {
            "name": "arm_sync_timeout_alarm",
            "description": (
                "ARM_SYNC_IN absent within 32-clock bound; suppresses SYNC_STROBE, FRAME_VALID, "
                "and SAMPLE_GATE; emits 1x 10-clk fault alarm on EPOCH_STATUS."
            ),
            "tx0": 0x42,
            "tx1": 0xE7,
            "max_edges": 150,
            "stimulus": [],
            "expected": {
                "terminal_state": "HALTED",
                "sync_widths": [],
                "frame_valid_widths": [],
                "decoded_tx0": None,
                "decoded_tx1": None,
                "sample_gate_widths": [],
                "sample_gate_periods": [],
                "status_widths": [10],
            },
        },
    ]


def _analyze_firmware_trace(py_run: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    trace = py_run["trace"]
    sync_runs = driven_high_runs(trace, PIN_SYNC_STROBE)
    fvalid_runs = driven_high_runs(trace, PIN_FRAME_VALID)
    sgate_runs = driven_high_runs(trace, PIN_SAMPLE_GATE)
    status_runs = driven_high_runs(trace, PIN_EPOCH_STATUS)

    decoded_tx0: int | None = None
    decoded_tx1: int | None = None
    if fvalid_runs:
        fv_start = fvalid_runs[0][0]
        decoded_tx0 = decode_serial_byte(trace, PIN_FRAME_TX, fv_start + 1, period=6, msb_first=True)
        decoded_tx1 = decode_serial_byte(trace, PIN_FRAME_TX, fv_start + 1 + 48, period=6, msb_first=True)

    sgate_periods = [sgate_runs[i + 1][0] - sgate_runs[i][0] for i in range(len(sgate_runs) - 1)]
    input_pins_driven = any((row["oe"] & 0xE0) != 0 for row in trace)

    checks = {
        "terminal_state_match": py_run["terminal_state"] == expected["terminal_state"],
        "sync_widths_match": [w for _, w in sync_runs] == expected["sync_widths"],
        "frame_valid_widths_match": [w for _, w in fvalid_runs] == expected["frame_valid_widths"],
        "decoded_tx0_match": decoded_tx0 == expected["decoded_tx0"],
        "decoded_tx1_match": decoded_tx1 == expected["decoded_tx1"],
        "sample_gate_widths_match": [w for _, w in sgate_runs] == expected["sample_gate_widths"],
        "sample_gate_periods_match": sgate_periods == expected["sample_gate_periods"],
        "status_widths_match": [w for _, w in status_runs] == expected["status_widths"],
        "final_pins_released": trace[-1]["oe"] == 0,
        "input_pins_never_driven": not input_pins_driven,
    }
    return {
        "sync_runs": [{"start_edge": s, "width_clocks": w} for s, w in sync_runs],
        "frame_valid_runs": [{"start_edge": s, "width_clocks": w} for s, w in fvalid_runs],
        "decoded_tx0_hex": None if decoded_tx0 is None else f"0x{decoded_tx0:02x}",
        "decoded_tx1_hex": None if decoded_tx1 is None else f"0x{decoded_tx1:02x}",
        "sample_gate_runs": [{"start_edge": s, "width_clocks": w} for s, w in sgate_runs],
        "sample_gate_periods_clocks": sgate_periods,
        "status_runs": [{"start_edge": s, "width_clocks": w} for s, w in status_runs],
        "final_uio_oe": trace[-1]["oe"],
        "checks": checks,
        "all_checks_passed": all(checks.values()),
    }


class CasperSyncAdapterWorkload(WorkloadAdapter):
    """Workload B: CASPER-Style Sync-Pulse & Packet-Boundary Sensor-Log Adapter."""

    workload_id = "WL_SCI_CASPER_SYNC_ADAPTER"
    domain = "scientific_sensor_sync_telemetry"
    title = "Offline Scientific Sensor-Log — CASPER-Style Sync-Pulse & Packet-Boundary Adapter"
    r1_label = "REPRESENTABLE_WITH_HOST_ADAPTER"
    provenance_tier = "MODEL_SIMULATION"
    distinctness_signature = (
        "casper-sync-strobe+16bit-alternating-tx0-tx1-frame-header+subgate-cadence+host-epoch-log-verifier"
    )

    def execute(self) -> dict[str, Any]:
        fw_scenarios = _build_firmware_scenarios()
        sim = cross_verify_asm_program(ASM_PATH, fw_scenarios)

        scenario_reports: list[dict[str, Any]] = []
        all_fw_ok = sim["all_bit_exact"]
        for sc, pair in zip(fw_scenarios, sim["paired_scenarios"]):
            py_r = pair["python"]
            js_r = pair["node"]
            analysis = _analyze_firmware_trace(py_r, sc["expected"])
            sc_ok = (
                pair["words_exact_match"]
                and pair["trace_bit_exact_match"]
                and analysis["all_checks_passed"]
            )
            if not sc_ok:
                all_fw_ok = False
            scenario_reports.append({
                "name": sc["name"],
                "description": sc["description"],
                "tx0_hex": f"0x{py_r['tx0']:02x}",
                "tx1_hex": f"0x{py_r['tx1']:02x}",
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

        # Offline host-side sensor-log verification (OFFLINE_SYNTHETIC_FIXTURE)
        fixture_specs = [
            ("casper_nominal.json", "SYNC_OK"),
            ("casper_missing_sync.json", "MISSING_SYNC_EPOCH"),
            ("casper_clock_slip.json", "CLOCK_SLIP_DETECTED"),
        ]
        log_reports: list[dict[str, Any]] = []
        all_logs_ok = True
        for fname, expected_verdict in fixture_specs:
            fpath = FIXTURES_DIR / fname
            raw = json.loads(fpath.read_text(encoding="utf-8"))
            audit = audit_casper_sensor_log(raw)
            ok = audit["verdict"] == expected_verdict
            if not ok:
                all_logs_ok = False
            log_reports.append({
                "fixture": f"experiments/scientific_workloads/fixtures/{fname}",
                "sha256": hashlib.sha256(fpath.read_bytes()).hexdigest(),
                "expected_verdict": expected_verdict,
                "actual_verdict": audit["verdict"],
                "audit": audit,
                "ok": ok,
            })

        # Negative controls: malformed log fixture + truncated/non-dict host log
        neg_path = FIXTURES_DIR / "casper_malformed_negative.json"
        neg_raw = json.loads(neg_path.read_text(encoding="utf-8"))
        neg_audit = audit_casper_sensor_log(neg_raw)
        neg_ok = neg_audit["verdict"] == "SCHEMA_ERROR" and len(neg_audit["errors"]) >= 2

        non_obj_audit = audit_casper_sensor_log(["not-an-object"])
        non_obj_ok = non_obj_audit["verdict"] == "SCHEMA_ERROR"

        negative_controls = [
            {
                "control": "malformed_sensor_log_out_of_range_tx0_and_non_monotonic_cycle",
                "fixture": "experiments/scientific_workloads/fixtures/casper_malformed_negative.json",
                "expected_verdict": "SCHEMA_ERROR",
                "actual_verdict": neg_audit["verdict"],
                "detected_errors": neg_audit["errors"],
                "ok": neg_ok,
            },
            {
                "control": "non_object_sensor_log_rejected_fail_closed",
                "expected_verdict": "SCHEMA_ERROR",
                "actual_verdict": non_obj_audit["verdict"],
                "detected_errors": non_obj_audit["errors"],
                "ok": non_obj_ok,
            },
        ]

        all_passed = all_fw_ok and all_logs_ok and all(nc["ok"] for nc in negative_controls)
        return {
            **self.metadata(),
            "execution_status": "PASS" if all_passed else "FAIL",
            "additional_provenance": [
                {
                    "scope": "host_offline_sensor_log_adapter",
                    "provenance_tier": "OFFLINE_SYNTHETIC_FIXTURE",
                    "execution_status": "PASS" if (all_logs_ok and neg_ok and non_obj_ok) else "FAIL",
                },
                {
                    "scope": "live_casper_fpga_or_fabricated_silicon",
                    "provenance_tier": "FABRICATED_SILICON",
                    "execution_status": "NOT_EVALUATED",
                },
            ],
            "rtl_delta_lines": 0,
            "host_adapter_contract": {
                "on_chip_scope": (
                    "Single integration-epoch deterministic 8-clock SYNC_STROBE, 16-bit TX0|TX1 "
                    "packet-boundary header via hardware alternating SHIFT_BURST, 4 evenly spaced "
                    "20-clock SAMPLE_GATE pulses, and bounded ARM_SYNC_IN timeout alarm in 24/128 words."
                ),
                "host_adapter_scope": (
                    "Multi-epoch monotonic wall-clock/cycle timekeeping across 100 ms+ spans "
                    "(5,000,000 cycles/epoch > v1.0.0's 65,535-cycle 16-bit WAIT limit), reloading "
                    "TX0 epoch IDs and re-arming the chip between epochs, buffering recorded sensor "
                    "bursts, and auditing missing syncs and clock slips offline."
                ),
            },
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
            "firmware_scenarios": scenario_reports,
            "host_adapter_log_fixtures": log_reports,
            "negative_controls": negative_controls,
            "all_checks_passed": all_passed,
        }
