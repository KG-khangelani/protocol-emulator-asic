# SPDX-License-Identifier: Apache-2.0
"""Workload C (Hard Architectural Boundary Probe):
Continuous Autonomous Rearming + Multi-Event Monotonic Ring-Buffer Stamper.

R1 Classification: UNSUPPORTED_BY_V1_ISA
R4 Provenance Tier: MODEL_SIMULATION (execution_status = FAIL — falsified on v1.0.0)

Combines:
1. Machine-checked architectural feasibility audit directly against G9's frozen
   docs/specs/od128-isa-reference-v1.json (interface 0x22).
2. Live executable dual-simulator boundary probes (tools/od128_sim.py and
   web/src/studio/od128_engine.mjs) demonstrating every concrete failure mode:
   - Probe C1: 16-bit WAIT horizon overflow (100,000 cycles = 2.0 ms @ 50 MHz -> AssemblyError)
   - Probe C2: WAIT_PIN[25:24]=2'b11 non-aborting branch obstruction -> FAULTED at pc=0 (T3)
   - Probe C3: HALT sticky terminal state + load_mode=1 forcing engine_rst_n=0 state wipe
     + single-byte RX register overwrite (zero multi-event ring buffer)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools.assembler import AssemblyError, assemble

from ..registry import ISA_SPEC_PATH, WorkloadAdapter
from ..sim_bridge import cross_verify_raw_words

ROOT = Path(__file__).resolve().parents[3]


def check_workload_feasibility_against_isa_spec(
    requirements: dict[str, Any],
    isa_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Check declarative hardware requirements against frozen od128-isa-reference-v1.json."""
    spec = (
        json.loads(ISA_SPEC_PATH.read_text(encoding="utf-8"))
        if isa_spec is None
        else isa_spec
    )
    hw = spec["hardware_parameters"]
    engine_regs = {r["name"]: r for r in spec["architectural_state"]["engine_registers"]}
    data_regs = {r["name"]: r for r in spec["architectural_state"]["data_store_registers"]}
    instrs = {ins["mnemonic"]: ins for ins in spec["instructions"]}

    wait_max_cycles = next(
        f["max"] for f in instrs["WAIT"]["fields"] if f["name"] == "cycles"
    )
    has_monotonic_counter = any(
        "monotonic" in r["name"] or "timestamp" in r["name"]
        for r in spec["architectural_state"]["engine_registers"]
    )
    rx_capacity_bytes = int(hw["rx_result_bytes"])
    tx_capacity_bytes = int(hw["tx_payload_bytes"])
    illegal_ids = {item["id"]: item for item in spec["reserved_and_illegal_encodings"]}

    violations: list[dict[str, Any]] = []

    req_counter_bits = int(requirements.get("monotonic_counter_bits", 0))
    if req_counter_bits > 0 and not has_monotonic_counter:
        violations.append({
            "id": "OBST_NO_MONOTONIC_COUNTER",
            "requirement": f"Free-running {req_counter_bits}-bit monotonic cycle timestamp counter",
            "v1_hardware_fact": (
                f"0 monotonic timestamp registers in od128-isa-reference-v1.json; "
                f"WAIT/WAIT_PIN max countdown is 16-bit ({wait_max_cycles} cycles = "
                f"{(wait_max_cycles + 1) / hw['clock_target_hz'] * 1000.0:.3f} ms @ 50 MHz) "
                "and wait_left is neither free-running nor host-readable."
            ),
            "upstream_citations": ["G7:W18", "G8:Track2", "G9:od128-isa-reference-v1.json"],
        })

    req_rx_buf = int(requirements.get("rx_ring_buffer_bytes", 0))
    if req_rx_buf > rx_capacity_bytes:
        violations.append({
            "id": "OBST_SINGLE_BYTE_RX_NO_FIFO",
            "requirement": f"On-chip multi-event ring buffer >= {req_rx_buf} bytes",
            "v1_hardware_fact": (
                f"rx_result_bytes={rx_capacity_bytes} ({list(data_regs.keys())}), "
                f"tx_payload_bytes={tx_capacity_bytes}, FIFO depth=0, DMA=none; "
                "new 8-bit RX commit overwrites the sole rx_result register."
            ),
            "upstream_citations": ["G7:W17", "G9:Axis1-PIO/FlexIO", "G9:od128-isa-reference-v1.json"],
        })

    if requirements.get("continuous_autonomous_rearm_without_reset"):
        load_mode_desc = spec["public_interface"]["ui_in_layout"]["bit_7"]
        halt_sem = instrs["HALT"]["semantics"]
        violations.append({
            "id": "OBST_SINGLE_SHOT_AND_LOAD_MODE_RESET",
            "requirement": "Continuous autonomous rearming and host parameter update without resetting live engine",
            "v1_hardware_fact": (
                f"HALT is sticky terminal ({halt_sem}); public loader bit_7 is "
                f"{load_mode_desc!r}, so entering load_mode asserts engine_rst_n=0 and wipes "
                "pc, gpio_value, gpio_oe, loop, and shift state (E0070 cold load = 118-126 edges)."
            ),
            "upstream_citations": ["E0070", "G7:W17", "G8:Track2", "G9:od128-isa-reference-v1.json"],
        })

    if requirements.get("non_aborting_in_loop_waitpin"):
        wait_pin_faults = instrs["WAIT_PIN"]["fault_conditions"]
        violations.append({
            "id": "OBST_T3_ABORT_COUPLING",
            "requirement": "In-loop dual-condition monitoring without clearing active shift/loop state",
            "v1_hardware_fact": (
                f"E0073 Theorem T3a/T3b proves WAIT_PIN(on_timeout=label) unconditionally clears "
                f"loop_active, shift_active, shift_bits_done, and shift_period; reserved encoding "
                f"ILL_WAIT_PIN_2B11 ({illegal_ids['ILL_WAIT_PIN_2B11']['word_hex']}) faults on 0x22 "
                f"({wait_pin_faults[0]})."
            ),
            "upstream_citations": ["E0056", "E0072", "E0073:Theorem-T3", "E0075", "G7:W20"],
        })

    feasible = len(violations) == 0
    return {
        "isa_spec_schema": spec["schema"],
        "runtime_interface_id": spec["runtime_interface_id"],
        "feasible_on_v1": feasible,
        "recommended_r1_label": "REPRESENTABLE_ON_V1" if feasible else "UNSUPPORTED_BY_V1_ISA",
        "engine_register_count": len(engine_regs),
        "violation_count": len(violations),
        "violations": violations,
    }


