# SPDX-License-Identifier: Apache-2.0
"""One-command deterministic verifier for the Programmability Research Programme v0.2 (G7-G11).

Executes six verification stages in a single read-only pass (zero Docker required,
zero mutation of upstream E0084-E0087 evidence or frozen v1.0.0 inputs):
  1. DAG & immutability validation via tools/programme_goals.py (0 overlaps, >= 51 protected v1.0.0 paths)
  2. Cryptographic handoff verification for G7-G10 (and G11 if present) + SHA-256/status checks on E0084-E0087
  3. Read-only live re-execution of G7, G8, G9, and G10 runners (verifying 0 upstream SHA-256 drift)
  4. Pytest regression across test_programme_goals, test_v1_inventory, test_astronomy_timestamp,
     test_isa_spec_conformance, and test_scientific_workloads (with -p no:cacheprovider)
  5. Report (docs/reports/programmability-research-v0.2-report.md), D91 decision, and Wave 3 shared-index
     rollup integrity checks
  6. Full tools/verify_v1_release.py audit (PASS_V1_RELEASE_READINESS_AUDIT: zero v1.0.0 regression,
     Atlas data:check, and Studio parity)
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import programme_goals as pg  # noqa: E402

PASS_STATUS = "PASS_G11_PROGRAMMABILITY_RESEARCH_REPORT"
FAIL_STATUS = "FAIL_G11_PROGRAMMABILITY_RESEARCH_REPORT"
EVIDENCE_SCHEMA = "g11-programmability-research-programme-v1"
DEFAULT_REPORT_REL = "docs/reports/programmability-research-v0.2-report.md"
DEFAULT_DECISION_REL = "docs/decisions/0091-g11-programmability-research-report.md"
DEFAULT_EVIDENCE_DIR = ROOT / "evidence/E0088-programmability-research-report"

UPSTREAM_GOALS: tuple[str, ...] = ("G7", "G8", "G9", "G10")

LIVE_UPSTREAM_RUNNERS: tuple[tuple[str, str, str], ...] = (
    ("g7_audit_v1_inventory", "tools/audit_v1_inventory.py", "PASS_G7_V1_CAPABILITY_INVENTORY"),
    ("g8_astronomy_timestamp_demo", "experiments/astronomy_timestamp/run_demo.py", "PASS_G8_ASTRONOMY_TIMESTAMP_DEMO"),
    ("g9_isa_spec_conformance", "tools/check_isa_spec_conformance.py", "PASS_G9_COMPARATIVE_AND_ISA_SPEC"),
    ("g10_scientific_workloads_suite", "experiments/scientific_workloads/run_suite.py", "PASS_G10_WORKLOADS_AND_V2_RFC"),
)

PROGRAMME_PYTEST_FILES: tuple[str, ...] = (
    "test/test_programme_goals.py",
    "test/test_v1_inventory.py",
    "test/test_astronomy_timestamp.py",
    "test/test_isa_spec_conformance.py",
    "test/test_scientific_workloads.py",
)

REQUIRED_REPORT_HEADING_PATTERNS: tuple[tuple[str, str], ...] = (
    ("executive_summary_r1_r5", r"(?im)^##\s+.*Executive Summary.*R1.*R5"),
    ("workload_classification_provenance", r"(?im)^##\s+.*Workload Classification"),
    ("comparative_synthesis_g9", r"(?im)^##\s+.*Comparative Synthesis"),
    ("negative_results_falsified_assumptions", r"(?im)^##\s+.*Negative Results\s*&\s*Falsified Assumptions"),
    ("r5_v2_evolution_summary", r"(?im)^##\s+.*R5\s+`?v2`?\s+Evolution"),
    ("peer_critique_collaboration_gate", r"(?im)^##\s+.*Peer Critique\s*&\s*External Collaboration Readiness Gate"),
    ("reproduction_instructions", r"(?im)^##\s+.*Reproduction"),
)

REQUIRED_REPORT_MARKERS: tuple[str, ...] = (
    "E0084",
    "E0085",
    "E0086",
    "E0087",
    "E0088",
    "REPRESENTABLE_ON_V1",
    "REPRESENTABLE_WITH_HOST_ADAPTER",
    "UNSUPPORTED_BY_V1_ISA",
    "INCONCLUSIVE",
    "OFFLINE_SYNTHETIC_FIXTURE",
    "MODEL_SIMULATION",
    "FPGA_SURROGATE",
    "POST_ROUTE_SIGNOFF",
    "FABRICATED_SILICON",
    "NOT_EVALUATED",
    "E0075",
    "+5.28%",
    "63.82 MHz",
    "E0073",
    "Theorem T3",
    "PROPOSE_BOUNDED_V2_BRANCH",
    "18 January 2027",
    "SAAO",
    "CASPER",
    "verify_research_programme.py",
)

SHARED_INDEX_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "docs/state.md": ("G7", "G8", "G9", "G10", "G11", "E0084", "E0085", "E0086", "E0087", "E0088", "D91"),
    "docs/goals.md": (
        "COMPLETE 2026-12-07",
        "E0084",
        "E0085",
        "E0086",
        "E0087",
        "E0088",
        "D87",
        "D88",
        "D89",
        "D90",
        "D91",
    ),
    "docs/backlog.md": (
        "G7-INV-T01",
        "G8-ASTRO-T01",
        "G9-COMP-T01",
        "G10-WORK-T01",
        "G11-REP-T01",
        "DONE 2026-12-07",
        "E0084",
        "E0088",
        "D91",
    ),
    "docs/research-ledger.md": (
        "E0084",
        "E0085",
        "E0086",
        "E0087",
        "E0088",
        "D91",
        "NOT_EVALUATED",
        "| H1 |",
        "| H2 |",
        "| H3 |",
        "| H4 |",
    ),
    "evidence/README.md": ("E0084", "E0085", "E0086", "E0087", "E0088"),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_head_file_reader(root: Path) -> pg.FileBytesReader:
    """Return a reader for canonical committed bytes from this repository's HEAD tree."""
    resolved_root = root.resolve()
    top = subprocess.run(
        ["git", "-C", str(resolved_root), "rev-parse", "--show-toplevel", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if top.returncode != 0:
        detail = top.stderr.strip() or "not a Git repository"
        raise ValueError(f"canonical Git HEAD is unavailable: {detail}")
    directory, revision = top.stdout.splitlines()
    if Path(directory).resolve() != resolved_root:
        raise ValueError("verification root must be the Git repository root")

    def read_committed(path: Path) -> bytes:
        try:
            rel = path.resolve().relative_to(resolved_root).as_posix()
        except ValueError as exc:
            raise ValueError(f"path escapes verification root: {path}") from exc
        blob = subprocess.run(
            ["git", "-C", str(resolved_root), "cat-file", "blob", f"{revision}:{rel}"],
            capture_output=True,
            check=False,
        )
        if blob.returncode != 0:
            detail = blob.stderr.decode("utf-8", errors="replace").strip()
            raise ValueError(f"{rel} has no canonical blob in Git HEAD: {detail}")
        return blob.stdout

    return read_committed


def audit_reader(root: Path, canonical_git: bool) -> pg.FileBytesReader | None:
    if not canonical_git:
        return None
    try:
        return git_head_file_reader(root)
    except (OSError, ValueError) as exc:
        # Keep all audits fail-closed while allowing the CLI to write a failure report.
        reason = str(exc)

        def unavailable(path: Path) -> bytes:
            raise ValueError(reason)

        return unavailable


def run_subprocess_step(name: str, cmd: list[str], cwd: Path) -> dict[str, Any]:
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)
    dt = round(time.monotonic() - t0, 2)
    combined = (proc.stdout + "\n" + proc.stderr).strip()
    ok = proc.returncode == 0
    return {
        "name": name,
        "command": " ".join(cmd),
        "ok": ok,
        "returncode": proc.returncode,
        "elapsed_s": dt,
        "stdout_tail": proc.stdout.strip()[-500:],
        "stderr_tail": proc.stderr.strip()[-500:],
        "combined_output": combined,
    }


def verify_programme_graph_and_handoffs(
    root: Path = ROOT,
    graph_path: Path | None = None,
    *,
    min_protected_paths: int = 51,
    require_g11_done: bool = False,
    canonical_git: bool = True,
) -> dict[str, Any]:
    """Validate goal-graph DAG, protected v1.0.0 locks, G7-G10 (and G11 if present) handoffs, and E0084-E0087."""
    return _audit_graph(root, graph_path, min_protected_paths, require_g11_done, audit_reader(root, canonical_git))


def _audit_graph(
    root: Path, graph_path: Path | None, min_protected_paths: int,
    require_g11_done: bool, committed_bytes: pg.FileBytesReader | None,
) -> dict[str, Any]:
    gpath = graph_path if graph_path is not None else (root / "docs/programme/goal-graph.json")
    errors: list[str] = []
    source = "git:HEAD" if committed_bytes is not None else "working-tree"

    try:
        graph = (
            json.loads(committed_bytes(gpath).decode("utf-8"))
            if committed_bytes is not None
            else pg.load_graph(gpath)
        )
    except (OSError, ValueError) as exc:
        prefix = "CANONICAL_GIT" if committed_bytes is not None else "GRAPH"
        return {
            "ok": False,
            "errors": [f"{prefix}: {exc}"],
            "goal_order": [],
            "all_upstream_done": False,
            "g11_state": "UNKNOWN",
            "all_complete": False,
            "hash_source": source,
            "protected_path_count": 0,
            "handoffs": {},
            "upstream_evidence": {},
        }
    graph_errors = pg.validate_graph(graph, root, check_specs_exist=True)
    errors.extend(f"GRAPH: {e}" for e in graph_errors)

    protected = pg.all_protected_paths(graph, root)
    if len(protected) < min_protected_paths:
        errors.append(
            f"GRAPH: expected >= {min_protected_paths} protected v1.0.0 paths, got {len(protected)}"
        )

    evaluation = pg.evaluate_programme(graph, root, read_bytes=committed_bytes)
    if evaluation["invalid_goals"]:
        for gid in evaluation["invalid_goals"]:
            gerrs = evaluation["goals"][gid]["errors"]
            errors.append(f"HANDOFF[{gid}]: INVALID_HANDOFF ({'; '.join(gerrs)})")

    by_id = {g["id"]: g for g in graph.get("goals", [])}
    handoffs_summary: dict[str, Any] = {}
    upstream_evidence: dict[str, Any] = {}

    for gid in evaluation["order"]:
        ginfo = evaluation["goals"][gid]
        goal = by_id[gid]
        hpath = root / pg.norm_rel(goal["handoff_path"])
        handoff_record: dict[str, Any] = {
            "state": ginfo["state"],
            "handoff_path": pg.norm_rel(goal["handoff_path"]),
            "errors": list(ginfo["errors"]),
        }
        if hpath.is_file():
            try:
                handoff_record["handoff_sha256"] = pg.sha256_file(hpath, committed_bytes)
            except Exception as exc:
                errors.append(f"HANDOFF[{gid}]: canonical Git read failed: {exc}")
        handoffs_summary[gid] = handoff_record

        if gid in UPSTREAM_GOALS:
            if ginfo["state"] != "DONE":
                errors.append(f"HANDOFF[{gid}]: expected state DONE, got {ginfo['state']}")
            res_rel = pg.norm_rel(goal["expected_result_path"])
            res_file = root / res_rel
            if not res_file.is_file():
                errors.append(f"EVIDENCE[{gid}]: missing {res_rel}")
            else:
                try:
                    result_bytes = pg.read_file_bytes(res_file, committed_bytes)
                    res_sha = hashlib.sha256(result_bytes).hexdigest()
                    rdata = json.loads(result_bytes.decode("utf-8"))
                except Exception as exc:
                    errors.append(
                        f"EVIDENCE[{gid}]: canonical Git content unavailable or invalid in {res_rel}: {exc}"
                    )
                    res_sha = "UNAVAILABLE"
                    rdata = {}
                actual_status = rdata.get("status")
                expected_status = goal["expected_status"]
                if actual_status != expected_status:
                    errors.append(
                        f"EVIDENCE[{gid}]: {res_rel} status {actual_status!r} != expected {expected_status!r}"
                    )
                if hpath.is_file():
                    try:
                        hdata = json.loads(
                            pg.read_file_bytes(hpath, committed_bytes).decode("utf-8")
                        )
                    except Exception as exc:
                        errors.append(f"HANDOFF[{gid}]: canonical Git content unavailable or invalid: {exc}")
                        hdata = {}
                    recorded_sha = hdata.get("evidence_result_sha256")
                    if recorded_sha != res_sha:
                        errors.append(
                            f"EVIDENCE[{gid}]: {res_rel} SHA-256 {res_sha} != handoff digest {recorded_sha!r}"
                        )
                upstream_evidence[gid] = {
                    "path": res_rel,
                    "sha256": res_sha,
                    "status": actual_status,
                    "expected_status": expected_status,
                    "ok": actual_status == expected_status,
                }
        elif gid == "G11":
            if require_g11_done and ginfo["state"] != "DONE":
                errors.append(f"HANDOFF[G11]: expected state DONE, got {ginfo['state']}")
            elif ginfo["state"] not in ("READY", "DONE"):
                errors.append(f"HANDOFF[G11]: expected READY or DONE, got {ginfo['state']}")

    return {
        "ok": len(errors) == 0,
        "goal_order": evaluation["order"],
        "protected_path_count": len(protected),
        "all_upstream_done": all(handoffs_summary.get(g, {}).get("state") == "DONE" for g in UPSTREAM_GOALS),
        "g11_state": handoffs_summary.get("G11", {}).get("state", "UNKNOWN"),
        "all_complete": evaluation["all_complete"],
        "hash_source": source,
        "handoffs": handoffs_summary,
        "upstream_evidence": upstream_evidence,
        "errors": errors,
    }


def verify_report_structure(
    report_path: Path, root: Path | None = None, *, read_bytes: pg.FileBytesReader | None = None
) -> dict[str, Any]:
    """Validate docs/reports/programmability-research-v0.2-report.md sections and required honest boundaries."""
    errors: list[str] = []
    try:
        rel_display = (
            report_path.resolve().relative_to(root.resolve()).as_posix()
            if root is not None
            else report_path.as_posix()
        )
    except ValueError:
        rel_display = report_path.as_posix()
    try:
        data = pg.read_file_bytes(report_path, read_bytes)
        text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, ValueError) as exc:
        return {
            "ok": False,
            "path": rel_display,
            "sha256": None,
            "line_count": 0,
            "headings_verified": 0,
            "headings_total": len(REQUIRED_REPORT_HEADING_PATTERNS),
            "markers_verified": 0,
            "markers_total": len(REQUIRED_REPORT_MARKERS),
            "missing_headings": [name for name, _ in REQUIRED_REPORT_HEADING_PATTERNS],
            "missing_markers": list(REQUIRED_REPORT_MARKERS),
            "errors": [f"REPORT: cannot read {rel_display}: {exc}"],
        }

    missing_headings: list[str] = []
    for name, pattern in REQUIRED_REPORT_HEADING_PATTERNS:
        if not re.search(pattern, text):
            missing_headings.append(name)
            errors.append(f"REPORT: missing required section heading {name!r} (pattern {pattern})")

    missing_markers: list[str] = []
    for marker in REQUIRED_REPORT_MARKERS:
        if marker not in text:
            missing_markers.append(marker)
            errors.append(f"REPORT: missing required marker {marker!r}")

    # Verify collaboration readiness section explicitly states SAAO / CASPER remain NOT_EVALUATED
    collab_match = re.search(
        r"(?is)^##\s+.*Peer Critique\s*&\s*External Collaboration Readiness Gate.*?(?=^##\s+|\Z)",
        text,
        flags=re.MULTILINE,
    )
    if collab_match is not None:
        collab_block = collab_match.group(0)
        for token in ("SAAO", "CASPER", "NOT_EVALUATED"):
            if token not in collab_block:
                errors.append(f"REPORT: collaboration readiness section missing {token!r}")

    neg_match = re.search(
        r"(?is)^##\s+.*Negative Results\s*&\s*Falsified Assumptions.*?(?=^##\s+|\Z)",
        text,
        flags=re.MULTILINE,
    )
    if neg_match is not None:
        neg_block = neg_match.group(0)
        for token in ("UNSUPPORTED_BY_V1_ISA", "PIO", "FlexIO", "E0075", "E0073", "NOT_EVALUATED"):
            if token not in neg_block:
                errors.append(f"REPORT: negative results section missing {token!r}")

    return {
        "ok": len(errors) == 0,
        "path": rel_display,
        "sha256": hashlib.sha256(data).hexdigest(),
        "line_count": len(text.splitlines()),
        "headings_verified": len(REQUIRED_REPORT_HEADING_PATTERNS) - len(missing_headings),
        "headings_total": len(REQUIRED_REPORT_HEADING_PATTERNS),
        "markers_verified": len(REQUIRED_REPORT_MARKERS) - len(missing_markers),
        "markers_total": len(REQUIRED_REPORT_MARKERS),
        "missing_headings": missing_headings,
        "missing_markers": missing_markers,
        "errors": errors,
    }


