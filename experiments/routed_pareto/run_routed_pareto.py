# SPDX-License-Identifier: Apache-2.0
"""Full-flow IHP 130 nm SG13CMOS5L LibreLane Place-and-Route + 3-corner Post-Route STA
for competing ISA variants (od128-min 7-op and council_non_abort_waitpin), under the
exact SramPortsClassic flow and pinned 8x4 die / 256x32 SRAM macro conditions.

Runs entirely inside isolated build/routed_pareto/<variant>/ directories. Never modifies
any of the 20 production-locked files in src/ or repo root.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments/isa_pareto"))
sys.path.insert(0, str(ROOT / "experiments/silicon_characterization"))

from run_pareto import VARIANTS as ISA_VARIANTS, make_variant_engine  # noqa: E402
from analyze_v010 import (  # noqa: E402
    LIBRELANE_IMAGE,
    PDK_VOLUME,
    analyze_design,
    extract_lef_sizes,
    sha256_file,
)
from tools.production_sram import verify as verify_production  # noqa: E402
from experiments.routed_pareto.quality import quality  # noqa: E402

PDK_BASE = "/pdk/ciel/ihp-sg13/versions/89d42ee6d2fd9b50b86a1aada6fee6673c3e6008"
TEMPLATE_DEF_GZ = ROOT / "evidence/E0043-sram-physical-integration/aligned-staging/tt_block_8x4_pgvdd.def.gz"

PLUGIN_FILES = (
    "librelane_plugin_sram.py",
    "sram_power_step.py",
    "connect_sram_power.py",
    "check_sram_power.tcl",
    "sram_input_buffers.tcl",
    "audit_sram_input_buffers.py",
    "audit_sram_pin_power.py",
    "align_sram_magic.py",
    "sram_magicrc.tcl",
    "select_sram_power_ports.py",
    "sram_power_ports_step.py",
)

STATIC_SRC_FILES = (
    "project.v",
    "m1_program_store.v",
    "m1_data_store.v",
    "m1_input_sync.v",
    "RM_IHPSG13_1P_256x32_c2_bm_bist.vh",
    "sram_pdn.tcl",
    "sram-preparation.json",
)

DEFAULT_ROUTED_VARIANTS = (
    "minimal_complete_7op",
    "council_non_abort_waitpin",
)
ROUTED_VARIANTS = tuple(name for name, _description, _coverage in ISA_VARIANTS)
ROUTED_WORK_ROOT = ROOT / "build/routed_pareto"


def validate_variant(variant: str) -> str:
    if variant not in ROUTED_VARIANTS:
        choices = ", ".join(ROUTED_VARIANTS)
        raise ValueError(f"unknown routed variant {variant!r}; choose from: {choices}")
    return variant


def resolve_work_root(value: str | Path) -> Path:
    if ROUTED_WORK_ROOT.resolve() != ROUTED_WORK_ROOT:
        raise ValueError(f"dedicated work root must not be a symlink: {ROUTED_WORK_ROOT}")
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = ROOT / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(ROUTED_WORK_ROOT)
    except ValueError as exc:
        raise ValueError(
            f"work directory must be {ROUTED_WORK_ROOT} or one of its descendants"
        ) from exc
    return resolved


def resolve_variant_dir(variant: str, value: str | Path) -> Path:
    validate_variant(variant)
    candidate = Path(value)
    if candidate.is_symlink():
        raise ValueError(f"variant directory must not be a symlink: {candidate}")
    resolved = resolve_work_root(candidate)
    if resolved.name != variant:
        raise ValueError(f"variant directory must end with {variant!r}: {resolved}")
    return resolved


def stage_variant(variant: str, variant_dir: Path) -> Path:
    variant_dir = resolve_variant_dir(variant, variant_dir)
    if variant_dir.exists():
        shutil.rmtree(variant_dir)
    src_dir = variant_dir / "src"
    src_dir.mkdir(parents=True, exist_ok=True)

    for pf in PLUGIN_FILES:
        shutil.copyfile(ROOT / pf, variant_dir / pf)
    for sf in STATIC_SRC_FILES:
        shutil.copyfile(ROOT / "src" / sf, src_dir / sf)

    orig_engine = (ROOT / "src/m1_engine.v").read_text(encoding="utf-8")
    variant_engine = make_variant_engine(orig_engine, variant)
    (src_dir / "m1_engine.v").write_text(variant_engine, encoding="utf-8", newline="\n")

    # Decompress exact pinned 8x4 Tiny Tapeout floorplan DEF template
    (variant_dir / "tt_block_8x4_pgvdd.def").write_bytes(
        gzip.decompress(TEMPLATE_DEF_GZ.read_bytes())
    )

    cfg = json.loads((ROOT / "src/config.json").read_text(encoding="utf-8"))
    cfg.update({
        "DESIGN_NAME": "tt_um_khangelani_protocol_emulator",
        "VERILOG_FILES": [
            "dir::project.v",
            "dir::m1_engine.v",
            "dir::m1_program_store.v",
            "dir::m1_data_store.v",
            "dir::m1_input_sync.v",
        ],
        "DIE_AREA": "0 0 1724.16 710.64",
        "FP_DEF_TEMPLATE": "dir::../tt_block_8x4_pgvdd.def",
        "VDD_PIN": "VPWR",
        "GND_PIN": "VGND",
        "RT_MAX_LAYER": "Metal4",
        "OPENROAD_THREADS": 8,
        # Keep RUN_LINTER=0 for ablated variants that intentionally tie off signals (e.g. shift_valid=0);
        # keep RUN_LINTER=1 for council_non_abort_waitpin!
        "RUN_LINTER": 1 if variant == "council_non_abort_waitpin" else 0,
        # Skip 49-minute Magic DRC locally while running full KLayout DRC, OpenROAD DRT DRC,
        # Antenna checks, Netgen LVS, IR drop, and 3-corner Post-Route OpenSTA.
        "RUN_MAGIC_DRC": 0,
        "ERROR_ON_MAGIC_DRC": 0,
        "RUN_KLAYOUT_DRC": 1,
        "ERROR_ON_KLAYOUT_DRC": 0,
    })
    cfg_path = src_dir / "config_routed.json"
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8", newline="\n")

    runner_py = variant_dir / "_run_librelane.py"
    container_variant_dir = f"/workspace/{variant_dir.relative_to(ROOT).as_posix()}"
    runner_py.write_text(
        "import sys\n"
        "from pathlib import Path\n"
        f"vdir = Path({json.dumps(container_variant_dir)})\n"
        "sys.path.insert(0, str(vdir))\n"
        "import librelane_plugin_sram\n"
        "from librelane.flows import Flow\n"
        "flow_cls = Flow.factory.get('SramPortsClassic')\n"
        "flow = flow_cls(\n"
        "    str(vdir / 'src/config_routed.json'),\n"
        f"    pdk_root='{PDK_BASE}',\n"
        "    pdk='ihp-sg13cmos5l',\n"
        "    scl='sg13cmos5l_stdcell',\n"
        ")\n"
        "flow.start(tag='routed', overwrite=True)\n",
        encoding="utf-8",
        newline="\n",
    )
    return runner_py


def run_variant_pnr(variant: str, work_root: Path, lef_sizes: dict[str, list[float]], *, reuse_existing: bool = True) -> dict[str, Any]:
    validate_variant(variant)
    work_root = resolve_work_root(work_root)
    variant_dir = resolve_variant_dir(variant, work_root / variant)
    final_dir = variant_dir / "src/runs/routed/final"
    metrics_path = final_dir / "metrics.json"
    if reuse_existing and metrics_path.exists():
        print(f"[{variant}] Reusing existing completed LibreLane PnR run in {final_dir.relative_to(ROOT)}...")
        elapsed = None
        engine_sha = sha256_file(variant_dir / "src/m1_engine.v")
    else:
        print(f"[{variant}] Staging isolated SramPortsClassic workspace in {variant_dir.relative_to(ROOT)}...")
        runner_py = stage_variant(variant, variant_dir)
        engine_sha = sha256_file(variant_dir / "src/m1_engine.v")

        print(f"[{variant}] Launching full LibreLane SramPortsClassic RTL-to-GDS PnR (m1_engine sha256={engine_sha[:12]})...")
        t0 = time.monotonic()
        cmd = [
            "docker", "run", "--rm",
            "-v", f"{ROOT}:/workspace",
            "--mount", f"type=volume,source={PDK_VOLUME},target=/pdk,readonly",
            "-w", f"/workspace/{variant_dir.relative_to(ROOT).as_posix()}",
            LIBRELANE_IMAGE,
            "python3", f"/workspace/{runner_py.relative_to(ROOT).as_posix()}",
        ]
        log_path = variant_dir / "librelane_stdout.log"
        with log_path.open("w", encoding="utf-8") as lf:
            proc = subprocess.run(cmd, stdout=lf, stderr=subprocess.STDOUT, check=False)
        elapsed = round(time.monotonic() - t0, 2)
        if proc.returncode != 0:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-3000:]
            raise RuntimeError(f"[{variant}] LibreLane failed (rc={proc.returncode}, {elapsed}s):\n{tail}")
        print(f"[{variant}] LibreLane SramPortsClassic COMPLETED in {elapsed:.1f}s!")

    nl_path = final_dir / "nl/tt_um_khangelani_protocol_emulator.nl.v"
    spef_path = final_dir / "spef/nom/tt_um_khangelani_protocol_emulator.nom.spef"
    sdc_path = final_dir / "sdc/tt_um_khangelani_protocol_emulator.sdc"
    def_path = final_dir / "def/tt_um_khangelani_protocol_emulator.def"
    gds_path = final_dir / "gds/tt_um_khangelani_protocol_emulator.gds"

    print(f"[{variant}] Running matched 3-corner OpenSTA Fmax, power, hold-cliff & DEF extraction...")
    summary, die = analyze_design(
        variant,
        nl_path, spef_path, sdc_path, def_path, metrics_path,
        variant_dir / "sta_postroute",
        lef_sizes,
    )
    (variant_dir / f"die_{variant}.json").write_text(json.dumps(die, separators=(",", ":")), encoding="utf-8")

    raw_metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    summary["pnr_runtime_s"] = elapsed
    summary["m1_engine_sha256"] = engine_sha
    summary["gds_sha256"] = sha256_file(gds_path) if gds_path.exists() else None
    summary["gds_bytes"] = gds_path.stat().st_size if gds_path.exists() else None
    summary["klayout_drc_errors"] = raw_metrics.get("klayout__drc_error__count")
    summary["lvs_errors"] = raw_metrics.get("design__lvs_error__count")
    summary["setup_violations"] = raw_metrics.get("timing__setup_vio__count")
    summary["hold_violations"] = raw_metrics.get("timing__hold_vio__count")
    summary["quality"] = quality(raw_metrics)
    for rule in ("slew", "cap", "fanout"):
        summary[f"max_{rule}_violations"] = summary["quality"]["worst"][rule]
    summary["sequential_cell_count"] = raw_metrics.get("design__instance__count__class:sequential_cell")
    summary["timing_repair_buffer_count"] = raw_metrics.get("design__instance__count__class:timing_repair_buffer")
    summary["clock_buffer_count"] = raw_metrics.get("design__instance__count__class:clock_buffer")
    summary["comb_cell_count"] = raw_metrics.get("design__instance__count__class:multi_input_combinational_cell")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", nargs="+", default=list(DEFAULT_ROUTED_VARIANTS))
    ap.add_argument("--work-dir", type=Path, default=Path("build/routed_pareto"))
    ap.add_argument("--evidence-dir", help="default to the work directory, preserving the historical E0075 record")
    args = ap.parse_args()

    try:
        variants = [validate_variant(variant) for variant in args.variants]
        work_root = resolve_work_root(args.work_dir)
    except ValueError as exc:
        ap.error(str(exc))

    # Guardrail: verify 20 production files untouched before starting
    verify_production(ROOT)

    work_root.mkdir(parents=True, exist_ok=True)
    lef_cache = ROOT / "build/silicon_characterization/lef_sizes.json"
    if lef_cache.exists():
        lef_sizes = json.loads(lef_cache.read_text(encoding="utf-8"))
    else:
        lef_sizes = extract_lef_sizes(work_root)

    ev_dir = ROOT / args.evidence_dir if args.evidence_dir else work_root
    ev_dir.mkdir(parents=True, exist_ok=True)

    results: dict[str, Any] = {}
    v010_ev = ROOT / "evidence/E0074-postroute-silicon-characterization/result.json"
    if v010_ev.exists():
        results["v0.1.0-submitted"] = json.loads(v010_ev.read_text(encoding="utf-8"))

    for variant in variants:
        results[variant] = run_variant_pnr(variant, work_root, lef_sizes)
        # Checkpoint after each variant finishes
        (ev_dir / "result.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    # Guardrail: re-verify all 20 production files untouched after completion
    verify_production(ROOT)
    failed = [key for key in variants if results[key]["quality"]["status"] != "PASS_MEASURED_CHECKS"]
    if failed:
        print("FAIL_ROUTED_PHYSICAL_CHECKS", *failed)
        return 1
    print("PASS_E0075_ROUTED_CMOS5L_PARETO")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
