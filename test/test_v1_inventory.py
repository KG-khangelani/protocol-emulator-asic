# SPDX-License-Identifier: Apache-2.0
"""Positive and mandatory negative control tests for the G7 v1.0.0 capability inventory audit."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import audit_v1_inventory as audit  # noqa: E402


@pytest.fixture()
def baseline_inventory() -> dict:
    return audit.load_inventory(audit.DEFAULT_INVENTORY_PATH)


def test_positive_v1_capability_inventory_passes(baseline_inventory: dict) -> None:
    report = audit.audit_inventory(baseline_inventory, ROOT)
    assert report["status"] == audit.PASS_STATUS, report["errors"]
    assert report["errors"] == []

    ws = report["workload_summary"]
    assert ws["qualified_v1_families"] == 12
    assert ws["event_profiles_verified"] == ["detector", "feed_fixture"]
    assert ws["assembled_programs_verified"] == 27
    assert ws["max_program_words_used"] <= 128
    # All four disjoint R1 labels are genuinely exercised
    for label in audit.R1_LABELS:
        assert ws["r1_counts"][label] >= 1

    prod = report["production_lock"]
    assert prod["status"] == "PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM"
    assert prod["locked_physical_input_count"] == 20

    imm = report["immutability_audit"]
    assert imm["evidence_manifests_verified"] >= 40
    assert imm["e0083_headline_parity_count"] == 16

    cs = report["claims_summary"]
    assert cs["g6_m0_fluency_gate_status"] == "PENDING"
    for boundary in audit.MANDATORY_UNVERIFIED_BOUNDARIES:
        assert cs["mandatory_unverified_boundaries"][boundary] == "NOT_EVALUATED"


def test_cli_write_evidence_to_temp_dir(tmp_path: Path) -> None:
    out_dir = tmp_path / "E0084-check"
    rc = audit.main(["--write-evidence", "--evidence-dir", str(out_dir)])
    assert rc == 0
    result_path = out_dir / "result.json"
    readme_path = out_dir / "README.md"
    assert result_path.is_file()
    assert readme_path.is_file()
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    assert payload["status"] == audit.PASS_STATUS
    assert payload["errors"] == []
    assert "PASS_G7_V1_CAPABILITY_INVENTORY" in readme_path.read_text(encoding="utf-8")


def test_negative_rejects_representable_over_128_words(baseline_inventory: dict) -> None:
    tampered = copy.deepcopy(baseline_inventory)
    target = next(w for w in tampered["workloads"] if w["r1_label"] == "REPRESENTABLE_ON_V1")
    target["max_word_count"] = 129
    target["programs"][0]["word_count"] = 129

    report = audit.audit_inventory(tampered, ROOT, check_git=False, check_production=False, reassemble_programs=False)
    assert report["status"] == audit.FAIL_STATUS
    assert any("128" in err for err in report["errors"])


def test_negative_rejects_representable_missing_evidence_file(baseline_inventory: dict) -> None:
    # Case A: references a manifest pointing to a nonexistent file on disk
    tampered = copy.deepcopy(baseline_inventory)
    tampered["evidence_manifests"]["E9999_MISSING"] = {
        "path": "evidence/E9999-does-not-exist/result.json",
        "sha256": "0" * 64,
        "expected_status": "PASS",
        "provenance_tier": "MODEL_SIMULATION",
    }
    target = next(w for w in tampered["workloads"] if w["r1_label"] == "REPRESENTABLE_ON_V1")
    target["evidence_ids"] = ["E9999_MISSING"]

    report = audit.audit_inventory(tampered, ROOT, check_git=False, check_production=False, reassemble_programs=False)
    assert report["status"] == audit.FAIL_STATUS
    assert any("missing" in err.lower() for err in report["errors"])

    # Case B: empty evidence_ids on REPRESENTABLE_ON_V1
    tampered_empty = copy.deepcopy(baseline_inventory)
    target_empty = next(w for w in tampered_empty["workloads"] if w["r1_label"] == "REPRESENTABLE_ON_V1")
    target_empty["evidence_ids"] = []
    report_empty = audit.audit_inventory(
        tampered_empty, ROOT, check_git=False, check_production=False, reassemble_programs=False
    )
    assert report_empty["status"] == audit.FAIL_STATUS
    assert any("evidence_ids" in err for err in report_empty["errors"])


def test_negative_rejects_double_counting_and_nonzero_rtl_delta(baseline_inventory: dict) -> None:
    # Duplicate source_path across two REPRESENTABLE_ON_V1 entries
    dup = copy.deepcopy(baseline_inventory)
    clone = copy.deepcopy(next(w for w in dup["workloads"] if w["workload_id"] == "W07_WS2812B_NZR_TX"))
    clone["workload_id"] = "W99_RENAMED_WS2812B_DUPLICATE"
    clone["qualified_v1_family"] = False
    clone["family_index"] = None
    dup["workloads"].append(clone)

    report_dup = audit.audit_inventory(dup, ROOT, check_git=False, check_production=False, reassemble_programs=False)
    assert report_dup["status"] == audit.FAIL_STATUS
    assert any("double-counting" in err for err in report_dup["errors"])

    # Non-zero RTL delta on REPRESENTABLE_ON_V1
    delta = copy.deepcopy(baseline_inventory)
    next(w for w in delta["workloads"] if w["r1_label"] == "REPRESENTABLE_ON_V1")["rtl_delta_lines"] = 12
    report_delta = audit.audit_inventory(delta, ROOT, check_git=False, check_production=False, reassemble_programs=False)
    assert report_delta["status"] == audit.FAIL_STATUS
    assert any("rtl_delta_lines" in err for err in report_delta["errors"])


def test_negative_rejects_promoting_fabricated_silicon_to_pass(baseline_inventory: dict) -> None:
    # Promote mandatory C10_FABRICATED_SILICON claim to PASS
    tampered = copy.deepcopy(baseline_inventory)
    fab = next(c for c in tampered["verification_and_signoff_claims"] if c["claim_id"] == "C10_FABRICATED_SILICON")
    fab["execution_status"] = "PASS"

    report = audit.audit_inventory(tampered, ROOT, check_git=False, check_production=False, reassemble_programs=False)
    assert report["status"] == audit.FAIL_STATUS
    assert any("FABRICATED_SILICON" in err for err in report["errors"])

    # Also reject promoting FABRICATED_SILICON inside a workload's additional_provenance
    tampered_w = copy.deepcopy(baseline_inventory)
    tampered_w["workloads"][0]["additional_provenance"].append(
        {
            "provenance_tier": "FABRICATED_SILICON",
            "execution_status": "PASS",
            "evidence_ids": ["E0045"],
            "note": "Illegitimate fabricated silicon promotion",
        }
    )
    report_w = audit.audit_inventory(tampered_w, ROOT, check_git=False, check_production=False, reassemble_programs=False)
    assert report_w["status"] == audit.FAIL_STATUS
    assert any("FABRICATED_SILICON" in err for err in report_w["errors"])

    # Also reject promoting G6 owner teach-back to PASS
    tampered_g6 = copy.deepcopy(baseline_inventory)
    g6 = next(c for c in tampered_g6["verification_and_signoff_claims"] if c["claim_id"] == "C14_OWNER_TEACHBACK_G6")
    g6["execution_status"] = "PASS"
    report_g6 = audit.audit_inventory(
        tampered_g6, ROOT, check_git=False, check_production=False, reassemble_programs=False
    )
    assert report_g6["status"] == audit.FAIL_STATUS
    assert any("owner_teachback_g6" in err for err in report_g6["errors"])


def test_negative_rejects_tampered_manifest_sha256(baseline_inventory: dict, tmp_path: Path) -> None:
    # Flip a single hex character in E0082 manifest digest
    tampered = copy.deepcopy(baseline_inventory)
    orig = tampered["evidence_manifests"]["E0082"]["sha256"]
    tampered["evidence_manifests"]["E0082"]["sha256"] = ("0" if orig[0] != "0" else "1") + orig[1:]

    report = audit.audit_inventory(tampered, ROOT, check_git=False, check_production=False, reassemble_programs=False)
    assert report["status"] == audit.FAIL_STATUS
    assert any("SHA-256 mismatch for E0082" in err for err in report["errors"])

    # Verify CLI exits non-zero on the tampered inventory file
    bad_file = tmp_path / "tampered-inventory.json"
    bad_file.write_text(json.dumps(tampered, indent=2) + "\n", encoding="utf-8")
    assert audit.main(["--inventory", str(bad_file)]) == 1


def test_negative_rejects_tampered_locked_input_and_git_tag(baseline_inventory: dict) -> None:
    # Tamper locked physical input hash for src/m1_engine.v
    tampered_prod = copy.deepcopy(baseline_inventory)
    orig = tampered_prod["baseline_release"]["locked_physical_inputs"]["src/m1_engine.v"]
    tampered_prod["baseline_release"]["locked_physical_inputs"]["src/m1_engine.v"] = (
        ("a" if orig[0] != "a" else "b") + orig[1:]
    )
    report_prod = audit.audit_inventory(
        tampered_prod, ROOT, check_git=False, check_production=True, reassemble_programs=False
    )
    assert report_prod["status"] == audit.FAIL_STATUS
    assert any("locked_physical_inputs" in err for err in report_prod["errors"])

    # Tamper v1.0.0 git tag object hash
    tampered_tag = copy.deepcopy(baseline_inventory)
    tampered_tag["baseline_release"]["tag_object_sha"] = "f" * 40
    report_tag = audit.audit_inventory(
        tampered_tag, ROOT, check_git=True, check_production=False, reassemble_programs=False
    )
    assert report_tag["status"] == audit.FAIL_STATUS
    assert any("tag_object_sha" in err for err in report_tag["errors"])
