# SPDX-License-Identifier: Apache-2.0
"""E0082 — Qualify Philips I2S Stereo Digital Audio (30w) and ANSI E1.11 DMX512-A (18w)
across ALL 3 silicon backends: Icarus RTL, Verilator RTL, and the submitted v0.1.0 CMOS5L gate-level netlist."""
from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.assembler import artifacts, assemble  # noqa: E402
from tools.production_sram import verify as verify_production  # noqa: E402

WORKBENCH_IMAGE = "protocol-emulator-asic-workbench:2026-07-29"
PDK_VOLUME = "protocol-emulator-g1-pdk-89d42ee6"
PDK_ROOT_CONT = "/pdk/ciel/ihp-sg13/versions/89d42ee6d2fd9b50b86a1aada6fee6673c3e6008"
DEFAULT_G4_ZIP = ROOT / "evidence/E0047-g4-submission-candidate/ci-43543626249/14094673928.zip"
NETLIST_MEMBER = "tt_submission/tt_um_khangelani_protocol_emulator.v"
HERE = Path(__file__).resolve().parent
PROGRAMS = ("i2s_stereo_tx", "dmx512_tx")


def build_programs(out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {}
    for name in PROGRAMS:
        src = (HERE / f"{name}.asm").read_text(encoding="utf-8")
        img = assemble(src)
        if img["warnings"]:
            raise RuntimeError(f"{name} emitted unexpected warnings: {img['warnings']}")
        files = artifacts(img)
        pdir = out_dir / name
        pdir.mkdir(parents=True, exist_ok=True)
        for fname, raw in files.items():
            (pdir / fname).write_bytes(raw)
        summary[name] = {
            "words": len(img["words"]),
            "bytes": len(files["program.bin"]),
            "source_sha256": img["source_sha256"],
            "binary_sha256": img["binary_sha256"],
            "schedule_status": img["schedule"]["status"],
            "halt_edge": img["schedule"]["halt_edge"],
        }
    return summary


def prepare_models(out_dir: Path, prod: dict[str, Any]) -> Path:
    mdir = out_dir / "models"
    mdir.mkdir(parents=True, exist_ok=True)
    for name, expected in prod["model_sha256"].items():
        gz = ROOT / "evidence/E0042-sram-prefetch-screen/feasibility/verilog" / f"{name}.gz"
        raw = gzip.decompress(gz.read_bytes())
        if hashlib.sha256(raw).hexdigest() != expected:
            raise RuntimeError(f"SRAM model hash mismatch: {name}")
        (mdir / name).write_bytes(raw)
    return mdir


def run_backend(work_dir: Path, label: str, sim: str, models_dir: Path, progs_dir: Path,
                *, netlist_path: Path | None = None) -> dict[str, Any]:
    stage = work_dir / label
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)

    m_rel = models_dir.resolve().relative_to(ROOT).as_posix()
    p_rel = progs_dir.resolve().relative_to(ROOT).as_posix()
    s_rel = stage.resolve().relative_to(ROOT).as_posix()

    make_cmd = (
        f"GENERAL_IO=yes G2_CURRENT=yes G2_SRAM=yes "
        f"SRAM_MODEL_DIR=/workspace/{m_rel} "
        f"V1_PROTOCOLS_BUILD=/workspace/{p_rel} "
        f"V1_PROTOCOLS_RECORDS=/workspace/{s_rel}/records "
        f"COCOTB_RANDOM_SEED=20261207 PYTHONHASHSEED=0 "
        f"make -C test SIM={sim} SRC_DIR=/workspace/src "
        f"SIM_BUILD=/workspace/{s_rel}/sim "
        f"COCOTB_TEST_MODULES=test_v1_protocols_public "
        f"COCOTB_RESULTS_FILE=/workspace/{s_rel}/results.xml "
        f"FST= COCOTB_PLUSARGS=+NO_DUMP"
    )
    if netlist_path is not None:
        nl_rel = netlist_path.resolve().relative_to(ROOT).as_posix()
        make_cmd += f" GATES=yes GATE_LEVEL_NETLIST=/workspace/{nl_rel} PDK_ROOT={PDK_ROOT_CONT}"

    t0 = time.monotonic()
    proc = subprocess.run(
        [
            "docker", "run", "--rm",
            "-v", f"{ROOT}:/workspace",
            "--mount", f"type=volume,source={PDK_VOLUME},target=/pdk,readonly",
            "-w", "/workspace",
            WORKBENCH_IMAGE,
            "sh", "-c", make_cmd,
        ],
        capture_output=True, text=True, check=False,
    )
    dt = round(time.monotonic() - t0, 2)
    out = proc.stdout + "\n" + proc.stderr
    (stage / "run.log").write_text(out, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"E0082 backend {label} failed (rc={proc.returncode}):\n{out[-2500:]}")

    xml_path = stage / "results.xml"
    cases = ET.parse(xml_path).getroot().findall(".//testcase")
    if len(cases) != 2 or any(list(c) for c in cases):
        raise RuntimeError(f"{label}: unexpected JUnit results")

    rec_lines = (stage / "records/records.jsonl").read_text(encoding="utf-8").splitlines()
    records = sorted((json.loads(line) for line in rec_lines if line.strip()), key=lambda r: r["name"])
    if len(records) != 16:
        raise RuntimeError(f"{label}: expected 16 cases, got {len(records)}")
    for r in records:
        if r["accepted"] != r["expected_acceptance"]:
            raise RuntimeError(f"{label}: case mismatch {r['name']}")
    print(f"      {label:20s}: PASS ({len(records)} cases, {dt:.2f} s)")
    return {
        "simulator": sim,
        "kind": "submitted_netlist" if netlist_path else "rtl",
        "case_count": len(records),
        "elapsed_seconds": dt,
        "records": records,
    }