def _run_executable_boundary_probes() -> list[dict[str, Any]]:
    probes: list[dict[str, Any]] = []

    # Probe C1: 16-bit WAIT horizon overflow (100,000 cycles = 2.0 ms @ 50 MHz)
    horizon_src = ".target od128-sram-v1\nWAIT cycles=100000\nHALT\n"
    c1_rejected = False
    c1_msg = ""
    try:
        assemble(horizon_src)
    except AssemblyError as exc:
        c1_rejected = True
        c1_msg = str(exc)
    probes.append({
        "probe_id": "PROBE_C1_WAIT_16BIT_HORIZON_OVERFLOW",
        "description": "Single WAIT cycles=100000 (2.0 ms @ 50 MHz) exceeds 16-bit timer ceiling (65,535).",
        "expected": "AssemblyError fail-closed rejection",
        "rejected": c1_rejected,
        "error_message": c1_msg,
        "ok": c1_rejected,
    })

    # Probe C2: WAIT_PIN[25:24]=2'b11 (non-aborting jump from E0075 council variant) faults on frozen 0x22
    c2 = cross_verify_raw_words(
        ["c3000001", "80000000"],
        [{"name": "probe_c2_wait_pin_2b11_reserved", "max_edges": 10}],
    )
    c2_pair = c2["paired_scenarios"][0]
    c2_ok = (
        c2["all_bit_exact"]
        and c2_pair["python"]["terminal_state"] == "FAULTED"
        and c2_pair["node"]["terminal_state"] == "FAULTED"
        and c2_pair["python"]["final_pc"] == 0
    )
    probes.append({
        "probe_id": "PROBE_C2_WAIT_PIN_2B11_T3_OBSTRUCTION",
        "description": "Raw word 0xC3000001 (WAIT_PIN[25:24]=2'b11) traps fail-closed into FAULTED on frozen 0x22.",
        "expected": "FAULTED at pc=0 bit-exact on Python & Node",
        "terminal_state_python": c2_pair["python"]["terminal_state"],
        "terminal_state_node": c2_pair["node"]["terminal_state"],
        "final_pc": c2_pair["python"]["final_pc"],
        "trace_sha256_python": c2_pair["python"]["trace_sha256"],
        "trace_sha256_node": c2_pair["node"]["trace_sha256"],
        "bit_exact": c2["all_bit_exact"],
        "ok": c2_ok,
    })

    # Probe C3: Sticky HALTED + load_mode=1 (ui_in=0xE1: host TX0 write) forcing engine_rst_n=0 wipes GPIO & PC
    # Program: SET mask=0x01 value=0x01 oe=0x01; HALT
    # Edges 1..5: edge 1 executes SET (out=1, oe=1, pc=1), edges 2..5 remain sticky HALTED (no autonomous rearm).
    # Edge 6: ui_in=0xE1 (load_mode=1, load_write=1, load_register=1, addr=TX0) -> forces engine_rst_n=0,
    #         wiping pc=0, state=RUN(0), gpio_value=0, gpio_oe=0, and clearing rx_valid=0.
    # Edge 7: ui_in=0x00 -> engine must restart cold from pc=0 (executes SET again -> pc=1, out=1, oe=1).
    c3 = cross_verify_raw_words(
        ["00010101", "80000000"],
        [
            {
                "name": "probe_c3_sticky_halt_and_load_mode_wipe",
                "max_edges": 7,
                "stop_after_terminal": 0,
                "ui_in_by_edge": {"6": 0xE1},
            }
        ],
    )
    c3_pair = c3["paired_scenarios"][0]
    t3 = c3_pair["python"]["trace"]
    e2, e5, e6, e7 = t3[1], t3[4], t3[5], t3[6]
    c3_ok = (
        c3["all_bit_exact"]
        and e2["state"] == 2  # HALTED at edge 2
        and e5["state"] == 2  # still sticky HALTED at edge 5 (no autonomous rearm)
        and e5["pc"] == 1
        and e5["out"] == 1
        and e5["oe"] == 1
        and e6["ui_in"] == 0xE1
        and e6["state"] == 0  # load_mode=1 TX0 write forced engine_rst_n=0 -> pc=0, out=0, oe=0
        and e6["pc"] == 0
        and e6["out"] == 0
        and e6["oe"] == 0
        and e7["ui_in"] == 0x00
        and e7["pc"] == 1  # restarted from pc=0 on edge 7
        and e7["out"] == 1
        and e7["oe"] == 1
    )
    probes.append({
        "probe_id": "PROBE_C3_STICKY_HALT_AND_LOAD_MODE_RESET_WIPE",
        "description": (
            "Proves HALT stays sticky across idle clocks without autonomous rearm, and asserting "
            "ui_in=0xE1 (load_mode=1 TX0 write) forces engine_rst_n=0, wiping live pc and GPIO state."
        ),
        "expected": (
            "HALTED sticky on edges 2..5 (pc=1, out=1, oe=1); edge 6 ui_in=0xE1 wipes pc=0, out=0, oe=0; "
            "edge 7 restarts from pc=0 bit-exact on Python & Node"
        ),
        "edge2_state": e2["state"],
        "edge5_state_pc_out_oe": [e5["state"], e5["pc"], e5["out"], e5["oe"]],
        "edge6_tx0_write_pc_out_oe": [e6["pc"], e6["out"], e6["oe"]],
        "edge7_cold_restart_pc_out_oe": [e7["pc"], e7["out"], e7["oe"]],
        "trace_sha256_python": c3_pair["python"]["trace_sha256"],
        "trace_sha256_node": c3_pair["node"]["trace_sha256"],
        "bit_exact": c3["all_bit_exact"],
        "ok": c3_ok,
    })

    return probes


