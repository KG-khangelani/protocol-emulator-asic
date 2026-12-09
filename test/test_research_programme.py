# SPDX-License-Identifier: Apache-2.0
"""Positive verification and fail-closed tamper negative controls for Wave 3 (G11 / E0088)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import programme_goals as pg  # noqa: E402
from tools import verify_research_programme as vrp  # noqa: E402


def _copy_rel(src_root: Path, dst_root: Path, rel: str) -> Path:
    src = src_root / rel
    dst = dst_root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def _build_isolated_programme_mirror(tmp_path: Path) -> Path:
    """Create a complete isolated copy of the programme graph, G7-G10 handoffs/artifacts, report, and rollup."""
    graph = pg.load_graph(ROOT / "docs/programme/goal-graph.json")
    _copy_rel(ROOT, tmp_path, "tools/production-profile.json")
    _copy_rel(ROOT, tmp_path, "docs/programme/goal-graph.json")
    _copy_rel(ROOT, tmp_path, vrp.DEFAULT_REPORT_REL)
    _copy_rel(ROOT, tmp_path, vrp.DEFAULT_DECISION_REL)
    for shared_rel in vrp.SHARED_INDEX_REQUIREMENTS:
        _copy_rel(ROOT, tmp_path, shared_rel)

    for goal in graph["goals"]:
        _copy_rel(ROOT, tmp_path, goal["spec_path"])
        if goal["id"] in vrp.UPSTREAM_GOALS:
            hpath_rel = goal["handoff_path"]
            _copy_rel(ROOT, tmp_path, hpath_rel)
            hdata = json.loads((ROOT / hpath_rel).read_text(encoding="utf-8"))
            _copy_rel(ROOT, tmp_path, hdata["decision_path"])
            _copy_rel(ROOT, tmp_path, hdata["evidence_result_path"])
            for item in hdata.get("owned_artifacts", []):
                _copy_rel(ROOT, tmp_path, item["path"])

    return tmp_path


def test_report_structure_and_honest_boundaries() -> None:
    report_path = ROOT / vrp.DEFAULT_REPORT_REL
    audit = vrp.verify_report_structure(report_path)
    assert audit["ok"] is True, f"Report structure failed: {audit['errors']}"
    assert audit["headings_verified"] == audit["headings_total"]
    assert audit["markers_verified"] == audit["markers_total"]

    text = report_path.read_text(encoding="utf-8")
    for eid in ("E0084", "E0085", "E0086", "E0087", "E0088"):
        assert eid in text
    for did in ("D86", "D87", "D88", "D89", "D90", "D91"):
        assert did in text
    assert "FABRICATED_SILICON" in text
    assert "NOT_EVALUATED" in text
    assert "PROPOSE_BOUNDED_V2_BRANCH" in text


def test_shared_index_rollup_integrity_and_atlas_h_rows_preserved() -> None:
    rollup = vrp.verify_shared_index_rollup(ROOT)
    assert rollup["ok"] is True, f"Shared-index rollup check failed: {rollup['errors']}"
    assert len(rollup["files_checked"]) == 6


def test_real_programme_graph_and_upstream_handoffs_pass() -> None:
    gh = vrp.verify_programme_graph_and_handoffs(ROOT)
    assert gh["ok"] is True, f"Graph/handoff audit failed: {gh['errors']}"
    assert gh["protected_path_count"] >= 51
    assert gh["all_upstream_done"] is True
    assert gh["g11_state"] in ("READY", "DONE")
    assert gh["hash_source"] == "git:HEAD"
    for gid in ("G7", "G8", "G9", "G10"):
        assert gh["handoffs"][gid]["state"] == "DONE"
        assert gh["upstream_evidence"][gid]["ok"] is True


def test_programme_audit_live_read_only_on_real_root() -> None:
    res = vrp.verify_research_programme(
        ROOT,
        run_live_checks=True,
        run_pytest=False,
        run_v1_release=False,
        write_evidence=False,
    )
    assert res["status"] == vrp.PASS_STATUS, f"Live audit failed: {res['errors']}"
    assert res["live_upstream_checks"]["ok"] is True
    assert res["live_upstream_checks"]["zero_upstream_drift"] is True
    assert len(res["live_upstream_checks"]["steps"]) == 4


def test_e0088_evidence_matches_pass_contract_when_present() -> None:
    e0088_json = ROOT / "evidence/E0088-programmability-research-report/result.json"
    e0088_md = ROOT / "evidence/E0088-programmability-research-report/README.md"
    assert e0088_json.is_file(), "Expected E0088/result.json to be generated before pytest gate"
    assert e0088_md.is_file(), "Expected E0088/README.md to be generated before pytest gate"
    data = json.loads(e0088_json.read_text(encoding="utf-8"))
    assert data["status"] == vrp.PASS_STATUS
    assert data["v1_release_check"]["status"] == "PASS_V1_RELEASE_READINESS_AUDIT"
    assert data["live_upstream_checks"]["zero_upstream_drift"] is True
    assert data["provenance_boundaries"]["fabricated_silicon"] == "NOT_EVALUATED"
    assert data["provenance_boundaries"]["live_observatory_or_saao_casper_collaboration"] == "NOT_EVALUATED"


def test_negative_control_tampered_upstream_handoff_fails_closed(tmp_path: Path) -> None:
    mirror = _build_isolated_programme_mirror(tmp_path)

    # Untampered mirror must pass first (positive baseline for the control)
    clean = vrp.verify_research_programme(
        mirror,
        run_live_checks=False,
        run_pytest=False,
        run_v1_release=False,
        canonical_git=False,
    )
    assert clean["status"] == vrp.PASS_STATUS, f"Clean mirror unexpectedly failed: {clean['errors']}"

    # Tamper 1: alter v1_regression_check in G8-status.json
    g8_handoff = mirror / "docs/programme/handoffs/G8-status.json"
    hdata = json.loads(g8_handoff.read_text(encoding="utf-8"))
    hdata["v1_regression_check"] = "SKIPPED_BY_TAMPER"
    g8_handoff.write_text(json.dumps(hdata, indent=2) + "\n", encoding="utf-8", newline="\n")

    tampered = vrp.verify_research_programme(
        mirror,
        run_live_checks=False,
        run_pytest=False,
        run_v1_release=False,
        canonical_git=False,
    )
    assert tampered["status"] == vrp.FAIL_STATUS
    assert tampered["graph_and_handoffs"]["ok"] is False
    assert tampered["graph_and_handoffs"]["handoffs"]["G8"]["state"] == "INVALID_HANDOFF"

    # Tamper 2: corrupt JSON syntax in G9-status.json
    g9_handoff = mirror / "docs/programme/handoffs/G9-status.json"
    g9_handoff.write_text("{not valid json", encoding="utf-8", newline="\n")
    tampered_json = vrp.verify_programme_graph_and_handoffs(mirror, canonical_git=False)
    assert tampered_json["ok"] is False
    assert tampered_json["handoffs"]["G9"]["state"] == "INVALID_HANDOFF"


def test_negative_control_tampered_upstream_evidence_bytes_and_status_fail_closed(tmp_path: Path) -> None:
    mirror = _build_isolated_programme_mirror(tmp_path)
    assert vrp.verify_programme_graph_and_handoffs(mirror, canonical_git=False)["ok"] is True

    # Case A: mutate byte content of E0084/result.json while keeping PASS status string intact
    e84 = mirror / "evidence/E0084-v1-capability-inventory/result.json"
    e84_data = json.loads(e84.read_text(encoding="utf-8"))
    e84_data["tampered_note"] = "unauthorized edit"
    e84.write_text(json.dumps(e84_data, indent=2) + "\n", encoding="utf-8", newline="\n")

    res_bytes = vrp.verify_research_programme(
        mirror,
        run_live_checks=False,
        run_pytest=False,
        run_v1_release=False,
        canonical_git=False,
    )
    assert res_bytes["status"] == vrp.FAIL_STATUS
    assert res_bytes["graph_and_handoffs"]["ok"] is False
    assert res_bytes["graph_and_handoffs"]["handoffs"]["G7"]["state"] == "INVALID_HANDOFF"

    # Case B: mutate E0087/result.json status to FAIL AND re-sign its SHA-256 in G10-status.json
    # Verifier must still fail closed on expected_status mismatch against goal-graph.json!
    e87 = mirror / "evidence/E0087-scientific-workloads-and-v2-rfc/result.json"
    e87_data = json.loads(e87.read_text(encoding="utf-8"))
    e87_data["status"] = "FAIL_G10_WORKLOADS_AND_V2_RFC"
    e87.write_text(json.dumps(e87_data, indent=2) + "\n", encoding="utf-8", newline="\n")
    new_sha = vrp.sha256_file(e87)

    g10_h = mirror / "docs/programme/handoffs/G10-status.json"
    g10_data = json.loads(g10_h.read_text(encoding="utf-8"))
    g10_data["evidence_result_sha256"] = new_sha
    for item in g10_data["owned_artifacts"]:
        if item["path"] == "evidence/E0087-scientific-workloads-and-v2-rfc/result.json":
            item["sha256"] = new_sha
    g10_h.write_text(json.dumps(g10_data, indent=2) + "\n", encoding="utf-8", newline="\n")

    res_status = vrp.verify_programme_graph_and_handoffs(mirror, canonical_git=False)
    assert res_status["ok"] is False
    assert res_status["handoffs"]["G10"]["state"] == "INVALID_HANDOFF"
    assert any("FAIL_G10_WORKLOADS_AND_V2_RFC" in err for err in res_status["errors"])


def test_negative_control_report_missing_negative_results_or_collab_gate_fails_closed(tmp_path: Path) -> None:
    real_text = (ROOT / vrp.DEFAULT_REPORT_REL).read_text(encoding="utf-8")

    # Strip Negative Results & Falsified Assumptions section
    no_neg_text = re.sub(
        r"(?is)^##\s+4\.\s+Negative Results\s*&\s*Falsified Assumptions.*?(?=^##\s+5\.)",
        "",
        real_text,
        flags=re.MULTILINE,
    )
    assert no_neg_text != real_text
    no_neg_path = tmp_path / "report_no_neg.md"
    no_neg_path.write_text(no_neg_text, encoding="utf-8", newline="\n")
    res_no_neg = vrp.verify_report_structure(no_neg_path)
    assert res_no_neg["ok"] is False
    assert "negative_results_falsified_assumptions" in res_no_neg["missing_headings"]

    # Strip Peer Critique & External Collaboration Readiness Gate section
    no_collab_text = re.sub(
        r"(?is)^##\s+6\.\s+Peer Critique\s*&\s*External Collaboration Readiness Gate.*?(?=^##\s+7\.)",
        "",
        real_text,
        flags=re.MULTILINE,
    )
    assert no_collab_text != real_text
    no_collab_path = tmp_path / "report_no_collab.md"
    no_collab_path.write_text(no_collab_text, encoding="utf-8", newline="\n")
    res_no_collab = vrp.verify_report_structure(no_collab_path)
    assert res_no_collab["ok"] is False
    assert "peer_critique_collaboration_gate" in res_no_collab["missing_headings"]


def test_negative_control_refuses_write_evidence_when_v1_release_skipped(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Refusing --write-evidence"):
        vrp.verify_research_programme(
            ROOT,
            run_live_checks=True,
            run_pytest=True,
            run_v1_release=False,
            write_evidence=True,
            evidence_dir=tmp_path / "E0088-should-not-exist",
        )
    assert not (tmp_path / "E0088-should-not-exist").exists()
    assert vrp.main(["--write-evidence", "--skip-v1-release"]) == 2


def test_negative_control_refuses_noncanonical_evidence_write(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="canonical Git HEAD"):
        vrp.verify_research_programme(
            tmp_path,
            write_evidence=True,
            evidence_dir=tmp_path / "E0088-should-not-exist",
            canonical_git=False,
        )
    assert not (tmp_path / "E0088-should-not-exist").exists()


def test_negative_control_duplicate_h_row_in_ledger_rejected(tmp_path: Path) -> None:
    mirror = _build_isolated_programme_mirror(tmp_path)
    assert vrp.verify_shared_index_rollup(mirror)["ok"] is True

    ledger = mirror / "docs/research-ledger.md"
    ledger.write_text(
        "| H1 | rogue row | x | y |\n" + ledger.read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )
    bad = vrp.verify_shared_index_rollup(mirror)
    assert bad["ok"] is False
    assert any("expected exactly 1 row starting with '| H1 |'" in err for err in bad["errors"])


def test_git_head_reader_uses_committed_lf_bytes(tmp_path: Path) -> None:
    artifact = tmp_path / "result.json"
    committed = b'{\n  "status": "PASS"\n}\n'
    artifact.write_bytes(committed)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "result.json"], check=True)
    subprocess.run(
        [
            "git", "-C", str(tmp_path), "-c", "user.name=Verifier Test",
            "-c", "user.email=verifier@example.invalid", "commit", "-qm", "fixture",
        ],
        check=True,
    )

    artifact.write_bytes(committed.replace(b"\n", b"\r\n"))
    read_committed = vrp.git_head_file_reader(tmp_path)
    assert read_committed(artifact) == committed
    assert read_committed(artifact) != artifact.read_bytes()


def test_canonical_verification_requires_git_repository(tmp_path: Path) -> None:
    graph_path = tmp_path / "goal-graph.json"
    graph_path.write_text("{}\n", encoding="utf-8", newline="\n")
    result = vrp.verify_programme_graph_and_handoffs(tmp_path, graph_path=graph_path)
    assert result["ok"] is False
    assert any("CANONICAL_GIT" in error for error in result["errors"])


def test_programme_audits_use_one_committed_source(tmp_path: Path) -> None:
    root = _build_isolated_programme_mirror(tmp_path)
    report = root / vrp.DEFAULT_REPORT_REL
    decision = root / vrp.DEFAULT_DECISION_REL
    backlog = root / "docs/backlog.md"
    backlog.write_bytes(backlog.read_bytes().replace(b"\r\n", b"\n"))
    git = ["git", "-C", str(root), "-c", "core.autocrlf=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-f", "."], check=True)
    subprocess.run([*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    "commit", "-qm", "fixture"], check=True)

    expected = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (report, decision, backlog)}
    report.write_bytes(b"unfinished draft")
    decision.write_bytes(b"unfinished draft")
    backlog.write_bytes(backlog.read_bytes().replace(b"\n", b"\r\n"))

    options = dict(run_live_checks=False, run_pytest=False, run_v1_release=False)
    result = vrp.verify_research_programme(root, **options)
    assert result["status"] == vrp.PASS_STATUS, result["errors"]
    assert result["report_audit"]["sha256"] == expected[report]
    files = result["rollup_audit"]["files_checked"]
    assert files[vrp.DEFAULT_DECISION_REL]["sha256"] == expected[decision]
    assert files["docs/backlog.md"]["sha256"] == expected[backlog]

    draft = vrp.verify_research_programme(root, canonical_git=False, **options)
    assert draft["graph_and_handoffs"]["hash_source"] == "working-tree"
    assert not draft["report_audit"]["ok"]
    assert not draft["rollup_audit"]["ok"]
    assert draft["rollup_audit"]["files_checked"]["docs/backlog.md"]["sha256"] != expected[backlog]


def test_verbose_cli_writes_failure_report_without_git(tmp_path: Path) -> None:
    script = _copy_rel(ROOT, tmp_path, "tools/verify_research_programme.py")
    _copy_rel(ROOT, tmp_path, "tools/programme_goals.py")
    _copy_rel(ROOT, tmp_path, "docs/programme/goal-graph.json")
    output = tmp_path / "audit.json"
    run = subprocess.run(
        [sys.executable, str(script), "--output", str(output)],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert run.returncode == 1
    assert "CANONICAL_GIT" in run.stderr
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["status"] == vrp.FAIL_STATUS
    assert result["graph_and_handoffs"]["all_upstream_done"] is False
    assert any("CANONICAL_GIT" in error for error in result["errors"])