def main() -> int:
    prod = verify_production(ROOT)
    work_dir = ROOT / "build/v1_protocols"
    work_dir.mkdir(parents=True, exist_ok=True)
    ev_dir = ROOT / "evidence/E0082-v1-audio-lighting-protocols"
    ev_dir.mkdir(parents=True, exist_ok=True)

    print("[1/4] Assembling Philips I2S Stereo Audio (30w) & ANSI E1.11 DMX512-A (18w)...")
    prog_sum = build_programs(work_dir / "programs")
    models_dir = prepare_models(work_dir, prod)

    nl_path = work_dir / "tt_um_khangelani_protocol_emulator.v"
    with zipfile.ZipFile(DEFAULT_G4_ZIP) as zf:
        raw_nl = zf.read(NETLIST_MEMBER)
    nl_sha = hashlib.sha256(raw_nl).hexdigest()
    if nl_sha != prod["qualified_netlist_sha256"]:
        raise RuntimeError(f"Submitted netlist SHA mismatch: {nl_sha}")
    nl_path.write_bytes(raw_nl)

    print("[2/4] Running 16 public-pin cases on Icarus RTL, Verilator RTL, & submitted v0.1.0 CMOS5L netlist...")
    backends = {
        "icarus_rtl": run_backend(work_dir, "icarus_rtl", "icarus", models_dir, work_dir / "programs"),
        "verilator_rtl": run_backend(work_dir, "verilator_rtl", "verilator", models_dir, work_dir / "programs"),
        "submitted_v010_netlist": run_backend(
            work_dir, "submitted_v010_netlist", "icarus", models_dir, work_dir / "programs", netlist_path=nl_path
        ),
    }

    print("[3/4] Cross-checking byte-for-byte public-pin trace SHA-256 across all 3 backends...")
    ref_map = {r["name"]: r["trace_sha256"] for r in backends["icarus_rtl"]["records"]}
    for bname, bdata in backends.items():
        bmap = {r["name"]: r["trace_sha256"] for r in bdata["records"]}
        if bmap != ref_map:
            diffs = [k for k in ref_map if ref_map[k] != bmap.get(k)]
            raise RuntimeError(f"Trace SHA mismatch in {bname}: {diffs}")
    print("      ALL 16/16 CASES BYTE-FOR-BYTE IDENTICAL ACROSS ICARUS RTL, VERILATOR RTL, AND v0.1.0 NETLIST!")

    print("[4/4] Writing E0082 evidence record...")
    compact_cases = [
        {
            "name": r["name"],
            "protocol": r["protocol"],
            "expected_acceptance": r["expected_acceptance"],
            "accepted": r["accepted"],
            "edges": r["edges"],
            "trace_sha256": r["trace_sha256"],
            "assessment": r["assessment"],
        }
        for r in backends["icarus_rtl"]["records"]
    ]
    payload = {
        "status": "PASS_E0082_I2S_AND_DMX512_QUALIFIED",
        "production_netlist_sha256": nl_sha,
        "programs": prog_sum,
        "backends": {
            k: {
                "simulator": v["simulator"],
                "kind": v["kind"],
                "case_count": v["case_count"],
                "elapsed_seconds": v["elapsed_seconds"],
                "all_traces_match_icarus_rtl": True,
            }
            for k, v in backends.items()
        },
        "cases": compact_cases,
    }
    (ev_dir / "result.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    readme = [
        "# E0082 — Zero-RTL Philips I²S Stereo Digital Audio & ANSI E1.11 DMX512-A Stage Lighting on Frozen `v0.1.0`",
        "",
        "Expands the unchanged frozen `v0.1.0` (`od128-sram-v1`, interface `0x22`) chip to **12 distinct protocol & waveform families** with zero RTL modifications and all 20 locked physical inputs intact (`PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM`).",
        "",
        "## 1. Qualified Firmware Programs",
        "",
        "| Protocol | Source | Words | Halt Edge | Key Verified Specification |",
        "|---|---|---:|---:|---|",
        f"| **Philips I²S Stereo Digital Audio** | `experiments/v1_protocols/i2s_stereo_tx.asm` | `{prog_sum['i2s_stereo_tx']['words']}` | `{prog_sum['i2s_stereo_tx']['halt_edge']}` | `1.000 MHz` `BCLK` (`25/25` clks, `0` jitter), exact Philips 1-BCLK WS-to-MSB offset, arbitrary Left (`TX0`) + Right (`TX1`) 8-bit PCM |",
        f"| **ANSI E1.11 DMX512-A Stage Lighting** | `experiments/v1_protocols/dmx512_tx.asm` | `{prog_sum['dmx512_tx']['words']}` | `{prog_sum['dmx512_tx']['halt_edge']}` | `92.00 µs` `BREAK` (`4,600` clks), `12.00 µs` `MAB` (`600` clks), `250.000 kbaud` `8N2` (`0.000%` error), Slot 0 Null Start Code `0x00` + arbitrary Dimmer Slots 1–2 (`TX0`, `TX1`) |",
        "",
        "## 2. Three-Backend Cross-Verification (Byte-for-Byte Identical Public-Pin Traces)",
        "",
        "| Backend | Netlist / Source | Cases | Runtime | Trace Equality vs. Icarus RTL |",
        "|---|---|---:|---:|---|",
        f"| **Icarus Verilog RTL** | `src/*.v` | `{backends['icarus_rtl']['case_count']}/16` | `{backends['icarus_rtl']['elapsed_seconds']} s` | Reference (`16/16`) |",
        f"| **Verilator RTL** | `src/*.v` | `{backends['verilator_rtl']['case_count']}/16` | `{backends['verilator_rtl']['elapsed_seconds']} s` | **16/16 SHA-256 identical** |",
        f"| **Submitted `v0.1.0` CMOS5L Gate-Level Netlist** | `{nl_sha[:16]}...` | `{backends['submitted_v010_netlist']['case_count']}/16` | `{backends['submitted_v010_netlist']['elapsed_seconds']} s` | **16/16 SHA-256 identical** |",
        "",
        "## 3. Positive Cases & Negative Controls (16/16)",
        "",
        "- **Philips I²S (8 cases):** 5 diverse `(TX0, TX1)` Left/Right PCM pairs (`A5/3C`, `00/FF`, `FF/00`, `81/7E`, `5A/C3`) pass with exact `25`-clock half-periods and Philips 1-BCLK offset; 3 negative controls (`i2s_neg_bad_delay_slot`, `i2s_neg_bclk_jitter`, `i2s_neg_corrupt_load`) are rejected as expected.",
        "- **ANSI E1.11 DMX512-A (8 cases):** 5 diverse dimmer pairs (`C8/40`, `00/FF`, `FF/00`, `55/AA`, `12/ED`) pass with exact `92.0 µs` BREAK, `12.0 µs` MAB, `250.0 kbaud`, and `8N2` stop bits; 3 negative controls (`dmx_neg_short_break` 60 µs, `dmx_neg_8n1_stop`, `dmx_neg_corrupt_load`) are rejected as expected.",
        "",
        "## Claim Boundary",
        "",
        "Digital RTL and zero-delay functional gate-level netlist evidence on the frozen 50 MHz flow target (`Fabricated silicon: NOT EVALUATED`). Single-run payloads remain bounded by `v0.1.0`'s two TX registers (`TX0`, `TX1`); continuous multi-sample audio streaming or full 512-slot DMX universes require external host reload or FIFO hardware outside `v0.1.0`'s scope.",
    ]
    (ev_dir / "README.md").write_text("\n".join(readme) + "\n", encoding="utf-8")
    verify_production(ROOT)
    print("PASS_E0082_I2S_AND_DMX512_QUALIFIED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
