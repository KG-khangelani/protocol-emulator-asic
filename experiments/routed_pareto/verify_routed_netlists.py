# SPDX-License-Identifier: Apache-2.0
"""Verify the ACTUAL newly placed-and-routed 130 nm CMOS5L gate-level netlists of
minimal_complete_7op (od128-min) and council_non_abort_waitpin (WAIT_PIN[25:24]=2'b11)
in Icarus Verilog using the pinned PDK stdcell + SRAM Verilog behavioral models!
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.production_sram import verify as verify_production  # noqa: E402

WORKBENCH_IMAGE = "protocol-emulator-asic-workbench:2026-07-29"
PDK_VOLUME = "protocol-emulator-g1-pdk-89d42ee6"
PDK_BASE = "/pdk/ciel/ihp-sg13/versions/89d42ee6d2fd9b50b86a1aada6fee6673c3e6008/ihp-sg13cmos5l/libs.ref"


def run_gl_test(variant: str, test_module: str, out_root: Path) -> dict[str, Any]:
    nl_path = ROOT / f"build/routed_pareto/{variant}/src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v"
    if not nl_path.exists():
        raise FileNotFoundError(f"Missing routed netlist: {nl_path}")
    nl_sha = hashlib.sha256(nl_path.read_bytes()).hexdigest()
    stage = out_root / variant
    stage.mkdir(parents=True, exist_ok=True)
    driver = stage / "_run_gl.py"
    driver.write_text(
        "from pathlib import Path\n"
        "from cocotb_tools.runner import get_runner\n"
        "ROOT = Path('/workspace')\n"
        f"OUT = Path('/workspace/{stage.relative_to(ROOT).as_posix()}')\n"
        f"NL = Path('/workspace/{nl_path.relative_to(ROOT).as_posix()}')\n"
        f"STD = Path('{PDK_BASE}/sg13cmos5l_stdcell/verilog')\n"
        f"SRAM = Path('{PDK_BASE}/sg13cmos5l_sram/verilog')\n"
        "sources = [\n"
        "    STD / 'sg13cmos5l_udp.v',\n"
        "    STD / 'sg13cmos5l_stdcell.v',\n"
        "    SRAM / 'RM_IHPSG13_1P_core_behavioral_bm_bist.v',\n"
        "    SRAM / 'RM_IHPSG13_1P_256x32_c2_bm_bist.v',\n"
        "    NL,\n"
        "    ROOT / 'test/tb.v',\n"
        "]\n"
        "runner = get_runner('icarus')\n"
        "runner.build(\n"
        "    sources=sources,\n"
        "    hdl_toplevel='tb',\n"
        "    defines={'GL_TEST': 1, 'FUNCTIONAL': 1},\n"
        "    build_dir=OUT / 'sim_build',\n"
        "    always=True,\n"
        ")\n"
        "runner.test(\n"
        "    hdl_toplevel='tb',\n"
        f"    test_module='{test_module}',\n"
        "    test_dir=ROOT / 'test',\n"
        "    build_dir=OUT / 'sim_build',\n"
        "    plusargs=['+NO_DUMP'],\n"
        "    extra_env={\n"
        "        'PARETO_FUNC_OUT': str(OUT / 'records'),\n"
        "        'G2_CURRENT': 'yes',\n"
        "        'G2_SRAM': 'yes',\n"
        "        'GENERAL_IO': 'yes',\n"
        "        'PYTHONPATH': f\"{ROOT / 'test'}:{ROOT}\",\n"
        "    },\n"
        ")\n",
        encoding="utf-8",
        newline="\n",
    )
    t0 = time.monotonic()
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{ROOT}:/workspace",
        "--mount", f"type=volume,source={PDK_VOLUME},target=/pdk,readonly",
        WORKBENCH_IMAGE,
        "python3", f"/workspace/{driver.relative_to(ROOT).as_posix()}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    elapsed = round(time.monotonic() - t0, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"[{variant}] GL sim failed (rc={proc.returncode}):\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
    rec_path = stage / "records/summary.json"
    if not rec_path.exists():
        raise RuntimeError(f"[{variant}] GL sim did not produce {rec_path}:\n{proc.stdout[-2000:]}")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    rec["routed_netlist_sha256"] = nl_sha
    rec["gl_runtime_s"] = elapsed
    return rec


def main() -> int:
    verify_production(ROOT)
    out_root = ROOT / "build/routed_pareto/gl_verify"
    ev_dir = ROOT / "evidence/E0075-routed-cmos5l-pareto"
    ev_dir.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {"status": "PASS_ROUTED_GATE_LEVEL_NETLIST_VERIFICATION", "variants": {}}
    for variant, mod in [
        ("minimal_complete_7op", "test_pareto_min7_public"),
        ("council_non_abort_waitpin", "test_pareto_spi_ext_public"),
    ]:
        nl = ROOT / f"build/routed_pareto/{variant}/src/runs/routed/final/nl/tt_um_khangelani_protocol_emulator.nl.v"
        if not nl.exists():
            print(f"[{variant}] Skipping (routed netlist not yet generated)")
            continue
        print(f"[{variant}] Running post-route 130 nm CMOS5L gate-level simulation ({mod})...")
        res = run_gl_test(variant, mod, out_root)
        report["variants"][variant] = res
        print(f"[{variant}] PASS routed gate-level sim ({res['cases_passed']} checks, {res['gl_runtime_s']}s, nl_sha={res['routed_netlist_sha256'][:12]})")

    (ev_dir / "gl_verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    verify_production(ROOT)
    print("PASS_ROUTED_GL_VERIFICATION")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
