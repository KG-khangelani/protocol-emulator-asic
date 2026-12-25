# SPDX-License-Identifier: Apache-2.0
"""Automated 3-layer RTL mutation-testing kill matrix runner & retained verifier (E0089 / D92).

Evaluates BASELINE (unmutated frozen src/*.v) plus all 30 curated RTL mutants
across all 5 frozen production modules against:
  - Layer 1: Directed public-pin protocol & loader suite (iverilog/vvp vs tools/od128_sim.py)
  - Layer 2: 40-seed constrained-random full-ISA differential fuzzer (iverilog/vvp vs tools/od128_sim.py)
  - Layer 3: Active repository SymbiYosys + Z3 formal proofs for each module
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.rtl_mutation.mutants import (
    MUTANTS,
    PRODUCTION_MODULES,
    MutantSpec,
    apply_mutant,
    materialize_baseline,
    sha256_file,
    validate_catalog,
)
from experiments.rtl_mutation.workloads import generate_layer1, generate_layer2
from tools.production_sram import verify as verify_production_sram

SCHEMA_VERSION = "protocol-emulator-rtl-mutation-kill-matrix-v1"
EXPECTED_STATUS = "PASS_E0089_RTL_MUTATION_KILL_MATRIX"
DEFAULT_EVIDENCE_DIR = ROOT / "evidence/E0089-rtl-mutation-kill-matrix"
TB_PATH = Path(__file__).resolve().parent / "tb_vector_replay.v"

MODULE_FORMAL_TASKS: dict[str, tuple[str, ...]] = {
    "src/m1_engine.v": ("formal_isa_theorems", "general_properties", "prefetch_invariant"),
    "src/m1_program_store.v": ("sram_store_formal",),
    "src/m1_data_store.v": ("m1_data_store",),
    "src/m1_input_sync.v": ("m1_input_sync",),
    "src/project.v": ("m1_public_readout",),
}

PREFETCH_PROPERTY = """
    // Observe the unmodified engine; only the proof observer is initialized.
    reg f_prefetch_past = 1'b0;
    always @(posedge clk) begin
        f_prefetch_past <= 1'b1;
        if (f_prefetch_past)
            assert (pc == $past(prefetch_pc));
        cover (f_prefetch_past && rst_n && ena && pc != $past(pc));
    end
