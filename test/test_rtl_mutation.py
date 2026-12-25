# SPDX-License-Identifier: Apache-2.0
"""Host-Python audit, schema, determinism, and negative-control tests for G12 / E0089.

Runs entirely without Docker so CI/TeamCity and local host verification can
audit the 30-mutant catalog and retained E0089 kill matrix in < 2 seconds.
"""
from __future__ import annotations

from collections import Counter
import copy
import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.rtl_mutation import run_mutation_audit
from experiments.rtl_mutation.mutants import (
    MUTANTS,
    PRODUCTION_MODULES,
    apply_mutant,
    sha256_file,
    validate_catalog,
)
from experiments.rtl_mutation.run_mutation_audit import (
    DEFAULT_EVIDENCE_DIR,
    EXPECTED_STATUS,
    SCHEMA_VERSION,
    compute_rollups,
    verify_retained,
)


def _write_tampered_evidence(tmp_path: Path, mutate_fn) -> Path:
    src_json = DEFAULT_EVIDENCE_DIR / "result.json"
    data = json.loads(src_json.read_text(encoding="utf-8"))
    tampered = copy.deepcopy(data)
    mutate_fn(tampered)
    ev_dir = tmp_path / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    (ev_dir / "result.json").write_text(
        json.dumps(tampered, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return ev_dir


def test_catalog_uniquely_matches_frozen_src(tmp_path: Path) -> None:
    """Every curated mutant hook matches frozen src/*.v uniquely (count == 1)."""
    source_hashes = validate_catalog(ROOT)
    assert set(source_hashes.keys()) == set(PRODUCTION_MODULES)
    assert len(MUTANTS) == 30

    per_module = Counter(m.module for m in MUTANTS)
    assert per_module == {
        "src/m1_engine.v": 16,
        "src/m1_program_store.v": 6,
        "src/m1_data_store.v": 3,
        "src/m1_input_sync.v": 2,
        "src/project.v": 3,
    }

    # Spot-check materialization on one mutant per module into isolated tmp_path
    seen_mods: set[str] = set()
    for m in MUTANTS:
        if m.module in seen_mods:
            continue
        seen_mods.add(m.module)
        dst = tmp_path / m.mutant_id
        mutated_path = apply_mutant(ROOT, m, dst)
        assert mutated_path.is_file()
        assert sha256_file(mutated_path) != source_hashes[m.module]
    assert seen_mods == set(PRODUCTION_MODULES)


def test_retained_e0089_evidence_passes_full_audit() -> None:
    """Retained E0089 manifest passes schema, baseline, hash, vector, and rollup checks."""
    summary = verify_retained(DEFAULT_EVIDENCE_DIR, ROOT)
    assert summary["status"] == "PASS_RETAINED_E0089_VERIFICATION"
    assert summary["total_mutants"] == 30
    assert summary["killed_by_any"] >= 28

    raw = json.loads((DEFAULT_EVIDENCE_DIR / "result.json").read_text(encoding="utf-8"))
    assert raw["schema"] == SCHEMA_VERSION
    assert raw["status"] == EXPECTED_STATUS
    assert raw["baseline"]["status"] == "PASS"
    assert raw["baseline"]["layer1_mismatches"] == 0
    assert raw["baseline"]["layer2_mismatches"] == 0
    assert raw["baseline"]["layer3_formal_passed_tasks"] == 7
    assert raw["workloads"]["layer2"]["num_programs"] == 40
    assert (DEFAULT_EVIDENCE_DIR / "README.md").is_file()


def test_negative_control_rejects_tampered_baseline_mismatch(tmp_path: Path) -> None:
    """Tampering baseline simulation mismatch count must fail audit."""
    ev_dir = _write_tampered_evidence(
        tmp_path,
        lambda d: d["baseline"].__setitem__("layer1_mismatches", 1),
    )
    with pytest.raises(ValueError, match="nonzero simulation mismatches"):
        verify_retained(ev_dir, ROOT)


def test_negative_control_rejects_tampered_baseline_formal_fail(tmp_path: Path) -> None:
    """Tampering a baseline formal proof task to FAIL must fail audit."""
    ev_dir = _write_tampered_evidence(
        tmp_path,
        lambda d: d["baseline"]["layer3_tasks"]["m1_input_sync"].__setitem__("status", "FAIL"),
    )
    with pytest.raises(ValueError, match="missing PASS/induction"):
        verify_retained(ev_dir, ROOT)


def test_negative_control_rejects_mismatched_src_hash(tmp_path: Path) -> None:
    """Tampering a recorded frozen src/*.v SHA-256 must fail audit."""
    def flip_hash(d: dict) -> None:
        old = d["source_sha256"]["src/m1_engine.v"]
        flipped = ("0" if old[0] != "0" else "1") + old[1:]
        d["source_sha256"]["src/m1_engine.v"] = flipped

    ev_dir = _write_tampered_evidence(tmp_path, flip_hash)
    with pytest.raises(ValueError, match="source_sha256 differs"):
        verify_retained(ev_dir, ROOT)


def test_negative_control_rejects_tampered_kill_rate_arithmetic(tmp_path: Path) -> None:
    """Tampering summary kill-rate arithmetic or mutant flags must fail audit."""
    ev_dir = _write_tampered_evidence(
        tmp_path,
        lambda d: d["summary"].__setitem__("overall_kill_rate_pct", 99.99),
    )
    with pytest.raises(ValueError, match="Summary kill-rate arithmetic"):
        verify_retained(ev_dir, ROOT)


def test_negative_control_rejects_duplicate_mutant_rows(tmp_path: Path) -> None:
    """Duplicating a valid row with recomputed rollups must fail the completeness audit."""
    def duplicate_first_row(d: dict) -> None:
        d["mutants"] = [copy.deepcopy(d["mutants"][0]) for _ in MUTANTS]
        d["summary"], d["by_module"], d["by_category"] = compute_rollups(d["mutants"])

    ev_dir = _write_tampered_evidence(tmp_path, duplicate_first_row)
    with pytest.raises(ValueError, match="Duplicate mutant_id in evidence: M01"):
        verify_retained(ev_dir, ROOT)


def test_negative_control_rejects_tampered_mutant_killed_by_any(tmp_path: Path) -> None:
    """Marking a mutant killed_by_any inconsistently with its 3 layers must fail audit."""
    def invert_any(d: dict) -> None:
        d["mutants"][0]["killed_by_any"] = not d["mutants"][0]["killed_by_any"]

    ev_dir = _write_tampered_evidence(tmp_path, invert_any)
    with pytest.raises(ValueError, match="killed_by_any boolean inconsistent"):
        verify_retained(ev_dir, ROOT)


def test_negative_control_rejects_tampered_vector_digest(tmp_path: Path) -> None:
    """Tampering Layer 1 golden vector SHA-256 must fail determinism check."""
    ev_dir = _write_tampered_evidence(
        tmp_path,
        lambda d: d["workloads"]["layer1"].__setitem__("sha256", "0" * 64),
    )
    with pytest.raises(ValueError, match="Layer 1 golden vector SHA-256 drifted"):
        verify_retained(ev_dir, ROOT)


def test_negative_control_rejects_broken_mutant_hook_in_synthetic_src(tmp_path: Path) -> None:
    """validate_catalog must reject a source tree where a mutant hook no longer matches once."""
    fake_src = tmp_path / "src"
    fake_src.mkdir()
    for rel in PRODUCTION_MODULES:
        shutil.copyfile(ROOT / rel, tmp_path / rel)

    # Corrupt src/project.v interface ID so M28 hook count becomes 0
    proj = tmp_path / "src/project.v"
    proj.write_text(proj.read_text(encoding="utf-8").replace("8'h22", "8'h99"), encoding="utf-8", newline="\n")

    with pytest.raises(ValueError, match="target count=0"):
        validate_catalog(tmp_path)


@pytest.mark.parametrize("work_dir", ["build", "build/../build", ".", "src", "build/../src"])
def test_full_audit_refuses_a_work_dir_it_would_wrongly_delete(work_dir: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*_args, **_kwargs):
        raise AssertionError("deleted a folder outside build/<work-dir>")

    monkeypatch.setattr(run_mutation_audit.shutil, "rmtree", forbidden)
    with pytest.raises(ValueError, match="inside build/"):
        run_mutation_audit.run_full_audit(work_dir=run_mutation_audit.ROOT / work_dir, evidence_dir=Path("unused"), workers=1)