def verify_shared_index_rollup(
    root: Path = ROOT, *, read_bytes: pg.FileBytesReader | None = None
) -> dict[str, Any]:
    """Verify Wave 3 shared-index rollup files and D91 decision file without altering Atlas H1-H4 rows."""
    errors: list[str] = []
    files_checked: dict[str, dict[str, Any]] = {}

    requirements = {
        DEFAULT_DECISION_REL: ("D91", "E0088", "programmability-research-v0.2-report.md", "NOT_EVALUATED"),
        **SHARED_INDEX_REQUIREMENTS,
    }
    for rel, required_tokens in requirements.items():
        try:
            data = pg.read_file_bytes(root / rel, read_bytes)
            text = data.decode("utf-8")
        except (OSError, ValueError) as exc:
            errors.append(f"ROLLUP: cannot read {rel}: {exc}")
            files_checked[rel] = {"sha256": None, "ok": False}
            continue
        missing = [tok for tok in required_tokens if tok not in text]
        if missing:
            errors.append(f"ROLLUP: {rel} missing required tokens {missing}")
        if rel == "docs/research-ledger.md":
            # Ensure exactly one table row starts with each | H1 | .. | H4 | so Atlas parsing stays exact
            for hid in ("H1", "H2", "H3", "H4"):
                matches = [ln for ln in text.splitlines() if ln.startswith(f"| {hid} |")]
                if len(matches) != 1:
                    errors.append(
                        f"ROLLUP: docs/research-ledger.md expected exactly 1 row starting with '| {hid} |', found {len(matches)}"
                    )
        files_checked[rel] = {"sha256": hashlib.sha256(data).hexdigest(), "ok": len(missing) == 0}

    return {
        "ok": len(errors) == 0,
        "files_checked": files_checked,
        "errors": errors,
    }


