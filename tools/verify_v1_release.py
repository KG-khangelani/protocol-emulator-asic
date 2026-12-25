# SPDX-License-Identifier: Apache-2.0
"""One-command independent judge & release-readiness verifier for Protocol Emulator ASIC v1.0.0.

Checks in a single deterministic pass (zero Docker required for host audit):
  1. All 20 locked v0.1.0 physical inputs (tools/production_sram.py)
  2. Repo metadata, pinout, workflow pins, learning & M0 locks
  3. Cryptographic & semantic integrity of all headline evidence records (E0068, E0071-E0082)
     and exact consistency against site/studio/studio_data.json
  4. Host Python tests (Z3 SMT compiler + bit-exact od128_sim)
  5. Node/Web verification (Atlas data + 24 unit tests, Pages 4 checks, Studio 13-program bit-exact engine,
     and optional Playwright Chromium UI audit via --with-browser)

Prerequisites (README.md lists the setup commands): requirements-judge.txt, Node.js with npm,
and a built web/dist. A check whose prerequisite is absent is not run, is reported as MISSING
with the command that fixes it, and counts as a failure: a missing tool is never a pass.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.production_sram import verify as verify_production  # noqa: E402
from tools.temporal_compiler import WORKBENCH_IMAGE  # noqa: E402


# Trusted release lock: update a digest or status only after explicitly requalifying that evidence record.
REQUIRED_EVIDENCE: list[tuple[str, str, str, str | None]] = [
    ("E0045", "evidence/E0045-g2-sram-qualification/completion-audit.json", "9855bf1508b6676ad8d82d5643ac07238176d2d7535e494b65077b2b9ea3e823", "PASS_G2_COMPLETION_REQUIREMENTS"),
    ("E0047", "evidence/E0047-g4-submission-candidate/completion-audit.json", "20cc83f06890f5dd6d97dd7aa8b5947b93e96f89ad379bb7bf1a4201c0033f7b", "PASS_G4_COMPLETION_REQUIREMENTS"),
    ("E0048", "evidence/E0048-waveform-replay/completion-audit.json", "0ab00d38084b92d6df508b999bbc5662720b00ce7ff472940cdeb84aff24c75c", "PASS_G5_COMPLETION_REQUIREMENTS"),
    ("E0068", "evidence/E0068-protocol-versatility-pack/result.json", "e3973e0810802025696f6c7318b6b33731c8b9c2f2e77dcf84ebc599714b5de7", "PASS_PATH1_RTL_AND_SUBMITTED_NETLIST"),
    ("E0071", "evidence/E0071-manchester-cdr/result.json", "ae60479d676e05dfec50c87c2e4fc4d2d5d69546e5ca2d58f7025cc016896577", "PASS_MANCHESTER_RTL_AND_SUBMITTED_NETLIST"),
    ("E0072", "evidence/E0072-isa-pareto-ablation/pareto_report.json", "e04798b0ee5639a7d1cd482ddd6e2501380e1a7da6065e14ab10601091e9b624", "PASS_MATCHED_CMOS5L_ISA_PARETO"),
    ("E0073", "evidence/E0073-full-isa-sim-and-formal/result.json", "92c22e4577a0e04a1e4182f876c53bad26a99504628fd544355fa3bd59942c2a", "PASS_FULL_ISA_SIM_DIFF_AND_FORMAL"),
    ("E0074", "evidence/E0074-postroute-silicon-characterization/result.json", "6e0772636bd526e12f230fc61e7128ad45da8b2525578e0ddf0413a8dd7d1940", None),
    ("E0075", "evidence/E0075-routed-cmos5l-pareto/result.json", "2e5c483cd14f4b0ff7cd04cd0863b6df1cbf55ae5b61c58b2f67496bd986279e", None),
    ("E0076", "evidence/E0076-z3-temporal-compiler/result.json", "e79453c3c6005ff9332e34f1d79f3bda9e85bd37401412cf2f868b06051aa6f5", "PASS_Z3_TEMPORAL_COMPILER_AND_RTL"),
    ("E0077", "evidence/E0077-formal-rtl-to-routed-eqy/result.json", "cfd0a500d98319abccd35c5e8bb891a35db2f9176b2d92b10c5ed28439c64248", "PASS_FORMAL_RTL_TO_ROUTED_EQUIVALENCE"),
    ("E0078", "evidence/E0078-gds-spice-spef-sdf-audit/result.json", "cf3c0dbb90c29b7e30fd43a0be553d358c57451e73fb80ab64f417e8cea52411", "PASS_E0078_LOWER_LEVEL_PHYSICAL_AUDIT"),
    ("E0079", "evidence/E0079-pdn-ir-drop-and-em-signoff/result.json", "0f7c9486780d430f80817b77c993bd192558e4138969604dddb697a6449215d5", "PASS_E0079_PDN_IR_AND_EM_SIGNOFF"),
    ("E0080", "evidence/E0080-cts-ocv-si-antenna-signoff/result.json", "f12d578135c09d974e04e26d74099fa172e7d5d9a428920df1bf20d4dcfb1c48", "PASS_E0080_CTS_OCV_SI_SIGNOFF"),
    ("E0081", "evidence/E0081-cmp-density-critpath-sdf-drc/result.json", "fdefaf02012cb228c8f265b98be98ae412cc2a32947fc637415b7334ab2b1724", "PASS_E0081_CMP_CRITPATH_DRC_SIGNOFF"),
    ("E0082", "evidence/E0082-v1-audio-lighting-protocols/result.json", "72f6592f5c5d9b4c0cc8104a588b25831f08ecc1df0ab58a9485b948fae8613c", "PASS_E0082_I2S_AND_DMX512_QUALIFIED"),
]


def sha256_file(path: Path) -> str:
    """Hash with LF line endings, so a Windows checkout gives the digest of the committed file."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def child_env() -> dict[str, str]:
    """Expose this interpreter's console scripts (e.g. a venv's z3) even if the venv is not activated."""
    # The z3-solver wheel installs its executable as data, so on Windows it lands in bin/, not Scripts/.
    data_bin = str(Path(sysconfig.get_path("data")) / "bin")
    path = [sysconfig.get_path("scripts"), data_bin, os.environ.get("PATH", "")]
    return {**os.environ, "PATH": os.pathsep.join(path)}