class ContinuousRingStamperBoundaryWorkload(WorkloadAdapter):
    """Workload C: Hard Architectural Boundary Probe (UNSUPPORTED_BY_V1_ISA)."""

    workload_id = "WL_BOUNDARY_CONTINUOUS_RING_STAMPER"
    domain = "continuous_autonomous_event_timestamping"
    title = "Hard Boundary Probe — Continuous Autonomous Rearming & Multi-Event Monotonic Ring-Buffer Stamper"
    r1_label = "UNSUPPORTED_BY_V1_ISA"
    provenance_tier = "MODEL_SIMULATION"
    distinctness_signature = (
        "continuous-autonomous-rearm+32bit-monotonic-timestamp-counter+16byte-rx-ring-buffer+non-abort-t3-probe"
    )

    REQUIREMENTS: dict[str, Any] = {
        "monotonic_counter_bits": 32,
        "rx_ring_buffer_bytes": 16,
        "continuous_autonomous_rearm_without_reset": True,
        "non_aborting_in_loop_waitpin": True,
    }

    def execute(self) -> dict[str, Any]:
        spec_audit = check_workload_feasibility_against_isa_spec(self.REQUIREMENTS)
        probes = _run_executable_boundary_probes()

        # Negative control on the feasibility checker itself: a bounded single-shot requirement passes
        bounded_control = check_workload_feasibility_against_isa_spec({
            "monotonic_counter_bits": 0,
            "rx_ring_buffer_bytes": 1,
            "continuous_autonomous_rearm_without_reset": False,
            "non_aborting_in_loop_waitpin": False,
        })
        negative_controls = [
            {
                "control": "feasibility_checker_accepts_bounded_v1_requirements",
                "expected_feasible": True,
                "actual_feasible": bounded_control["feasible_on_v1"],
                "actual_label": bounded_control["recommended_r1_label"],
                "ok": bounded_control["feasible_on_v1"] is True
                and bounded_control["recommended_r1_label"] == "REPRESENTABLE_ON_V1",
            },
            *[
                {
                    "control": f"executable_boundary_probe:{p['probe_id']}",
                    "expected": p["expected"],
                    "ok": p["ok"],
                }
                for p in probes
            ],
        ]

        all_probes_proved = (
            not spec_audit["feasible_on_v1"]
            and spec_audit["recommended_r1_label"] == "UNSUPPORTED_BY_V1_ISA"
            and spec_audit["violation_count"] == 4
            and all(p["ok"] for p in probes)
            and all(nc["ok"] for nc in negative_controls)
        )

        return {
            **self.metadata(),
            # Per R4, execution_status is FAIL because the target workload genuinely fails
            # to fit on v1.0.0; all_checks_passed confirms all boundary proofs & negative controls succeeded.
            "execution_status": "FAIL",
            "rtl_delta_lines": None,
            "host_adapter_contract": None,
            "firmware": None,
            "requirements_probed": dict(self.REQUIREMENTS),
            "isa_spec_feasibility_audit": spec_audit,
            "obstructions": spec_audit["violations"],
            "executable_boundary_probes": probes,
            "negative_controls": negative_controls,
            "r5_rfc_handoff_note": (
                "All 4 architectural obstructions are proved against frozen 0x22 and directly "
                "inform docs/research/v2-evolution-rfc.md (Candidate Deltas V2-A, V2-B, V2-C "
                "funded by E0075's od128-min 7-op compression headroom)."
            ),
            "all_checks_passed": all_probes_proved,
        }
