# SPDX-License-Identifier: Apache-2.0
"""Pytest verification suite for G10: Multi-Domain Scientific/Educational Workloads & R5 v2 RFC.

Covers:
1. Positive end-to-end execution of all 3 distinct workloads & R5 RFC audit.
2. R1 classification taxonomy, zero-duplicate binary/ID/domain enforcement against G7/G8.
3. R2 pluggable WorkloadAdapter registration without editing runner code.
4. Bit-exact Python (od128_sim.py) <-> Node.js (od128_engine.mjs) trace parity.
5. Mandatory fail-closed negative controls (over-capacity, illegal opcodes, malformed
   host sensor logs, bad R1/R4 labels, fabricated-silicon status forgery, missing host contract).
6. Structural and evidentiary completeness of docs/research/v2-evolution-rfc.md.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.scientific_workloads.registry import (
    R1_CLASSIFICATION_LABELS,
    WorkloadAdapter,
    WorkloadRegistry,
    WorkloadValidationError,
    build_default_registry,
    load_v1_inventory_signatures,
    validate_workload_result,
)
from experiments.scientific_workloads.run_suite import (
    RFC_PATH,
    VALID_R5_RECOMMENDATIONS,
    audit_v2_rfc,
    run_suite,
)
from experiments.scientific_workloads import sim_bridge
from experiments.scientific_workloads.workloads.casper_sync_adapter import ASM_PATH, _build_firmware_scenarios
from experiments.scientific_workloads.workloads import (
    EduPulseDelayBenchWorkload,
    audit_casper_sensor_log,
    check_workload_feasibility_against_isa_spec,
)


@pytest.fixture(scope="module")
def suite_result() -> dict[str, Any]:
    return run_suite(write_evidence=False)


def test_g10_suite_passes_end_to_end(suite_result: dict[str, Any]) -> None:
    assert suite_result["status"] == "PASS_G10_WORKLOADS_AND_V2_RFC"
    assert suite_result["all_checks_passed"] is True
    assert suite_result["upstream_handoffs"]["all_upstream_done"] is True
    assert suite_result["production_lock"]["status"] == "PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM"
    assert suite_result["r1_summary"]["total_workloads_evaluated"] == 3
    assert suite_result["r1_summary"]["distinct_domains"] == 3
    assert suite_result["r1_summary"]["counts_by_r1_label"] == {
        "REPRESENTABLE_ON_V1": 1,
        "REPRESENTABLE_WITH_HOST_ADAPTER": 1,
        "UNSUPPORTED_BY_V1_ISA": 1,
        "INCONCLUSIVE": 0,
    }


def test_workload_a_educational_pulse_delay_bit_exact(suite_result: dict[str, Any]) -> None:
    wa = next(w for w in suite_result["workloads"] if w["workload_id"] == "WL_EDU_PULSE_DELAY_BENCH")
    assert wa["r1_label"] == "REPRESENTABLE_ON_V1"
    assert wa["execution_status"] == "PASS"
    assert wa["provenance_tier"] == "MODEL_SIMULATION"
    assert wa["rtl_delta_lines"] == 0
    assert 1 <= wa["firmware"]["word_count"] <= 128
    assert wa["firmware"]["all_bit_exact"] is True
    assert len(wa["scenarios"]) == 4

    by_name = {sc["name"]: sc for sc in wa["scenarios"]}
    assert by_name["nominal_stimulus_and_echo_pass"]["analysis"]["deadtime_clocks"] == 6
    assert by_name["nominal_stimulus_and_echo_pass"]["analysis"]["decoded_challenge_tx_hex"] == "0x5a"
    assert by_name["nominal_stimulus_and_echo_pass"]["analysis"]["captured_dut_rx_hex"] == "0xc3"
    assert by_name["nominal_stimulus_and_echo_pass"]["analysis"]["rx_valid"] == 1
    assert by_name["reprogrammed_challenge_0xa5_rx_0x3c"]["analysis"]["decoded_challenge_tx_hex"] == "0xa5"
    assert by_name["reprogrammed_challenge_0xa5_rx_0x3c"]["analysis"]["captured_dut_rx_hex"] == "0x3c"
    assert by_name["trigger_timeout_fault"]["analysis"]["status_runs"]
    assert [r["width_clocks"] for r in by_name["trigger_timeout_fault"]["analysis"]["status_runs"]] == [3, 3]
    assert [r["width_clocks"] for r in by_name["dut_echo_timeout_fault"]["analysis"]["status_runs"]] == [3, 3, 3]
    for sc in wa["scenarios"]:
        assert sc["sim_trace_bit_exact_match"] is True
        assert sc["trace_sha256_python"] == sc["trace_sha256_node"]
        assert sc["ok"] is True


def test_workload_b_casper_sync_adapter_and_host_logs(suite_result: dict[str, Any]) -> None:
    wb = next(w for w in suite_result["workloads"] if w["workload_id"] == "WL_SCI_CASPER_SYNC_ADAPTER")
    assert wb["r1_label"] == "REPRESENTABLE_WITH_HOST_ADAPTER"
    assert wb["execution_status"] == "PASS"
    assert wb["rtl_delta_lines"] == 0
    assert 1 <= wb["firmware"]["word_count"] <= 128
    assert wb["firmware"]["all_bit_exact"] is True
    assert wb["host_adapter_contract"]["on_chip_scope"]
    assert wb["host_adapter_contract"]["host_adapter_scope"]

    fw_by_name = {sc["name"]: sc for sc in wb["firmware_scenarios"]}
    assert fw_by_name["nominal_epoch_tx0_0x42_tx1_0xe7"]["analysis"]["decoded_tx0_hex"] == "0x42"
    assert fw_by_name["nominal_epoch_tx0_0x42_tx1_0xe7"]["analysis"]["decoded_tx1_hex"] == "0xe7"
    assert fw_by_name["reprogrammed_epoch_tx0_0x43_tx1_0x99"]["analysis"]["decoded_tx0_hex"] == "0x43"
    assert fw_by_name["reprogrammed_epoch_tx0_0x43_tx1_0x99"]["analysis"]["decoded_tx1_hex"] == "0x99"
    assert [r["width_clocks"] for r in fw_by_name["arm_sync_timeout_alarm"]["analysis"]["status_runs"]] == [10]
    for sc in wb["firmware_scenarios"]:
        assert sc["sim_trace_bit_exact_match"] is True
        assert sc["ok"] is True

    verdicts = {Path(fx["fixture"]).name: fx["actual_verdict"] for fx in wb["host_adapter_log_fixtures"]}
    assert verdicts == {
        "casper_nominal.json": "SYNC_OK",
        "casper_missing_sync.json": "MISSING_SYNC_EPOCH",
        "casper_clock_slip.json": "CLOCK_SLIP_DETECTED",
    }


def test_workload_c_hard_boundary_probe_obstructions(suite_result: dict[str, Any]) -> None:
    wc = next(w for w in suite_result["workloads"] if w["workload_id"] == "WL_BOUNDARY_CONTINUOUS_RING_STAMPER")
    assert wc["r1_label"] == "UNSUPPORTED_BY_V1_ISA"
    assert wc["execution_status"] == "FAIL"
    assert wc["all_checks_passed"] is True
    assert wc["isa_spec_feasibility_audit"]["feasible_on_v1"] is False
    obst_ids = {o["id"] for o in wc["obstructions"]}
    assert obst_ids == {
        "OBST_NO_MONOTONIC_COUNTER",
        "OBST_SINGLE_BYTE_RX_NO_FIFO",
        "OBST_SINGLE_SHOT_AND_LOAD_MODE_RESET",
        "OBST_T3_ABORT_COUPLING",
    }
    probes = {p["probe_id"]: p for p in wc["executable_boundary_probes"]}
    assert probes["PROBE_C1_WAIT_16BIT_HORIZON_OVERFLOW"]["rejected"] is True
    assert probes["PROBE_C2_WAIT_PIN_2B11_T3_OBSTRUCTION"]["terminal_state_python"] == "FAULTED"
    assert probes["PROBE_C2_WAIT_PIN_2B11_T3_OBSTRUCTION"]["bit_exact"] is True
    assert probes["PROBE_C3_STICKY_HALT_AND_LOAD_MODE_RESET_WIPE"]["edge6_tx0_write_pc_out_oe"] == [0, 0, 0]
    assert probes["PROBE_C3_STICKY_HALT_AND_LOAD_MODE_RESET_WIPE"]["bit_exact"] is True


def test_r2_custom_workload_adapter_plugs_in_cleanly() -> None:
    """R2 extensibility: a custom WorkloadAdapter registers and executes without editing runner code."""
    class CustomInconclusiveAnalogProbe(WorkloadAdapter):
        workload_id = "WL_CUSTOM_ANALOG_EYE_PROBE"
        domain = "custom_analog_signal_integrity_test"
        title = "Custom Analog Eye-Diagram Probe (Test Plugin)"
        r1_label = "INCONCLUSIVE"
        provenance_tier = "FPGA_SURROGATE"
        distinctness_signature = "custom-test-plugin-analog-eye-diagram"

        def execute(self) -> dict[str, Any]:
            return {
                **self.metadata(),
                "execution_status": "NOT_EVALUATED",
                "rtl_delta_lines": 0,
                "negative_controls": [{"control": "requires_oscilloscope", "ok": True}],
                "all_checks_passed": True,
            }

    reg = build_default_registry()
    reg.register(CustomInconclusiveAnalogProbe())
    assert len(reg.list_adapters()) == 4
    reports = reg.execute_all()
    custom = next(r for r in reports if r["workload_id"] == "WL_CUSTOM_ANALOG_EYE_PROBE")
    assert custom["r1_label"] == "INCONCLUSIVE"
    assert custom["execution_status"] == "NOT_EVALUATED"


def test_r1_rejects_duplicate_and_malformed_workloads() -> None:
    """Negative controls: reject renamed duplicates, G7 ID collisions, bad R1/R4 labels, and capacity violations."""
    reg = build_default_registry()

    # 1. Duplicate workload_id rejected
    with pytest.raises(WorkloadValidationError, match="Duplicate workload_id"):
        reg.register(EduPulseDelayBenchWorkload())

    # 2. Renamed duplicate reusing an existing distinctness_signature rejected
    class RenamedDuplicate(WorkloadAdapter):
        workload_id = "WL_RENAMED_CLONE"
        domain = "fake_new_domain"
        title = "Renamed Clone"
        r1_label = "REPRESENTABLE_ON_V1"
        provenance_tier = "MODEL_SIMULATION"
        distinctness_signature = EduPulseDelayBenchWorkload.distinctness_signature

        def execute(self) -> dict[str, Any]:
            return {}

    with pytest.raises(WorkloadValidationError, match="Duplicate distinctness_signature"):
        reg.register(RenamedDuplicate())

    # 3. Collision with G7 inventory workload_id rejected
    class G7Collider(WorkloadAdapter):
        workload_id = "W01_UART_8N1_TX_AND_BOUNDED_RX"
        domain = "colliding_domain"
        title = "Collider"
        r1_label = "REPRESENTABLE_ON_V1"
        provenance_tier = "MODEL_SIMULATION"
        distinctness_signature = "unique-collider-sig"

        def execute(self) -> dict[str, Any]:
            return {}

    with pytest.raises(WorkloadValidationError, match="collides with frozen G7 inventory"):
        reg.register(G7Collider())

    # 4. Duplicate binary_sha256 against G8 or G7 rejected fail-closed
    sigs = load_v1_inventory_signatures()
    any_g7_hash = next(iter(sigs["known_binary_hashes"]))
    bad_dup_report = {
        "workload_id": "WL_FAKE_DUP_BINARY",
        "domain": "fake_dom",
        "title": "Fake Dup Binary",
        "r1_label": "REPRESENTABLE_ON_V1",
        "execution_status": "PASS",
        "provenance_tier": "MODEL_SIMULATION",
        "distinctness_signature": "fake-sig",
        "rtl_delta_lines": 0,
        "firmware": {"word_count": 10, "all_bit_exact": True, "binary_sha256": any_g7_hash},
        "negative_controls": [{"control": "x", "ok": True}],
        "all_checks_passed": True,
    }
    with pytest.raises(WorkloadValidationError, match="duplicates existing workload"):
        validate_workload_result(bad_dup_report, existing_binary_hashes=sigs["known_binary_hashes"])

    # 5. Over-capacity (>128 words) claiming REPRESENTABLE_ON_V1 rejected
    over_cap = copy.deepcopy(bad_dup_report)
    over_cap["firmware"]["binary_sha256"] = "0" * 64
    over_cap["firmware"]["word_count"] = 129
    with pytest.raises(WorkloadValidationError, match="word_count must be 1..128"):
        validate_workload_result(over_cap)

    # 6. FABRICATED_SILICON claiming PASS rejected fail-closed (R4 hygiene)
    fab_forgery = copy.deepcopy(bad_dup_report)
    fab_forgery["firmware"]["binary_sha256"] = "1" * 64
    fab_forgery["provenance_tier"] = "FABRICATED_SILICON"
    fab_forgery["execution_status"] = "PASS"
    with pytest.raises(WorkloadValidationError, match="FABRICATED_SILICON must remain NOT_EVALUATED"):
        validate_workload_result(fab_forgery)

    # 7. REPRESENTABLE_WITH_HOST_ADAPTER without host_adapter_contract rejected
    no_contract = copy.deepcopy(bad_dup_report)
    no_contract["firmware"]["binary_sha256"] = "2" * 64
    no_contract["r1_label"] = "REPRESENTABLE_WITH_HOST_ADAPTER"
    with pytest.raises(WorkloadValidationError, match="host_adapter_contract"):
        validate_workload_result(no_contract)

    # 8. Invalid R1 label rejected
    bad_r1 = copy.deepcopy(bad_dup_report)
    bad_r1["r1_label"] = "PARTIALLY_SUPPORTED"
    assert bad_r1["r1_label"] not in R1_CLASSIFICATION_LABELS
    with pytest.raises(WorkloadValidationError, match="invalid R1 label"):
        validate_workload_result(bad_r1)


def test_casper_host_adapter_rejects_malformed_inputs() -> None:
    """Negative controls for Workload B offline sensor-log adapter."""
    assert audit_casper_sensor_log(None)["verdict"] == "SCHEMA_ERROR"
    assert audit_casper_sensor_log({"schema": "wrong"})["verdict"] == "SCHEMA_ERROR"

    # Frame header mismatch (wrong subband mask) caught cleanly
    bad_header = {
        "schema": "casper-sync-log-v1",
        "dataset_id": "test-bad-header",
        "provenance": "OFFLINE_SYNTHETIC_FIXTURE",
        "clock_hz": 50000000,
        "nominal_epoch_period_cycles": 5000000,
        "max_cycle_slip": 25,
        "expected_sub_gates_per_epoch": 4,
        "expected_subband_mask": 231,
        "epochs": [
            {"epoch_seq": 0, "tx0_epoch_id": 1, "tx1_subband_mask": 231, "sync_cycle": 0, "sub_gate_count": 4, "sync_strobe_clocks": 8, "epoch_done": True},
            {"epoch_seq": 1, "tx0_epoch_id": 2, "tx1_subband_mask": 0, "sync_cycle": 5000000, "sub_gate_count": 4, "sync_strobe_clocks": 8, "epoch_done": True},
        ],
    }
    res = audit_casper_sensor_log(bad_header)
    assert res["verdict"] == "FRAME_HEADER_MISMATCH"
    assert len(res["header_faults"]) == 1

    # A small accepted gap is summarized without allocating every missing ID.
    bounded_gap = copy.deepcopy(bad_header)
    bounded_gap["epochs"][1]["epoch_seq"] = 4
    bounded_gap["epochs"][1]["sync_cycle"] = 20000000
    bounded_gap["epochs"][1]["tx1_subband_mask"] = 231
    gap_res = audit_casper_sensor_log(bounded_gap)
    assert gap_res["verdict"] == "MISSING_SYNC_EPOCH"
    assert gap_res["missing_epoch_count"] == 3
    assert gap_res["missing_epoch_ranges"] == [
        {"start_epoch": 1, "end_epoch": 3, "count": 3}
    ]
    assert "missing_epochs" not in gap_res

    # Tiny input with a huge gap fails before cadence arithmetic or allocation.
    huge_gap = copy.deepcopy(bad_header)
    huge_gap["epochs"][1]["epoch_seq"] = 4_000_000_000
    huge_gap_res = audit_casper_sensor_log(huge_gap)
    assert huge_gap_res["verdict"] == "SCHEMA_ERROR"
    assert any("gap" in error and "exceeds" in error for error in huge_gap_res["errors"])

    overwide_epoch = copy.deepcopy(bad_header)
    overwide_epoch["epochs"][1]["epoch_seq"] = 1 << 32
    overwide_res = audit_casper_sensor_log(overwide_epoch)
    assert overwide_res["verdict"] == "SCHEMA_ERROR"
    assert any("epoch_seq must be <=" in error for error in overwide_res["errors"])


@pytest.mark.parametrize("dataset_id", [None, "", "  ", 7])
def test_casper_log_without_a_usable_dataset_id_is_a_schema_error(dataset_id: Any) -> None:
    log = json.loads((ROOT / "experiments/scientific_workloads/fixtures/casper_nominal.json").read_text(encoding="utf-8"))
    if dataset_id is None:
        del log["dataset_id"]
    else:
        log["dataset_id"] = dataset_id
    result = audit_casper_sensor_log(log)
    assert result["verdict"] == "SCHEMA_ERROR"
    assert any("dataset_id" in error for error in result["errors"])


def test_casper_epoch_id_must_count_epochs_modulo_256() -> None:
    log = json.loads((ROOT / "experiments/scientific_workloads/fixtures/casper_nominal.json").read_text(encoding="utf-8"))
    repeated = copy.deepcopy(log)
    repeated["epochs"][2]["tx0_epoch_id"] = repeated["epochs"][1]["tx0_epoch_id"]
    result = audit_casper_sensor_log(repeated)
    assert result["verdict"] == "FRAME_HEADER_MISMATCH"
    assert [fault["epoch_seq"] for fault in result["header_faults"]] == [repeated["epochs"][2]["epoch_seq"]]

    for index, epoch in enumerate(log["epochs"]):
        epoch["tx0_epoch_id"] = (255 + index) % 256
    assert audit_casper_sensor_log(log)["verdict"] == "SYNC_OK"


@pytest.mark.parametrize("change", [lambda r: r.pop(), lambda r: r.reverse(), lambda r: r.append(r[0])])
@pytest.mark.parametrize("raw", [False, True])
def test_simulator_comparison_rejects_a_different_scenario_list(monkeypatch: pytest.MonkeyPatch, change, raw) -> None:
    real = sim_bridge.subprocess.run

    def altered(*args, **kwargs):
        proc = real(*args, **kwargs)
        payload = json.loads(proc.stdout)
        change(payload["results"])
        proc.stdout = json.dumps(payload)
        return proc

    monkeypatch.setattr(sim_bridge.subprocess, "run", altered)
    scenarios = _build_firmware_scenarios()
    with pytest.raises(ValueError, match="Node returned"):
        if raw:
            sim_bridge.cross_verify_raw_words(["80000000"], scenarios)
        else:
            sim_bridge.cross_verify_asm_program(ASM_PATH, scenarios)


def test_isa_feasibility_checker_discriminates_bounded_vs_unbounded() -> None:
    bounded = check_workload_feasibility_against_isa_spec({
        "monotonic_counter_bits": 0,
        "rx_ring_buffer_bytes": 1,
        "continuous_autonomous_rearm_without_reset": False,
        "non_aborting_in_loop_waitpin": False,
    })
    assert bounded["feasible_on_v1"] is True
    assert bounded["recommended_r1_label"] == "REPRESENTABLE_ON_V1"

    unbounded = check_workload_feasibility_against_isa_spec({
        "monotonic_counter_bits": 32,
        "rx_ring_buffer_bytes": 8,
        "continuous_autonomous_rearm_without_reset": True,
        "non_aborting_in_loop_waitpin": True,
    })
    assert unbounded["feasible_on_v1"] is False
    assert unbounded["recommended_r1_label"] == "UNSUPPORTED_BY_V1_ISA"
    assert unbounded["violation_count"] == 4


def test_v2_evolution_rfc_completeness_and_negative_control(tmp_path: Path) -> None:
    audit = audit_v2_rfc(RFC_PATH)
    assert audit["ok"] is True
    assert audit["r5_recommendation"] in VALID_R5_RECOMMENDATIONS
    assert audit["r5_recommendation"] == "PROPOSE_BOUNDED_V2_BRANCH"
    assert audit["missing_markers"] == []

    # Negative control: incomplete RFC missing recommendation/gates fails audit
    bad_rfc = tmp_path / "bad_rfc.md"
    bad_rfc.write_text("# Incomplete RFC\nNo recommendation here.\n", encoding="utf-8", newline="\n")
    bad_audit = audit_v2_rfc(bad_rfc)
    assert bad_audit["ok"] is False
    assert len(bad_audit["errors"]) >= 2