"""

MISMATCH_RE = re.compile(
    r"MISMATCH vec=(\d+) case=(\d+) edge=(\d+) comb=(\d+) "
    r"got=([0-9a-fA-FxXzZ]+),([0-9a-fA-FxXzZ]+),([0-9a-fA-FxXzZ]+) "
    r"exp=([0-9a-fA-F]+),([0-9a-fA-F]+),([0-9a-fA-F]+)"
)
PASS_REPLAY_RE = re.compile(r"PASS_VECTOR_REPLAY checked=(\d+) vectors=(\d+)")


def canonical_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _replace_once(text: str, before: str, after: str) -> str:
    count = text.count(before)
    if count != 1:
        raise ValueError(f"Expected unique instrumentation hook (count={count}): {before!r}")
    return text.replace(before, after, 1)


def prepare_sram_models(models_dir: Path, production: dict[str, Any]) -> dict[str, Path]:
    """Decompress and SHA-256 verify the pinned IHP vendor SRAM behavioral models."""
    models_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    gz_root = ROOT / "evidence/E0042-sram-prefetch-screen/feasibility/verilog"
    for name, expected_sha in production["model_sha256"].items():
        raw = gzip.decompress((gz_root / f"{name}.gz").read_bytes())
        actual_sha = hashlib.sha256(raw).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(f"SRAM model SHA-256 mismatch for {name}: {actual_sha} != {expected_sha}")
        dst = models_dir / name
        dst.write_bytes(raw)
        paths[name] = dst
    return paths


def collect_tool_versions() -> dict[str, str]:
    def first_line(cmd: list[str]) -> str:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        text = (proc.stdout or proc.stderr or "").strip()
        return text.splitlines()[0].strip() if text else f"rc={proc.returncode}"

    return {
        "iverilog": first_line(["iverilog", "-V"]),
        "vvp": first_line(["vvp", "-V"]),
        "sby": first_line(["sby", "--version"]),
        "z3": first_line(["z3", "--version"]),
        "yosys": first_line(["yosys", "-V"]),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
    }


def compile_sim(src_dir: Path, model_paths: dict[str, Path], sim_out: Path) -> tuple[bool, float, str]:
    """Compile tb_vector_replay.v + 5 RTL modules + vendor SRAM models with Icarus."""
    t0 = time.monotonic()
    ordered_models = [
        str(model_paths["RM_IHPSG13_1P_256x32_c2_bm_bist.v"]),
        str(model_paths["RM_IHPSG13_1P_core_behavioral_bm_bist.v"]),
    ]
    rtl_files = [str(src_dir / Path(rel).name) for rel in PRODUCTION_MODULES]
    cmd = [
        "iverilog",
        "-g2012",
        "-DFUNCTIONAL",
        "-DSYNTHESIS",
        "-o",
        str(sim_out),
        *ordered_models,
        *rtl_files,
        str(TB_PATH),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    elapsed = round(time.monotonic() - t0, 4)
    output = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, elapsed, output


def run_vector_layer(
    sim_bin: Path,
    vec_hex: Path,
    vec_meta: dict[str, Any],
    *,
    timeout_s: int = 60,
) -> dict[str, Any]:
    """Execute pre-compiled vvp binary against a golden vector file."""
    t0 = time.monotonic()
    cmd = [
        "vvp",
        str(sim_bin),
        f"+VEC_FILE={vec_hex}",
        f"+VEC_COUNT={vec_meta['vector_count']}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    elapsed = round(time.monotonic() - t0, 4)
    stdout = proc.stdout + "\n" + proc.stderr

    m_fail = MISMATCH_RE.search(stdout)
    if m_fail:
        vec_idx = int(m_fail.group(1))
        case_id = int(m_fail.group(2))
        comb_flag = int(m_fail.group(4))
        got_str = f"{m_fail.group(5)},{m_fail.group(6)},{m_fail.group(7)}"
        exp_str = f"{m_fail.group(8)},{m_fail.group(9)},{m_fail.group(10)}"
        case_info = vec_meta["cases"][case_id]
        exact_offset = vec_idx - case_info["start_vec"]
        return {
            "killed": True,
            "elapsed_s": elapsed,
            "first_failure": {
                "case_id": case_id,
                "case_name": case_info["name"],
                "global_vec": vec_idx,
                "case_vec_offset": exact_offset,
                "is_comb_probe": bool(comb_flag),
                "got_uo_uio_oe": got_str,
                "exp_uo_uio_oe": exp_str,
            },
        }

    m_pass = PASS_REPLAY_RE.search(stdout)
    if proc.returncode == 0 and m_pass:
        checked = int(m_pass.group(1))
        vectors = int(m_pass.group(2))
        if checked != vec_meta["vector_count"] or vectors != vec_meta["vector_count"]:
            raise RuntimeError(
                f"Incomplete replay: checked={checked} vectors={vectors} expected={vec_meta['vector_count']}"
            )
        return {
            "killed": False,
            "elapsed_s": elapsed,
            "checked_vectors": checked,
            "first_failure": None,
        }

    raise RuntimeError(f"Unexpected vvp failure (rc={proc.returncode}): {stdout.strip()[:500]}")


def _run_sby_task(
    task_name: str,
    src_dir: Path,
    model_paths: dict[str, Path],
    work_dir: Path,
    *,
    timeout_s: int = 180,
) -> dict[str, Any]:
    """Run one active SymbiYosys + Z3 proof task on scratch RTL in work_dir."""
    tdir = work_dir / f"formal_{task_name}"
    tdir.mkdir(parents=True, exist_ok=True)
    sby_file = tdir / f"{task_name}.sby"

    if task_name == "formal_isa_theorems":
        sby_text = (
            "[options]\nmode prove\ndepth 6\n\n"
            "[engines]\nsmtbmc z3\n\n"
            "[script]\n"
            "read -formal m1_engine.v\n"
            "read -formal formal_isa_theorems.sv\n"
            "prep -top m1_isa_theorems_formal\n\n"
            "[files]\n"
            f"{src_dir / 'm1_engine.v'}\n"
            f"{ROOT / 'experiments/full_isa_sim/formal_isa_theorems.sv'}\n"
        )
    elif task_name == "general_properties":
        eng_raw = (src_dir / "m1_engine.v").read_text(encoding="utf-8")
        props = (ROOT / "experiments/i2c/general_properties.vh").read_text(encoding="utf-8")
        inst_v = tdir / "m1_engine_genprops.v"
        inst_v.write_text(_replace_once(eng_raw, "endmodule", "\n" + props + "\nendmodule"), encoding="utf-8", newline="\n")
        sby_text = (
            "[options]\nmode prove\ndepth 12\n\n"
            "[engines]\nsmtbmc z3\n\n"
            "[script]\n"
            "read -formal -sv -D SERIAL_OPTIONS m1_engine_genprops.v\n"
            "prep -top m1_engine\n\n"
            "[files]\n"
            f"{inst_v}\n"
        )
    elif task_name == "prefetch_invariant":
        eng_raw = (src_dir / "m1_engine.v").read_text(encoding="utf-8")
        inst_v = tdir / "m1_engine_prefetch.v"
        inst_v.write_text(
            _replace_once(eng_raw, "endmodule", PREFETCH_PROPERTY + "\nendmodule"),
            encoding="utf-8",
            newline="\n",
        )
        sby_text = (
            "[options]\nmode prove\ndepth 8\n\n"
            "[engines]\nsmtbmc z3\n\n"
            "[script]\n"
            "read -formal -sv m1_engine_prefetch.v\n"
            "prep -top m1_engine\n\n"
            "[files]\n"
            f"{inst_v}\n"
        )
    elif task_name == "sram_store_formal":
        # Exact instrumentation from experiments/i2c/run_sram_store_formal.py
        core_name = "RM_IHPSG13_1P_core_behavioral_bm_bist.v"
        macro_name = "RM_IHPSG13_1P_256x32_c2_bm_bist.v"
        core_txt = model_paths[core_name].read_text(encoding="utf-8")
        core_txt = _replace_once(
            core_txt,
            "A_BIST_CLK\n                                );",
            "A_BIST_CLK, F_ADDR, F_WORD\n                                );",
        )
        core_txt = _replace_once(
            core_txt,
            "endmodule",
            "input wire [P_ADDR_WIDTH-1:0] F_ADDR;\n"
            "output wire [P_DATA_WIDTH-1:0] F_WORD;\n"
            "assign F_WORD = memory[F_ADDR];\n"
            "endmodule",
        )
        macro_txt = model_paths[macro_name].read_text(encoding="utf-8")
        macro_txt = _replace_once(macro_txt, "    A_BIST_BM\n);", "    A_BIST_BM, F_ADDR, F_WORD\n);")
        macro_txt = _replace_once(
            macro_txt,
            "    input A_CLK;",
            "    input wire [7:0] F_ADDR;\n    output wire [31:0] F_WORD;\n    input A_CLK;",
        )
        macro_txt = _replace_once(
            macro_txt,
            "                    .A_BIST_BM(A_BIST_BM)",
            "                    .A_BIST_BM(A_BIST_BM), .F_ADDR(F_ADDR), .F_WORD(F_WORD)",
        )
        store_txt = (src_dir / "m1_program_store.v").read_text(encoding="utf-8")
        props_txt = (ROOT / "experiments/i2c/sram_store_properties.vh").read_text(encoding="utf-8")
        store_txt = _replace_once(
            store_txt,
            ".A_BIST_DIN(32'd0), .A_BIST_BM(32'd0)",
            ".A_BIST_DIN(32'd0), .A_BIST_BM(32'd0), .F_ADDR({1'b0, f_index}), .F_WORD(f_physical_word)",
        )
        store_txt = _replace_once(store_txt, "endmodule", "\n" + props_txt + "\nendmodule")

        (tdir / core_name).write_text(core_txt, encoding="utf-8", newline="\n")
        (tdir / macro_name).write_text(macro_txt, encoding="utf-8", newline="\n")
        (tdir / "m1_program_store.v").write_text(store_txt, encoding="utf-8", newline="\n")

        sby_text = (
            "[options]\nmode prove\ndepth 5\n\n"
            "[engines]\nsmtbmc z3\n\n"
            "[script]\n"
            f"read -formal -sv -D FUNCTIONAL -D SYNTHESIS {macro_name} {core_name} m1_program_store.v\n"
            "prep -top m1_program_store -flatten\n\n"
            "[files]\n"
            f"{tdir / macro_name}\n"
            f"{tdir / core_name}\n"
            f"{tdir / 'm1_program_store.v'}\n"
        )
    elif task_name == "m1_data_store":
        sby_text = (
            "[options]\nmode prove\ndepth 8\n\n"
            "[engines]\nsmtbmc z3\n\n"
            "[script]\n"
            "read -formal m1_data_store.v m1_data_store_formal.sv\n"
            "prep -top m1_data_store_formal\n\n"
            "[files]\n"
            f"{src_dir / 'm1_data_store.v'}\n"
            f"{ROOT / 'formal/m1_data_store_formal.sv'}\n"
        )
    elif task_name == "m1_input_sync":
        sby_text = (
            "[options]\nmode prove\ndepth 8\n\n"
            "[engines]\nsmtbmc z3\n\n"
            "[script]\n"
            "read -formal m1_input_sync.v m1_input_sync_formal.sv\n"
            "prep -top m1_input_sync_formal\n\n"
            "[files]\n"
            f"{src_dir / 'm1_input_sync.v'}\n"
            f"{ROOT / 'formal/m1_input_sync_formal.sv'}\n"
        )
    elif task_name == "m1_public_readout":
        models_list = [
            model_paths["RM_IHPSG13_1P_256x32_c2_bm_bist.v"],
            model_paths["RM_IHPSG13_1P_core_behavioral_bm_bist.v"],
        ]
        rtl_list = [src_dir / Path(rel).name for rel in PRODUCTION_MODULES]
        all_files = [*models_list, *rtl_list]
        sby_text = (
            "[options]\nmode prove\ndepth 2\n\n"
            "[engines]\nsmtbmc z3\n\n"
            "[script]\n"
            "read -formal -sv -D FUNCTIONAL -D SYNTHESIS "
            + " ".join(p.name for p in all_files)
            + "\nprep -top tt_um_khangelani_protocol_emulator -flatten\n\n"
            "[files]\n"
            + "\n".join(str(p) for p in all_files)
            + "\n"
        )
    else:
        raise ValueError(f"Unknown formal task: {task_name}")

    sby_file.write_text(sby_text, encoding="utf-8", newline="\n")
    proof_dir = tdir / "proof"
    t0 = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            ["sby", "-f", "-d", str(proof_dir), str(sby_file)],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        rc = proc.returncode
        log_text = proc.stdout + "\n" + proc.stderr
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = 124
        log_text = (exc.stdout or "") + "\n" + (exc.stderr or "")
    elapsed = round(time.monotonic() - t0, 4)

    status_file = proof_dir / "status"
    raw_status = status_file.read_text(encoding="utf-8").strip().split()[0] if status_file.is_file() else "MISSING"
    if timed_out:
        raw_status = "TIMEOUT"
    induction = "successful proof by k-induction" in log_text
    assert_failed = ("Assert failed" in log_text) or ("FAIL" == raw_status)
    killed = (not timed_out) and (raw_status == "FAIL") and assert_failed and (rc != 0)
    if raw_status in ("ERROR", "MISSING", "TIMEOUT"):
        raise RuntimeError(
            f"Formal task {task_name} hit {raw_status} (rc={rc}): {log_text[-600:]}"
        )

    return {
        "task": task_name,
        "status": raw_status,
        "returncode": rc,
        "elapsed_s": elapsed,
        "induction": induction,
        "killed": killed,
    }


def evaluate_baseline(
    work_root: Path,
    model_paths: dict[str, Path],
    l1_hex: Path,
    l1_meta: dict[str, Any],
    l2_hex: Path,
    l2_meta: dict[str, Any],
) -> dict[str, Any]:
    """Verify unmutated frozen src/*.v passes Layer 1, Layer 2, and ALL 7 Layer 3 proofs."""
    bdir = work_root / "BASELINE"
    src_dir = bdir / "src"
    materialize_baseline(ROOT, src_dir)
    sim_bin = bdir / "sim.vvp"
    compile_ok, compile_s, compile_out = compile_sim(src_dir, model_paths, sim_bin)
    if not compile_ok:
        raise RuntimeError(f"BASELINE failed to compile:\n{compile_out}")

    l1 = run_vector_layer(sim_bin, l1_hex, l1_meta)
    l2 = run_vector_layer(sim_bin, l2_hex, l2_meta)
    if l1["killed"]:
        raise RuntimeError(f"BASELINE failed Layer 1! {l1['first_failure']}")
    if l2["killed"]:
        raise RuntimeError(f"BASELINE failed Layer 2! {l2['first_failure']}")

    all_formal_tasks = [t for tasks in MODULE_FORMAL_TASKS.values() for t in tasks]
    formal_results: dict[str, Any] = {}
    with ThreadPoolExecutor(max_workers=min(len(all_formal_tasks), 4)) as pool:
        futs = {
            pool.submit(_run_sby_task, task, src_dir, model_paths, bdir): task
            for task in all_formal_tasks
        }
        for fut in as_completed(futs):
            tname = futs[fut]
            res = fut.result()
            formal_results[tname] = res
            if res["status"] != "PASS" or not res["induction"]:
                raise RuntimeError(f"BASELINE formal task {tname} did not prove by k-induction: {res}")

    return {
        "status": "PASS",
        "compile_ok": True,
        "compile_elapsed_s": compile_s,
        "layer1_mismatches": 0,
        "layer1_checked_vectors": l1["checked_vectors"],
        "layer1_elapsed_s": l1["elapsed_s"],
        "layer2_mismatches": 0,
        "layer2_checked_vectors": l2["checked_vectors"],
        "layer2_elapsed_s": l2["elapsed_s"],
        "layer3_formal_passed_tasks": len(all_formal_tasks),
        "layer3_formal_total_tasks": len(all_formal_tasks),
        "layer3_tasks": {k: formal_results[k] for k in all_formal_tasks},
    }


def evaluate_mutant(
    mutant: MutantSpec,
    work_root: Path,
    model_paths: dict[str, Path],
    l1_hex: Path,
    l1_meta: dict[str, Any],
    l2_hex: Path,
    l2_meta: dict[str, Any],
) -> dict[str, Any]:
    """Compile and score a single mutant across Layers 1, 2, and 3."""
    t_start = time.monotonic()
    mdir = work_root / f"{mutant.mutant_id}_{mutant.slug}"
    src_dir = mdir / "src"
    mutated_file = apply_mutant(ROOT, mutant, src_dir)
    mutated_sha = sha256_file(mutated_file)

    sim_bin = mdir / "sim.vvp"
    compile_ok, compile_s, compile_out = compile_sim(src_dir, model_paths, sim_bin)
    if not compile_ok:
        raise RuntimeError(f"Mutant {mutant.mutant_id} ({mutant.slug}) failed to compile:\n{compile_out}")

    l1 = run_vector_layer(sim_bin, l1_hex, l1_meta)
    l2 = run_vector_layer(sim_bin, l2_hex, l2_meta)

    tasks = MODULE_FORMAL_TASKS[mutant.module]
    formal_tasks: dict[str, Any] = {}
    failing_tasks: list[str] = []
    for tname in tasks:
        res = _run_sby_task(tname, src_dir, model_paths, mdir)
        formal_tasks[tname] = res
        if res["killed"]:
            failing_tasks.append(tname)

    l3_killed = bool(failing_tasks)
    killed_any = bool(l1["killed"] or l2["killed"] or l3_killed)

    meta = mutant.to_metadata()
    return {
        "mutant_id": mutant.mutant_id,
        "slug": mutant.slug,
        "module": mutant.module,
        "category": mutant.category,
        "description": mutant.description,
        "target_sha256": meta["target_sha256"],
        "replacement_sha256": meta["replacement_sha256"],
        "mutated_file_sha256": mutated_sha,
        "compile_ok": True,
        "compile_elapsed_s": compile_s,
        "layer1_killed": bool(l1["killed"]),
        "layer1_elapsed_s": l1["elapsed_s"],
        "layer1_first_failure": l1["first_failure"],
        "layer2_killed": bool(l2["killed"]),
        "layer2_elapsed_s": l2["elapsed_s"],
        "layer2_first_failure": l2["first_failure"],
        "layer3_formal_killed": l3_killed,
        "layer3_first_failing_task": failing_tasks[0] if failing_tasks else None,
        "layer3_failing_tasks": failing_tasks,
        "layer3_tasks": formal_tasks,
        "killed_by_any": killed_any,
        "total_elapsed_s": round(time.monotonic() - t_start, 4),
    }


def compute_rollups(rows: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Compute exact summary, per-module, and per-category kill-rate statistics."""
    n = len(rows)

    def pct(k: int, denom: int) -> float:
        return round((100.0 * k / denom), 2) if denom else 0.0

    l1_k = sum(1 for r in rows if r["layer1_killed"])
    l2_k = sum(1 for r in rows if r["layer2_killed"])
    l3_k = sum(1 for r in rows if r["layer3_formal_killed"])
    any_k = sum(1 for r in rows if r["killed_by_any"])
    sim_only = [r["mutant_id"] for r in rows if (r["layer1_killed"] or r["layer2_killed"]) and not r["layer3_formal_killed"]]
    formal_only = [r["mutant_id"] for r in rows if r["layer3_formal_killed"] and not (r["layer1_killed"] or r["layer2_killed"])]
    both = [r["mutant_id"] for r in rows if (r["layer1_killed"] or r["layer2_killed"]) and r["layer3_formal_killed"]]
    survivors = [r["mutant_id"] for r in rows if not r["killed_by_any"]]

    summary = {
        "total_mutants": n,
        "layer1_killed": l1_k,
        "layer1_kill_rate_pct": pct(l1_k, n),
        "layer2_killed": l2_k,
        "layer2_kill_rate_pct": pct(l2_k, n),
        "layer3_formal_killed": l3_k,
        "layer3_formal_kill_rate_pct": pct(l3_k, n),
        "killed_by_any": any_k,
        "overall_kill_rate_pct": pct(any_k, n),
        "survivor_count": len(survivors),
        "survivors": survivors,
        "simulation_only_kill_count": len(sim_only),
        "simulation_only_kills": sim_only,
        "formal_only_kill_count": len(formal_only),
        "formal_only_kills": formal_only,
        "both_sim_and_formal_kill_count": len(both),
        "both_sim_and_formal_kills": both,
    }

    by_module: dict[str, Any] = {}
    for mod in PRODUCTION_MODULES:
        sub = [r for r in rows if r["module"] == mod]
        m_n = len(sub)
        m_l1 = sum(1 for r in sub if r["layer1_killed"])
        m_l2 = sum(1 for r in sub if r["layer2_killed"])
        m_l3 = sum(1 for r in sub if r["layer3_formal_killed"])
        m_any = sum(1 for r in sub if r["killed_by_any"])
        by_module[mod] = {
            "total": m_n,
            "layer1_killed": m_l1,
            "layer1_kill_rate_pct": pct(m_l1, m_n),
            "layer2_killed": m_l2,
            "layer2_kill_rate_pct": pct(m_l2, m_n),
            "layer3_formal_killed": m_l3,
            "layer3_formal_kill_rate_pct": pct(m_l3, m_n),
            "killed_by_any": m_any,
            "overall_kill_rate_pct": pct(m_any, m_n),
            "formal_tasks": list(MODULE_FORMAL_TASKS[mod]),
            "survivors": [r["mutant_id"] for r in sub if not r["killed_by_any"]],
        }

    by_category: dict[str, Any] = {}
    for cat in sorted({r["category"] for r in rows}):
        sub = [r for r in rows if r["category"] == cat]
        c_n = len(sub)
        c_l1 = sum(1 for r in sub if r["layer1_killed"])
        c_l2 = sum(1 for r in sub if r["layer2_killed"])
        c_l3 = sum(1 for r in sub if r["layer3_formal_killed"])
        c_any = sum(1 for r in sub if r["killed_by_any"])
        by_category[cat] = {
            "total": c_n,
            "layer1_killed": c_l1,
            "layer2_killed": c_l2,
            "layer3_formal_killed": c_l3,
            "killed_by_any": c_any,
            "overall_kill_rate_pct": pct(c_any, c_n),
        }

    return summary, by_module, by_category


def verify_retained(evidence_dir: Path = DEFAULT_EVIDENCE_DIR, root: Path = ROOT) -> dict[str, Any]:
    """Fast host-Python audit of retained E0089 result.json without Docker."""
    root = Path(root).resolve()
    result_path = Path(evidence_dir).resolve() / "result.json"
    if not result_path.is_file():
        raise FileNotFoundError(f"Missing retained evidence manifest: {result_path}")

    data = json.loads(result_path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA_VERSION:
        raise ValueError(f"Unexpected schema: {data.get('schema')}")
    if data.get("status") != EXPECTED_STATUS:
        raise ValueError(f"Unexpected status: {data.get('status')}")

    # 1. Verify frozen 20-file production profile and 5 src/*.v hashes
    prod = verify_production_sram(root)
    if data.get("production_profile_sha256") != prod["profile_sha256"]:
        raise ValueError("production_profile_sha256 does not match frozen tools/production-profile.json")
    if data.get("production_files_sha256") != prod["files_sha256"]:
        raise ValueError("production_files_sha256 does not match all 20 locked physical inputs")

    # 2. Validate 30-mutant catalog uniquely matches frozen src/*.v
    source_hashes = validate_catalog(root)
    if data.get("source_sha256") != source_hashes:
        raise ValueError("Recorded source_sha256 differs from current frozen src/*.v files")

    # 3. Verify BASELINE golden control passed all 3 layers with 0 mismatches
    base = data.get("baseline", {})
    if base.get("status") != "PASS" or not base.get("compile_ok"):
        raise ValueError("Baseline golden control did not PASS")
    if base.get("layer1_mismatches") != 0 or base.get("layer2_mismatches") != 0:
        raise ValueError("Baseline had nonzero simulation mismatches")
    if base.get("layer1_checked_vectors") != data["workloads"]["layer1"]["vector_count"]:
        raise ValueError("Baseline Layer 1 checked vector count mismatch")
    if base.get("layer2_checked_vectors") != data["workloads"]["layer2"]["vector_count"]:
        raise ValueError("Baseline Layer 2 checked vector count mismatch")
    all_formal = [t for tasks in MODULE_FORMAL_TASKS.values() for t in tasks]
    if base.get("layer3_formal_passed_tasks") != len(all_formal):
        raise ValueError("Baseline did not pass all 7 formal tasks")
    for tname in all_formal:
        trec = base["layer3_tasks"].get(tname, {})
        if trec.get("status") != "PASS" or not trec.get("induction"):
            raise ValueError(f"Baseline formal task {tname} missing PASS/induction")

    # 4. Deterministically verify Layer 1 & Layer 2 golden vector hashes against tools/od128_sim.py
    with tempfile.TemporaryDirectory(prefix="e0089_verify_") as td:
        tpath = Path(td)
        m1 = generate_layer1(tpath / "layer1.hex")
        m2 = generate_layer2(tpath / "layer2.hex")
        if m1["sha256"] != data["workloads"]["layer1"]["sha256"]:
            raise ValueError("Layer 1 golden vector SHA-256 drifted from current tools/od128_sim.py")
        if m2["sha256"] != data["workloads"]["layer2"]["sha256"]:
            raise ValueError("Layer 2 golden vector SHA-256 drifted from current tools/od128_sim.py")

    # 5. Audit all 30 mutant rows against mutants.py and recompute exact rollups
    rows = data.get("mutants", [])
    if len(rows) != len(MUTANTS):
        raise ValueError(f"Expected {len(MUTANTS)} mutant rows, found {len(rows)}")
    expected_by_id = {m.mutant_id: m.to_metadata() for m in MUTANTS}
    seen_ids: set[str] = set()
    for row in rows:
        mid = row.get("mutant_id")
        if not isinstance(mid, str) or mid not in expected_by_id:
            raise ValueError(f"Unknown mutant_id in evidence: {mid}")
        if mid in seen_ids:
            raise ValueError(f"Duplicate mutant_id in evidence: {mid}")
        seen_ids.add(mid)
    missing_ids = sorted(set(expected_by_id) - seen_ids)
    if missing_ids:
        raise ValueError(f"Missing mutant_id entries in evidence: {missing_ids}")

    for row in rows:
        mid = row["mutant_id"]
        exp_m = expected_by_id[mid]
        for field in ("slug", "module", "category", "target_sha256", "replacement_sha256"):
            if row.get(field) != exp_m[field]:
                raise ValueError(f"Mutant {mid} field {field} differs from mutants.py catalog")
        if not row.get("compile_ok"):
            raise ValueError(f"Mutant {mid} did not compile cleanly")
        if row["killed_by_any"] != bool(row["layer1_killed"] or row["layer2_killed"] or row["layer3_formal_killed"]):
            raise ValueError(f"Mutant {mid} killed_by_any boolean inconsistent")
        if row["layer1_killed"] and not row.get("layer1_first_failure"):
            raise ValueError(f"Mutant {mid} marked layer1_killed without first_failure")
        if row["layer2_killed"] and not row.get("layer2_first_failure"):
            raise ValueError(f"Mutant {mid} marked layer2_killed without first_failure")
        if row["layer3_formal_killed"] and not row.get("layer3_failing_tasks"):
            raise ValueError(f"Mutant {mid} marked layer3_formal_killed without failing_tasks")
        for tname, trec in row.get("layer3_tasks", {}).items():
            if trec.get("status") not in ("PASS", "FAIL"):
                raise ValueError(f"Mutant {mid} formal task {tname} has invalid status {trec.get('status')}")

    expected_summary, expected_by_module, expected_by_category = compute_rollups(rows)
    if data.get("summary") != expected_summary:
        raise ValueError("Summary kill-rate arithmetic does not match mutant rows")
    if data.get("by_module") != expected_by_module:
        raise ValueError("Per-module kill-rate arithmetic does not match mutant rows")
    if data.get("by_category") != expected_by_category:
        raise ValueError("Per-category kill-rate arithmetic does not match mutant rows")

    return {
        "status": "PASS_RETAINED_E0089_VERIFICATION",
        "total_mutants": expected_summary["total_mutants"],
        "killed_by_any": expected_summary["killed_by_any"],
        "overall_kill_rate_pct": expected_summary["overall_kill_rate_pct"],
        "layer1_killed": expected_summary["layer1_killed"],
        "layer2_killed": expected_summary["layer2_killed"],
        "layer3_formal_killed": expected_summary["layer3_formal_killed"],
        "result_sha256": sha256_file(result_path),
    }


def run_full_audit(
    *,
    work_dir: Path,
    evidence_dir: Path,
    workers: int,
) -> dict[str, Any]:
    """Execute full 3-layer baseline + 30-mutant audit inside Docker workbench."""
    t_total = time.monotonic()
    started_utc = datetime.now(timezone.utc).isoformat()
    work_dir = work_dir.resolve()
    if (ROOT / "build").resolve() not in work_dir.parents:  # build/ itself would be deleted below
        raise ValueError(f"Scratch work_dir must be inside build/: {work_dir}")
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    production = verify_production_sram(ROOT)
    source_hashes = validate_catalog(ROOT)
    tools_info = collect_tool_versions()
    model_paths = prepare_sram_models(work_dir / "models", production)

    vec_dir = work_dir / "vectors"
    l1_hex = vec_dir / "layer1.hex"
    l2_hex = vec_dir / "layer2.hex"
    l1_meta = generate_layer1(l1_hex)
    l2_meta = generate_layer2(l2_hex)
    print(
        f"[E0089] Generated golden vectors: Layer 1 = {l1_meta['vector_count']} vecs "
        f"({l1_meta['case_count']} cases), Layer 2 = {l2_meta['vector_count']} vecs "
        f"({l2_meta['num_programs']} seeds)",
        flush=True,
    )

    print("[E0089] Running BASELINE golden control across Layers 1, 2, and 3...", flush=True)
    baseline = evaluate_baseline(work_dir, model_paths, l1_hex, l1_meta, l2_hex, l2_meta)
    print(
        f"[E0089] BASELINE PASS: L1={baseline['layer1_checked_vectors']} (0 mismatches, {baseline['layer1_elapsed_s']}s), "
        f"L2={baseline['layer2_checked_vectors']} (0 mismatches, {baseline['layer2_elapsed_s']}s), "
        f"L3={baseline['layer3_formal_passed_tasks']}/{baseline['layer3_formal_total_tasks']} k-induction PASS",
        flush=True,
    )

    print(f"[E0089] Evaluating {len(MUTANTS)} mutants with workers={workers}...", flush=True)
    results_by_id: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {
            pool.submit(
                evaluate_mutant, m, work_dir, model_paths, l1_hex, l1_meta, l2_hex, l2_meta
            ): m
            for m in MUTANTS
        }
        for fut in as_completed(futs):
            m = futs[fut]
            row = fut.result()
            results_by_id[m.mutant_id] = row
            print(
                f"  {row['mutant_id']} ({row['module']:<22} {row['slug']:<32}): "
                f"L1={'KILL' if row['layer1_killed'] else 'surv'}  "
                f"L2={'KILL' if row['layer2_killed'] else 'surv'}  "
                f"L3={'KILL' if row['layer3_formal_killed'] else 'surv'}  "
                f"ANY={'KILLED' if row['killed_by_any'] else 'SURVIVED'} ({row['total_elapsed_s']}s)",
                flush=True,
            )

    ordered_rows = [results_by_id[m.mutant_id] for m in MUTANTS]
    summary, by_module, by_category = compute_rollups(ordered_rows)

    # Confirm frozen production inputs were untouched during execution
    if verify_production_sram(ROOT) != production:
        raise RuntimeError("Production lock changed during mutation run!")

    try:
        git_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        git_head = "unknown"

    finished_utc = datetime.now(timezone.utc).isoformat()
    elapsed_total = round(time.monotonic() - t_total, 4)

    result: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "experiment_id": "E0089",
        "decision_id": "D92",
        "status": EXPECTED_STATUS,
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "total_elapsed_s": elapsed_total,
        "workers": workers,
        "git_head": git_head,
        "tools": tools_info,
        "production_profile_sha256": production["profile_sha256"],
        "production_files_sha256": production["files_sha256"],
        "qualified_source_commit": production["qualified_source_commit"],
        "qualified_netlist_sha256": production["qualified_netlist_sha256"],
        "source_sha256": source_hashes,
        "od128_sim_sha256": sha256_file(ROOT / "tools/od128_sim.py"),
        "tb_vector_replay_sha256": sha256_file(TB_PATH),
        "mutants_catalog_sha256": sha256_file(Path(__file__).resolve().parent / "mutants.py"),
        "formal_suite_mapping": {
            "note": (
                "Frozen production RTL targets od128-sram (interface 0x22, 8-bit PC, 128-word IHP SRAM). "
                "Legacy 5-bit-PC formal/m1_engine.sby and formal/m1_program_store.sby belong to the "
                "archived legacy8 profile; Layer 3 executes the active od128-sram SymbiYosys + Z3 suite "
                "from experiments/full_isa_sim/formal_isa_theorems.sv, experiments/i2c/general_properties.vh, "
                "experiments/i2c/run_prefetch_invariant.py, experiments/i2c/sram_store_properties.vh, "
                "formal/m1_data_store.sby, formal/m1_input_sync.sby, and formal/m1_public_readout.sby."
            ),
            "by_module": {k: list(v) for k, v in MODULE_FORMAL_TASKS.items()},
        },
        "workloads": {
            "layer1": {
                "kind": "directed_protocol_and_loader",
                "vector_count": l1_meta["vector_count"],
                "clock_edges": l1_meta["clock_edges"],
                "comb_probes": l1_meta["comb_probes"],
                "case_count": l1_meta["case_count"],
                "cases": [c["name"] for c in l1_meta["cases"]],
                "sha256": l1_meta["sha256"],
            },
            "layer2": {
                "kind": "constrained_random_full_isa_fuzzer",
                "seed": l2_meta["seed"],
                "num_programs": l2_meta["num_programs"],
                "vector_count": l2_meta["vector_count"],
                "clock_edges": l2_meta["clock_edges"],
                "comb_probes": l2_meta["comb_probes"],
                "sha256": l2_meta["sha256"],
            },
        },
        "baseline": baseline,
        "summary": summary,
        "by_module": by_module,
        "by_category": by_category,
        "mutants": ordered_rows,
    }

    evidence_dir.mkdir(parents=True, exist_ok=True)
    out_json = evidence_dir / "result.json"
    out_json.write_bytes(canonical_json_bytes(result))
    (work_dir / "result.json").write_bytes(canonical_json_bytes(result))

    print(
        f"[E0089] COMPLETE in {elapsed_total}s: "
        f"L1={summary['layer1_killed']}/{summary['total_mutants']} ({summary['layer1_kill_rate_pct']}%), "
        f"L2={summary['layer2_killed']}/{summary['total_mutants']} ({summary['layer2_kill_rate_pct']}%), "
        f"L3={summary['layer3_formal_killed']}/{summary['total_mutants']} ({summary['layer3_formal_kill_rate_pct']}%), "
        f"ANY={summary['killed_by_any']}/{summary['total_mutants']} ({summary['overall_kill_rate_pct']}%)",
        flush=True,
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-retained",
        action="store_true",
        help="Verify retained evidence/E0089-rtl-mutation-kill-matrix/result.json on host without Docker.",
    )
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        default=DEFAULT_EVIDENCE_DIR,
        help="Evidence directory containing or receiving result.json.",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=ROOT / "build/rtl_mutation/run",
        help="Scratch build directory inside build/ for compiled sims and formal proofs.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=min(6, max(1, os.cpu_count() or 1)),
        help="Parallel worker count for mutant evaluation inside Docker.",
    )
    args = parser.parse_args(argv)

    if args.verify_retained:
        summary = verify_retained(args.evidence_dir, ROOT)
        print(json.dumps(summary, indent=2))
        return 0

    run_full_audit(
        work_dir=args.work_dir,
        evidence_dir=args.evidence_dir,
        workers=max(1, args.workers),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
