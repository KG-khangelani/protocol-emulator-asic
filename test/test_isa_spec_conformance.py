# SPDX-License-Identifier: Apache-2.0
"""Unit and mandatory negative-control tests for G9 Sail-style ISA conformance."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.check_isa_spec_conformance import (
    DEFAULT_EVIDENCE_DIR,
    DEFAULT_SPEC_PATH,
    check_conformance,
    load_isa_spec,
    run_node_batch,
    run_vector_python,
    validate_bitfield_partition,
    validate_comparative_artifacts,
)


def test_isa_spec_bitfield_partition_and_full_conformance() -> None:
    spec = load_isa_spec(DEFAULT_SPEC_PATH)
    assert validate_bitfield_partition(spec) == []

    report = check_conformance(spec, root=ROOT)
    assert report["status"] == "PASS_G9_COMPARATIVE_AND_ISA_SPEC", report["errors"]
    assert report["errors"] == []
    assert report["summary"]["opcodes_verified"] == 9
    assert report["summary"]["encoding_cases_verified"] >= 18
    assert report["summary"]["conformance_vectors_verified"] >= 17
    assert report["summary"]["total_py_js_mismatches"] == 0
    assert report["summary"]["total_edges_compared_py_vs_js"] >= 150


def test_comparative_source_lock_and_study_integrity() -> None:
    audit = validate_comparative_artifacts(ROOT)
    assert audit["ok"], audit["errors"]
    assert set(audit["source_lock_ids"]) >= {
        "CMP-PIO-1",
        "CMP-FLEXIO-1",
        "CMP-SAIL-1",
        "CMP-SHOC-1",
        "CMP-SEXTA-1",
        "CMP-CASPER-1",
    }


def test_evidence_e0086_present_and_passing() -> None:
    result_path = DEFAULT_EVIDENCE_DIR / "result.json"
    readme_path = DEFAULT_EVIDENCE_DIR / "README.md"
    assert result_path.is_file(), "Run tools/check_isa_spec_conformance.py --write-evidence first"
    assert readme_path.is_file()
    data = json.loads(result_path.read_text(encoding="utf-8"))
    assert data["status"] == "PASS_G9_COMPARATIVE_AND_ISA_SPEC"
    assert data["summary"]["total_py_js_mismatches"] == 0


def test_negative_control_mutated_bitfield_offset_caught_partition_and_encoding() -> None:
    """Mandatory G9 negative control 1a: shifting a bitfield offset in memory is immediately caught."""
    mutated = copy.deepcopy(load_isa_spec(DEFAULT_SPEC_PATH))
    set_inst = next(i for i in mutated["instructions"] if i["mnemonic"] == "SET")
    mask_field = next(f for f in set_inst["fields"] if f["name"] == "mask")
    mask_field["msb"] += 1
    mask_field["lsb"] += 1

    part_errors = validate_bitfield_partition(mutated)
    assert part_errors, "Expected partition validator to reject shifted bitfield offset"

    report = check_conformance(mutated, root=ROOT, check_comparative_docs=False)
    assert report["status"] == "FAIL_G9_CONFORMANCE"
    assert any("ENCODING[SET_basic_mask]" in e for e in report["errors"])
    assert any("PARTITION:" in e for e in report["errors"])


def test_negative_control_partition_preserving_offset_swap_caught_by_assembler_check() -> None:
    """Mandatory G9 negative control 1b: swapping two valid 8-bit field offsets passes partition but fails encoding."""
    mutated = copy.deepcopy(load_isa_spec(DEFAULT_SPEC_PATH))
    set_inst = next(i for i in mutated["instructions"] if i["mnemonic"] == "SET")
    oe_field = next(f for f in set_inst["fields"] if f["name"] == "oe")
    val_field = next(f for f in set_inst["fields"] if f["name"] == "value")
    oe_field["msb"], oe_field["lsb"], val_field["msb"], val_field["lsb"] = (
        val_field["msb"],
        val_field["lsb"],
        oe_field["msb"],
        oe_field["lsb"],
    )

    # Partition remains valid [31:0], proving the assembler cross-check catches silent bit-offset drift.
    assert validate_bitfield_partition(mutated) == []
    report = check_conformance(mutated, root=ROOT, check_comparative_docs=False)
    assert report["status"] == "FAIL_G9_CONFORMANCE"
    assert any("ENCODING[SET_basic_mask]" in e and "0x00ff55aa" in e for e in report["errors"])


def test_negative_control_all_illegal_reserved_opcodes_fail_closed_both_engines() -> None:
    """Mandatory G9 negative control 2: every illegal/reserved opcode fails closed into FAULTED on Python and JS."""
    spec = load_isa_spec(DEFAULT_SPEC_PATH)
    illegal_entries = spec["reserved_and_illegal_encodings"]
    assert len(illegal_entries) >= 10

    injected_vectors = [
        {
            "id": f"NEG_{item['id']}",
            "program_kind": "raw_words",
            "words_hex": [item["word_hex"], "80000000"],
            "tx0": 0,
            "tx1": 0,
            "idle_inputs": 0,
            "stimulus_steps": [{"cycles": 3, "rst_n": 1, "ena": 1, "ui_in": 0, "uio_in": 0}],
        }
        for item in illegal_entries
    ]

    node_out = run_node_batch([], injected_vectors)
    js_results = node_out["vector_results"]

    for vec in injected_vectors:
        py_res = run_vector_python(vec)
        js_res = js_results[vec["id"]]

        assert py_res["interface_id"] == 0x22
        assert js_res["interface_id"] == 0x22
        assert py_res["trace"] == js_res["trace"], f"Py vs JS diverged on illegal vector {vec['id']}"
        for row in py_res["trace"]:
            assert row["state"] == "FAULTED", f"{vec['id']} edge {row['edge']} did not fail closed into FAULTED"
            assert row["pc"] == 0
            assert row["uio_out"] == 0
            assert row["uio_oe"] == 0


def test_negative_control_tampered_golden_checkpoint_caught() -> None:
    """Mutating a golden checkpoint in an in-memory spec copy must fail conformance."""
    mutated = copy.deepcopy(load_isa_spec(DEFAULT_SPEC_PATH))
    v01 = next(v for v in mutated["conformance_vectors"] if v["id"] == "V01_set_mask_and_halt")
    v01["expected"]["checkpoints"][0]["uio_out"] ^= 0xFF

    report = check_conformance(mutated, root=ROOT, check_comparative_docs=False)
    assert report["status"] == "FAIL_G9_CONFORMANCE"
    assert any("VECTOR[V01_set_mask_and_halt] checkpoint edge 1.uio_out" in e for e in report["errors"])