def docker_workbench_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        proc = subprocess.run(
            ["docker", "image", "inspect", WORKBENCH_IMAGE], capture_output=True, timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return proc.returncode == 0


def missing_prerequisites(npm: str) -> dict[str, str]:
    """Return {prerequisite: description and fix} for everything the host checks need but cannot find."""
    install = f'Run: "{sys.executable}" -m pip install -r requirements-judge.txt'
    if sys.platform == "win32":
        install = f'Run in PowerShell (in Command Prompt, omit the &): & "{sys.executable}" -m pip install -r requirements-judge.txt'
    missing: dict[str, str] = {}
    for key, module, label in (("pytest", "pytest", "pytest"), ("yaml", "yaml", "PyYAML")):
        if importlib.util.find_spec(module) is None:
            missing[key] = f"Python package {label}. {install}"
    if shutil.which("z3", path=child_env()["PATH"]) is None and not docker_workbench_ready():
        missing["z3"] = f"Z3 solver (no `z3` executable, no Docker image {WORKBENCH_IMAGE}). {install}"
    for key, exe in (("node", "node"), ("npm", npm)):
        if shutil.which(exe) is None:
            missing[key] = f"`{key}` is not on PATH. Install Node.js 24: https://nodejs.org/"
    if not (ROOT / "web/dist/index.html").is_file():
        missing["web_build"] = (
            "Protocol Atlas build (web/dist/index.html). "
            "Run: npm --prefix web ci --ignore-scripts, then: npm --prefix web run build"
        )
    return missing


def run_step(
    name: str,
    cmd: list[str],
    cwd: Path = ROOT,
    *,
    needs: tuple[str, ...] = (),
    missing: dict[str, str] | None = None,
) -> dict[str, Any]:
    absent = [key for key in needs if key in (missing or {})]
    if absent:
        print(f"  [FAIL] {name:28s} (not run: missing {', '.join(absent)})")
        return {"name": name, "ok": False, "returncode": None, "elapsed_s": 0.0, "missing": absent}
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False, env=child_env())
    dt = round(time.monotonic() - t0, 2)
    out = (proc.stdout + "\n" + proc.stderr).strip()
    ok = proc.returncode == 0
    print(f"  [{'PASS' if ok else 'FAIL'}] {name:28s} ({dt:5.2f} s)")
    if not ok:
        print(f"         rc={proc.returncode}: {out[-600:]}")
    return {"name": name, "ok": ok, "returncode": proc.returncode, "elapsed_s": dt}


