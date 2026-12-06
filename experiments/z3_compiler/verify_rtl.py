# SPDX-License-Identifier: Apache-2.0
"""Invoke Icarus + cocotb to verify every Z3-synthesized binary on unchanged production RTL (src/*.v)."""
from __future__ import annotations

import os
from pathlib import Path
from cocotb_tools.runner import get_runner

ROOT = Path("/workspace")
PDK_SRAM = Path("/pdk/ciel/ihp-sg13/versions/89d42ee6d2fd9b50b86a1aada6fee6673c3e6008/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/verilog")


def main() -> int:
    cases_path = Path(os.environ["Z3_CASES_JSON"])
    out_dir = cases_path.parent
    sources = [
        PDK_SRAM / "RM_IHPSG13_1P_core_behavioral_bm_bist.v",
        PDK_SRAM / "RM_IHPSG13_1P_256x32_c2_bm_bist.v",
        ROOT / "src/project.v",
        ROOT / "src/m1_engine.v",
        ROOT / "src/m1_program_store.v",
        ROOT / "src/m1_data_store.v",
        ROOT / "src/m1_input_sync.v",
        ROOT / "test/tb.v",
    ]
    runner = get_runner("icarus")
    runner.build(
        sources=sources,
        hdl_toplevel="tb",
        defines={"GL_TEST": 1, "FUNCTIONAL": 1},
        build_dir=out_dir / "sim_build",
        always=True,
    )
    runner.test(
        hdl_toplevel="tb",
        test_module="test_z3_compiler_public",
        test_dir=ROOT / "test",
        build_dir=out_dir / "sim_build",
        plusargs=["+NO_DUMP"],
        extra_env={
            "Z3_CASES_JSON": str(cases_path),
            "Z3_RTL_REPORT": str(out_dir / "z3_rtl_report.json"),
            "PYTHONPATH": f"{ROOT / 'test'}:{ROOT}",
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
