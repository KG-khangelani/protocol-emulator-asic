# SPDX-License-Identifier: Apache-2.0
"""Cocotb public-pin RTL verification for every Z3-synthesized program (E0076)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from test import edge, initialise  # noqa: E402
from tools.assembler import assemble, load_plan  # noqa: E402
from tools.od128_sim import HALTED, Od128Chip  # noqa: E402


@cocotb.test()
async def verify_z3_synthesized_programs_on_rtl(dut):
    cases_path = Path(os.environ["Z3_CASES_JSON"])
    report_path = Path(os.environ["Z3_RTL_REPORT"])
    cases = json.loads(cases_path.read_text(encoding="utf-8"))

    results = []
    total_edges = 0
    for case in cases:
        image = assemble(case["asm"])
        plan = load_plan(image, payloads={"TX0": case["tx0"], "TX1": case["tx1"]})

        initialise(dut)
        ref = Od128Chip()

        # Public-pin load sequence checked edge-for-edge against Od128Chip
        for step in plan["steps"]:
            dut.ui_in.value = step["ui_in"]
            dut.uio_in.value = step["uio_in"]
            await edge(dut, rst_n=step["rst_n"], ena=step["ena"])
            await Timer(1, unit="ps")
            ref_out = ref.tick(rst_n=step["rst_n"], ena=step["ena"], ui_in=step["ui_in"], uio_in=step["uio_in"])
            assert int(dut.uo_out.value) == ref_out["uo_out"], f"{case['id']} load uo mismatch"
            assert int(dut.uio_out.value) == ref_out["uio_out"], f"{case['id']} load uio_out mismatch"
            assert int(dut.uio_oe.value) == ref_out["uio_oe"], f"{case['id']} load uio_oe mismatch"
            total_edges += 1

        # Execute with self-sensed pad feedback until HALT, verifying EVERY single clock edge matches Od128Chip!
        hasher = hashlib.sha256()
        halt_edge = None
        for cyc in range(20000):
            uio_in = (int(dut.uio_out.value) & int(dut.uio_oe.value)) & 0xFF
            dut.ui_in.value = 0x00
            dut.uio_in.value = uio_in
            await edge(dut, rst_n=1, ena=1)
            await Timer(1, unit="ps")
            ref_out = ref.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=uio_in)
            du, do, de = int(dut.uo_out.value), int(dut.uio_out.value), int(dut.uio_oe.value)
            assert (du, do, de) == (ref_out["uo_out"], ref_out["uio_out"], ref_out["uio_oe"]), (
                f"{case['id']} cyc {cyc}: RTL={(du, do, de)} != SIM={(ref_out['uo_out'], ref_out['uio_out'], ref_out['uio_oe'])}"
            )
            hasher.update(bytes([du, do, de]))
            total_edges += 1
            if ref.state == HALTED:
                halt_edge = cyc
                break
        assert halt_edge == case["sim_halt_cycle"], f"{case['id']} halt edge {halt_edge} != {case['sim_halt_cycle']}"
        results.append({
            "id": case["id"],
            "words": len(image["words"]),
            "halt_edge": halt_edge,
            "trace_sha256": hasher.hexdigest(),
            "match": True,
        })

    report = {
        "status": "PASS_Z3_COMPILER_RTL",
        "total": len(cases),
        "passed": len(results),
        "total_edges_checked": total_edges,
        "cases": results,
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