def run_live_upstream_verifiers(
    root: Path = ROOT,
    *,
    python_exe: str | None = None,
    upstream_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Re-execute G7, G8, G9, and G10 scripts read-only (no --write-evidence) and confirm 0 hash drift."""
    py = python_exe or sys.executable
    pre_hashes: dict[str, str] = {}
    if upstream_evidence:
        for gid, info in upstream_evidence.items():
            p = root / info["path"]
            if p.is_file():
                pre_hashes[gid] = sha256_file(p)

    steps: list[dict[str, Any]] = []
    errors: list[str] = []
    for name, script_rel, expected_token in LIVE_UPSTREAM_RUNNERS:
        script_path = root / script_rel
        if not script_path.is_file():
            steps.append({"name": name, "ok": False, "returncode": -1, "elapsed_s": 0.0, "expected_token": expected_token})
            errors.append(f"LIVE[{name}]: missing script {script_rel}")
            continue
        res = run_subprocess_step(name, [py, "-B", script_rel], cwd=root)
        token_found = expected_token in res["combined_output"]
        step_ok = res["ok"] and token_found
        if not step_ok:
            errors.append(
                f"LIVE[{name}]: rc={res['returncode']}, expected_token_found={token_found} ({expected_token})"
            )
        steps.append(
            {
                "name": name,
                "script": script_rel,
                "expected_token": expected_token,
                "token_found": token_found,
                "returncode": res["returncode"],
                "elapsed_s": res["elapsed_s"],
                "ok": step_ok,
            }
        )

    drift_detected: list[str] = []
    if upstream_evidence:
        for gid, old_sha in pre_hashes.items():
            p = root / upstream_evidence[gid]["path"]
            new_sha = sha256_file(p) if p.is_file() else "MISSING"
            if new_sha != old_sha:
                drift_detected.append(gid)
                errors.append(f"LIVE: upstream evidence {gid} drifted during read-only run ({old_sha} -> {new_sha})")

    return {
        "ok": len(errors) == 0,
        "steps": steps,
        "zero_upstream_drift": len(drift_detected) == 0,
        "errors": errors,
    }


def run_programme_pytest_suite(root: Path = ROOT, *, python_exe: str | None = None) -> dict[str, Any]:
    """Run upstream programme pytest suite (G7-G10 + programme_goals) without cache clutter."""
    py = python_exe or sys.executable
    cmd = [py, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", *PROGRAMME_PYTEST_FILES]
    res = run_subprocess_step("programme_pytest_suite", cmd, cwd=root)
    return {
        "ok": res["ok"],
        "files": list(PROGRAMME_PYTEST_FILES),
        "returncode": res["returncode"],
        "elapsed_s": res["elapsed_s"],
        "summary_line": res["stdout_tail"].splitlines()[-1] if res["stdout_tail"] else "",
        "errors": [] if res["ok"] else [f"PYTEST: rc={res['returncode']} ({res['stdout_tail'][-250:]})"],
    }


def run_v1_release_check(root: Path = ROOT, *, python_exe: str | None = None) -> dict[str, Any]:
    """Run tools/verify_v1_release.py to confirm zero v1.0.0 regression, Atlas data:check, and Studio parity."""
    py = python_exe or sys.executable
    res = run_subprocess_step("verify_v1_release", [py, "-B", "tools/verify_v1_release.py"], cwd=root)
    token_ok = "PASS_V1_RELEASE_READINESS_AUDIT" in res["combined_output"]
    ok = res["ok"] and token_ok
    return {
        "ok": ok,
        "status": "PASS_V1_RELEASE_READINESS_AUDIT" if ok else "FAIL_V1_RELEASE_READINESS_AUDIT",
        "returncode": res["returncode"],
        "elapsed_s": res["elapsed_s"],
        "errors": [] if ok else [f"V1_RELEASE: rc={res['returncode']}, token_ok={token_ok}"],
    }


def render_e0088_readme(result: dict[str, Any]) -> str:
    gh = result["graph_and_handoffs"]
    rep = result["report_audit"]
    roll = result["rollup_audit"]
    live = result["live_upstream_checks"]
    pyt = result["programme_pytest"]
    v1 = result["v1_release_check"]

    lines = [
        "# E0088 — G11 `v0.2` Programmability Research Report, One-Command Verifier & Shared-Index Rollup",
        "",
        f"Generated deterministically via `.venv\\Scripts\\python.exe -B tools\\verify_research_programme.py --write-evidence` → **`{result['status']}`**.",
        "",
        "- **Decision:** [`D91`](../../docs/decisions/0091-g11-programmability-research-report.md)",
        f"- **Version-Specific Research Report:** [`docs/reports/programmability-research-v0.2-report.md`](../../docs/reports/programmability-research-v0.2-report.md) (`{rep['line_count']}` lines, SHA-256 `{rep['sha256'][:16]}...`)",
        f"- **Frozen `v1.0.0` Zero-Regression Gate (`tools/verify_v1_release.py`):** **`{v1['status']}`** (`{v1['elapsed_s']:.2f} s`)",
        "",
        "## 1. Automated Verification Gates",
        "",
        "| Gate | Outcome | Details |",
        "|---|---|---|",
        f"| `programme_graph_and_handoffs` | **`{'PASS' if gh['ok'] else 'FAIL'}`** | `{len(gh['goal_order'])}` goals, `0` overlaps, `{gh['protected_path_count']}` protected `v1.0.0` paths, `G7`–`G10` `DONE` |",
    ]
    for st in live["steps"]:
        lines.append(
            f"| `live:{st['name']}` (read-only) | **`{'PASS' if st['ok'] else 'FAIL'}`** | `{st['expected_token']}` (`{st['elapsed_s']:.2f} s`) |"
        )
    lines.extend([
        f"| `upstream_zero_drift` (`E0084`–`E0087`) | **`{'PASS' if live['zero_upstream_drift'] else 'FAIL'}`** | Read-only live runs altered `0` upstream evidence bytes |",
        f"| `programme_pytest_suite` (`5` test modules) | **`{'PASS' if pyt['ok'] else 'FAIL'}`** | `{pyt['summary_line']}` (`{pyt['elapsed_s']:.2f} s`) |",
        f"| `report_structure_and_boundaries` | **`{'PASS' if rep['ok'] else 'FAIL'}`** | `{rep['headings_verified']}/{rep['headings_total']}` sections, `{rep['markers_verified']}/{rep['markers_total']}` markers |",
        f"| `shared_index_rollup` (`5` index files + `D91`) | **`{'PASS' if roll['ok'] else 'FAIL'}`** | `state.md`, `goals.md`, `backlog.md`, `research-ledger.md` (`H1`–`H4` intact), `evidence/README.md` |",
        f"| `verify_v1_release.py` | **`{'PASS' if v1['ok'] else 'FAIL'}`** | `{v1['status']}` (`20/20` locked inputs, Atlas `data:check`, Studio parity; `{v1['elapsed_s']:.2f} s`) |",
        "",
        "## 2. Cryptographically Verified Upstream Evidence Chain (`E0084`–`E0087`)",
        "",
        "| Goal | Handoff State | Evidence Artifact | SHA-256 (prefix) | Status |",
        "|---|---|---|---|---|",
    ])
    for gid in UPSTREAM_GOALS:
        ev = gh["upstream_evidence"][gid]
        st = gh["handoffs"][gid]["state"]
        lines.append(
            f"| `{gid}` | `{st}` | `{ev['path']}` | `{ev['sha256'][:16]}...` | `{ev['status']}` |"
        )
    lines.extend([
        "",
        "## 3. Reproduction",
        "",
        "```powershell",
        ".venv\\Scripts\\python.exe -B tools\\verify_research_programme.py",
        ".venv\\Scripts\\python.exe -B -m pytest -q -p no:cacheprovider test\\test_research_programme.py",
        ".venv\\Scripts\\python.exe -B tools\\verify_v1_release.py",
        ".venv\\Scripts\\python.exe -B tools\\programme_goals.py status",
        "```",
        "",
        "## Claim Boundary",
        "",
        "E0088 verifies complete reproducibility and cryptographic continuity of the `v0.2` Programmability Research Programme (`G7`–`G11`, `E0084`–`E0088`) on the unchanged frozen `v1.0.0` silicon candidate (`45c55f7`, `0x22`, `0` RTL edits). Fabricated 130 nm IHP silicon, flight qualification, radiation tolerance, live observatory/telescope timing accuracy, SAAO/CASPER collaborator interest or suitability, proposed post-submission `v2` (`0x23`) hardware deltas, and owner teach-back fluency (`G6`) remain explicitly **`NOT_EVALUATED`**.",
        "",
    ])
    return "\n".join(lines)


def verify_research_programme(
    root: Path = ROOT,
    *,
    run_live_checks: bool = True,
    run_pytest: bool = True,
    run_v1_release: bool = True,
    require_g11_done: bool = False,
    min_protected_paths: int = 51,
    write_evidence: bool = False,
    evidence_dir: Path | None = None,
    verbose: bool = False,
    canonical_git: bool = True,
) -> dict[str, Any]:
    """Run the full G11 programme verification pipeline and optionally emit E0088 artifacts."""
    errors: list[str] = []

    if write_evidence and not canonical_git:
        raise ValueError("Refusing --write-evidence without canonical Git HEAD verification.")
    if write_evidence and not (run_live_checks and run_pytest and run_v1_release):
        raise ValueError(
            "Refusing --write-evidence with skipped verification gates; all live, pytest, and v1 release checks must run."
        )

    reader = audit_reader(root, canonical_git)
    gh = _audit_graph(root, None, min_protected_paths, require_g11_done, reader)
    errors.extend(gh["errors"])
    if verbose:
        print(f"  [{'PASS' if gh['ok'] else 'FAIL'}] {'programme_graph_and_handoffs':32s} (protected={gh['protected_path_count']}, G7-G10 DONE={gh['all_upstream_done']})")

    rep = verify_report_structure(root / DEFAULT_REPORT_REL, root=root, read_bytes=reader)
    errors.extend(rep["errors"])
    if verbose:
        print(f"  [{'PASS' if rep['ok'] else 'FAIL'}] {'report_structure_and_boundaries':32s} ({rep['headings_verified']}/{rep['headings_total']} sections, {rep['markers_verified']}/{rep['markers_total']} markers)")

    roll = verify_shared_index_rollup(root, read_bytes=reader)
    errors.extend(roll["errors"])
    if verbose:
        print(f"  [{'PASS' if roll['ok'] else 'FAIL'}] {'shared_index_rollup':32s} ({len(roll['files_checked'])} files checked)")

    if run_live_checks:
        live = run_live_upstream_verifiers(root, upstream_evidence=gh.get("upstream_evidence"))
        errors.extend(live["errors"])
        if verbose:
            for st in live["steps"]:
                print(f"  [{'PASS' if st['ok'] else 'FAIL'}] {st['name']:32s} ({st['elapsed_s']:5.2f} s)")
            print(f"  [{'PASS' if live['zero_upstream_drift'] else 'FAIL'}] {'upstream_zero_drift':32s}")
    else:
        live = {"ok": True, "skipped": True, "steps": [], "zero_upstream_drift": True, "errors": []}

    if run_pytest:
        pyt = run_programme_pytest_suite(root)
        errors.extend(pyt["errors"])
        if verbose:
            print(f"  [{'PASS' if pyt['ok'] else 'FAIL'}] {'programme_pytest_suite':32s} ({pyt['elapsed_s']:5.2f} s) {pyt['summary_line']}")
    else:
        pyt = {"ok": True, "skipped": True, "files": list(PROGRAMME_PYTEST_FILES), "returncode": 0, "elapsed_s": 0.0, "summary_line": "SKIPPED", "errors": []}

    if run_v1_release:
        v1 = run_v1_release_check(root)
        errors.extend(v1["errors"])
        if verbose:
            print(f"  [{'PASS' if v1['ok'] else 'FAIL'}] {'verify_v1_release':32s} ({v1['elapsed_s']:5.2f} s) {v1['status']}")
    else:
        v1 = {"ok": True, "skipped": True, "status": "SKIPPED", "returncode": 0, "elapsed_s": 0.0, "errors": []}

    all_ok = len(errors) == 0 and gh["ok"] and rep["ok"] and roll["ok"] and live["ok"] and pyt["ok"] and v1["ok"]
    status = PASS_STATUS if all_ok else FAIL_STATUS

    result: dict[str, Any] = {
        "schema": EVIDENCE_SCHEMA,
        "goal_id": "G11",
        "status": status,
        "baseline_release": {
            "tag": "v1.0.0",
            "silicon_commit": "45c55f7cd95db2a883b0ffb5e864decd62d53601",
            "runtime_interface_id": "0x22",
            "rtl_delta_lines": 0,
        },
        "provenance_boundaries": {
            "programme_verification_and_offline_verifiers": "OFFLINE_SYNTHETIC_FIXTURE",
            "on_chip_firmware_and_isa_conformance": "MODEL_SIMULATION",
            "routed_130nm_cmos5l_signoff": "POST_ROUTE_SIGNOFF",
            "external_pio_flexio_sail_shoc_sexta_casper": "UPSTREAM_OTHER_TECH",
            "fabricated_silicon": "NOT_EVALUATED",
            "flight_and_radiation_qualification": "NOT_EVALUATED",
            "live_observatory_or_saao_casper_collaboration": "NOT_EVALUATED",
            "proposed_post_submission_v2_hardware": "NOT_EVALUATED",
            "owner_teachback_g6": "NOT_EVALUATED",
        },
        "graph_and_handoffs": gh,
        "report_audit": rep,
        "rollup_audit": roll,
        "live_upstream_checks": live,
        "programme_pytest": pyt,
        "v1_release_check": v1,
        "errors": errors,
    }

    if write_evidence:
        if not all_ok:
            raise RuntimeError(f"Refusing to write E0088 evidence because verification failed: {errors}")
        out_dir = evidence_dir if evidence_dir is not None else (root / "evidence/E0088-programmability-research-report")
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "result.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        (out_dir / "README.md").write_text(
            render_e0088_readme(result), encoding="utf-8", newline="\n"
        )

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-evidence",
        action="store_true",
        help="Write evidence/E0088-programmability-research-report/{result.json,README.md} (fails closed if any gate fails or --skip-v1-release is set)",
    )
    parser.add_argument(
        "--skip-v1-release",
        action="store_true",
        help="Skip tools/verify_v1_release.py (for fast local iteration; cannot be combined with --write-evidence)",
    )
    parser.add_argument(
        "--require-g11-done",
        action="store_true",
        help="Require docs/programme/handoffs/G11-status.json to already be DONE",
    )
    parser.add_argument("--json", action="store_true", help="Emit full JSON summary to stdout")
    parser.add_argument("--output", type=Path, help="Write JSON verification report to this path")
    parser.add_argument("--working-tree", action="store_true",
                        help="Audit local draft bytes instead of Git HEAD. Cannot write evidence.")
    args = parser.parse_args(argv)

    if args.write_evidence and args.skip_v1_release:
        print(
            "FAIL: --write-evidence cannot be combined with --skip-v1-release (full v1.0.0 audit is mandatory).",
            file=sys.stderr,
        )
        return 2

    if not args.json:
        print("Protocol Emulator ASIC — Programmability Research Programme v0.2 One-Command Verifier")

    try:
        result = verify_research_programme(
            ROOT,
            run_live_checks=True,
            run_pytest=True,
            run_v1_release=not args.skip_v1_release,
            require_g11_done=args.require_g11_done,
            write_evidence=args.write_evidence,
            verbose=not args.json,
            canonical_git=not args.working_tree,
        )
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"  Audit hash source: {result['graph_and_handoffs']['hash_source']}")
        for err in result["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)
        print(result["status"])

    return 0 if result["status"] == PASS_STATUS else 1


if __name__ == "__main__":
    raise SystemExit(main())
