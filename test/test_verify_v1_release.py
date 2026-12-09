# SPDX-License-Identifier: Apache-2.0
"""Positive and fail-closed evidence-integrity controls for the v1 release verifier."""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import verify_v1_release as verifier  # noqa: E402


def _write_studio_data(root: Path) -> None:
    overlays = {
        "metal_wires": [1],
        "ir_heatmap": [1],
        "pdn_stripes": [1],
        "cts_tree": [1],
        "cmp_density_grid": [1],
    }
    data = {
        "presets": list(range(21)),
        "dies": {"v0.1.0-submitted": overlays, "od128-min": {}, "council": {}},
        "formal_eqy": {"status": "PASS"},
        "lower_levels": {"status": "PASS"},
        "pdn_signoff": {"status": "PASS"},
        "cts_ocv_si": {"status": "PASS"},
        "foundry_signoff": {"status": "PASS"},
    }
    encoded = json.dumps(data).encode("utf-8")
    for rel in ("web/studio/public/studio_data.json", "site/studio/studio_data.json"):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encoded)


def test_evidence_digest_rejects_same_status_tamper(tmp_path: Path, monkeypatch) -> None:
    evidence = tmp_path / "evidence/result.json"
    evidence.parent.mkdir(parents=True)
    evidence.write_text('{"status": "PASS", "cases": [1]}\n', encoding="utf-8")
    _write_studio_data(tmp_path)

    monkeypatch.setattr(verifier, "ROOT", tmp_path)
    monkeypatch.setattr(
        verifier,
        "REQUIRED_EVIDENCE",
        [("E0001", "evidence/result.json", verifier.sha256_file(evidence), "PASS")],
    )

    clean = verifier.audit_evidence_and_studio()
    assert clean["ok"] is True
    assert clean["records"]["E0001"]["status"] == "PASS"

    evidence.write_text('{"status": "PASS", "cases": []}\n', encoding="utf-8")
    tampered = verifier.audit_evidence_and_studio()
    assert tampered["ok"] is False
    assert any("E0001 SHA-256 mismatch" in error for error in tampered["errors"])