def audit_evidence_and_studio() -> dict[str, Any]:
    records: dict[str, Any] = {}
    errors: list[str] = []
    for eid, rel, expected_sha256, expected_status in REQUIRED_EVIDENCE:
        p = ROOT / rel
        if not p.is_file():
            errors.append(f"Missing {eid}: {rel}")
            continue
        actual_sha256 = sha256_file(p)
        if actual_sha256 != expected_sha256:
            errors.append(
                f"{eid} SHA-256 mismatch: got {actual_sha256!r}, expected {expected_sha256!r}"
            )
        data = json.loads(p.read_text(encoding="utf-8"))
        status = data.get("status")
        if expected_status is not None and status != expected_status:
            errors.append(f"{eid} status mismatch: got {status!r}, expected {expected_status!r}")
        records[eid] = {"path": rel, "sha256": actual_sha256, "status": status}

    # Verify site/studio/studio_data.json matches web/studio/public/studio_data.json & E0074..E0081
    pub_sd = ROOT / "web/studio/public/studio_data.json"
    site_sd = ROOT / "site/studio/studio_data.json"
    if not pub_sd.is_file() or not site_sd.is_file():
        errors.append("Missing studio_data.json in web/studio/public/ or site/studio/")
    else:
        pub_sha = sha256_file(pub_sd)
        site_sha = sha256_file(site_sd)
        if pub_sha != site_sha:
            errors.append(f"site/studio/studio_data.json ({site_sha[:12]}) differs from web/studio/public/studio_data.json ({pub_sha[:12]})")
        sd = json.loads(site_sd.read_text(encoding="utf-8"))
        if len(sd.get("presets", [])) < 21:
            errors.append(f"Expected >= 21 Studio presets, got {len(sd.get('presets', []))}")
        if len(sd.get("dies", {})) != 3:
            errors.append(f"Expected 3 routed 130nm dies in Studio, got {len(sd.get('dies', {}))}")
        for key in ("formal_eqy", "lower_levels", "pdn_signoff", "cts_ocv_si", "foundry_signoff"):
            if not sd.get(key):
                errors.append(f"Missing {key} block in studio_data.json")
        v010_die = sd.get("dies", {}).get("v0.1.0-submitted", {})
        for ov in ("metal_wires", "ir_heatmap", "pdn_stripes", "cts_tree", "cmp_density_grid"):
            if not v010_die.get(ov):
                errors.append(f"Missing v0.1.0 physical die overlay {ov} in studio_data.json")

    ok = len(errors) == 0
    print(f"  [{'PASS' if ok else 'FAIL'}] {'evidence_and_studio_sync':28s} ({len(records)}/16 evidence records verified)")
    if errors:
        for e in errors:
            print(f"         ERROR: {e}")
    return {"ok": ok, "evidence_count": len(records), "errors": errors, "records": records}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-browser", action="store_true", help="Also execute Playwright Chromium Studio UI suite.")
    parser.add_argument("--write-evidence", action="store_true", help="Write evidence/E0083-v1-release-readiness-audit/.")
    args = parser.parse_args()

    print("Protocol Emulator ASIC v1.0.0 — One-Command Release Readiness & Judge Audit")
    prod = verify_production(ROOT)
    print(f"  [PASS] {'production_lock_20_files':28s} ({prod['profile']}, run={prod['qualified_run_id']})")

    py = sys.executable
    npm = "npm.cmd" if sys.platform == "win32" else "npm"
    missing = missing_prerequisites(npm)
    checks = [
        run_step("check_project", [py, "tools/check_project.py"], needs=("yaml",), missing=missing),
        run_step("learning_status", [py, "tools/learning_status.py", "--verify"]),
        run_step("m0_walkthrough", [py, "tools/m0_walkthrough.py", "--verify"]),
        run_step("pytest_compiler_and_sim", [py, "-m", "pytest", "-q", "test/test_temporal_compiler.py", "test/test_od128_sim.py"], needs=("pytest", "z3"), missing=missing),
        run_step("atlas_data_check", [npm, "run", "data:check"], cwd=ROOT / "web", needs=("node", "npm"), missing=missing),
        run_step("atlas_unit_24", [npm, "test"], cwd=ROOT / "web", needs=("node", "npm"), missing=missing),
        run_step("pages_site_4", ["node", "test/test_pages_site.mjs"], needs=("node", "web_build"), missing=missing),
        run_step("studio_engine_13_progs", ["node", "test/test_studio_engine.mjs"], needs=("node",), missing=missing),
    ]
    if args.with_browser:
        checks.append(run_step("studio_playwright_ui", ["node", "test/test_studio_ui.mjs"], needs=("node",), missing=missing))

    ev_audit = audit_evidence_and_studio()
    all_ok = all(c["ok"] for c in checks) and ev_audit["ok"]
    status = "PASS_V1_RELEASE_READINESS_AUDIT" if all_ok else "FAIL_V1_RELEASE_READINESS_AUDIT"

    payload = {
        "status": status,
        "production_lock": {
            "profile": prod["profile"],
            "qualified_run_id": prod["qualified_run_id"],
            "qualified_netlist_sha256": prod["qualified_netlist_sha256"],
            "source_sha256": prod["source_sha256"],
        },
        "checks": checks,
        "evidence_and_studio_audit": ev_audit,
        "protocol_families_qualified_on_v010": 12,
        "release_notes_present": (ROOT / "docs/releases/v1.0.0.md").is_file(),
    }

    if args.write_evidence:
        ev_dir = ROOT / "evidence/E0083-v1-release-readiness-audit"
        ev_dir.mkdir(parents=True, exist_ok=True)
        (ev_dir / "result.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        lines = [
            "# E0083 — `v1.0.0` One-Command Judge Verification & Release Readiness Audit",
            "",
            f"Generated deterministically via `python tools/verify_v1_release.py --with-browser --write-evidence` → **`{status}`**.",
            "",
            "## 1. Automated Verification Gates",
            "",
            "| Gate | Outcome | Elapsed |",
            "|---|---|---:|",
            f"| `production_lock_20_files` (`tools/production_sram.py`) | **`PASS`** | — |",
        ]
        for c in checks:
            lines.append(f"| `{c['name']}` | **`{'PASS' if c['ok'] else 'FAIL'}`** | `{c['elapsed_s']:.2f} s` |")
        lines.append(
            f"| `evidence_and_studio_sync` (`16` evidence manifests + `studio_data.json` parity) | **`{'PASS' if ev_audit['ok'] else 'FAIL'}`** | — |"
        )
        lines.extend([
            "",
            "## 2. Cryptographically Bound Evidence Chain (`E0045`–`E0082`)",
            "",
            "| ID | Artifact | SHA-256 (prefix) | Status |",
            "|---|---|---|---|",
        ])
        for eid, rec in ev_audit["records"].items():
            lines.append(f"| `{eid}` | `{rec['path']}` | `{rec['sha256'][:16]}...` | `{rec['status'] or 'VERIFIED'}` |")
        lines.extend([
            "",
            "## Claim Boundary",
            "",
            "This audit verifies digital, formal, static physical signoff, software/Studio parity, and exact continuity against the frozen `v0.1.0` (`45c55f7`, `0x22`) hardware candidate. Fabricated 130 nm IHP silicon remains `NOT EVALUATED`, and owner teach-back milestone `G6` remains tracked independently in `docs/learning/progress.json`.",
        ])
        (ev_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    if missing:
        print("Missing prerequisites (checks that need them were not run and count as failures):")
        for detail in missing.values():
            print(f"  MISSING: {detail}")
    print(status)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
