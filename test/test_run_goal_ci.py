# SPDX-License-Identifier: Apache-2.0
"""Static contract tests for authenticated TeamCity programme-goal receipts."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import programme_goals as pg  # noqa: E402
from tools.ci import run_goal_ci as rgc  # noqa: E402


def _goal(goal_id: str, depends_on: list[str]) -> dict:
    base = f"artifacts/{goal_id}"
    return {
        "id": goal_id,
        "stage": f"Stage {goal_id}",
        "wave": len(depends_on) + 1,
        "title": f"Goal {goal_id}",
        "depends_on": depends_on,
        "expected_status": f"PASS_{goal_id}",
        "expected_result_path": f"{base}/result.json",
        "handoff_path": f"{base}/handoff.json",
        "reserved_decision_path": f"{base}/decision.md",
        "owned_paths": [f"{base}/"],
    }


def _write_goal_artifacts(root: Path, goal: dict) -> None:
    decision = root / goal["reserved_decision_path"]
    evidence = root / goal["expected_result_path"]
    handoff = root / goal["handoff_path"]
    decision.parent.mkdir(parents=True, exist_ok=True)
    decision.write_text(f"# {goal['id']}\n", encoding="utf-8")
    evidence.write_text(json.dumps({"status": goal["expected_status"]}) + "\n", encoding="utf-8")
    handoff.write_text(
        json.dumps(
            {
                "schema": pg.HANDOFF_SCHEMA,
                "goal_id": goal["id"],
                "status": "PASS",
                "v1_regression_check": "PASS_V1_RELEASE_READINESS_AUDIT",
                "decision_path": goal["reserved_decision_path"],
                "evidence_result_path": goal["expected_result_path"],
                "evidence_result_sha256": rgc.sha256_file(evidence),
                "evidence_status": goal["expected_status"],
                "owned_artifacts": [
                    {"path": goal["reserved_decision_path"], "sha256": rgc.sha256_file(decision)},
                    {"path": goal["expected_result_path"], "sha256": rgc.sha256_file(evidence)},
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _graph(root: Path) -> tuple[dict, dict[str, dict]]:
    goals = [_goal("G1", []), _goal("G2", ["G1"]), _goal("G3", ["G2"])]
    graph = {"goals": goals, "protected_v1_paths": []}
    for goal in goals:
        _write_goal_artifacts(root, goal)
    return graph, {goal["id"]: goal for goal in goals}


def _dependency_record(root: Path, goal: dict) -> dict[str, object]:
    return {
        "artifact_path": f"{goal['id']}.json",
        "artifact_bytes": 1,
        "artifact_sha256": "0" * 64,
        "evidence_result_sha256": rgc.sha256_file(root / goal["expected_result_path"]),
        "handoff_sha256": rgc.sha256_file(root / goal["handoff_path"]),
    }


def _write_teamcity_receipt(path: Path, root: Path, goal: dict, by_id: dict[str, dict]) -> None:
    binding = rgc._trusted_goal_binding(goal, root)
    receipt = {
        "schema": rgc.TEAMCITY_RECEIPT_SCHEMA,
        "goal_id": goal["id"],
        "stage": goal["stage"],
        "wave": goal["wave"],
        "title": goal["title"],
        "status": goal["expected_status"],
        **binding,
        "zero_evidence_drift": True,
        "upstream_goal_receipts": {
            dep_id: _dependency_record(root, by_id[dep_id]) for dep_id in goal["depends_on"]
        },
    }
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


def test_goal_without_dependencies_accepts_no_upstream_receipts(tmp_path: Path) -> None:
    graph, by_id = _graph(tmp_path)
    assert rgc.verify_upstream_receipts(by_id["G1"], graph, [], tmp_path) == {}


def test_valid_direct_dependency_receipt_binds_checked_out_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph, by_id = _graph(tmp_path)
    receipt_path = tmp_path / "G1-teamcity.json"
    _write_teamcity_receipt(receipt_path, tmp_path, by_id["G1"], by_id)

    monkeypatch.setenv("GOAL_G1_SHA256", rgc.sha256_file(receipt_path))
    verified = rgc.verify_upstream_receipts(
        by_id["G2"], graph, [str(receipt_path)], tmp_path
    )

    assert set(verified) == {"G1"}
    assert verified["G1"]["evidence_result_sha256"] == rgc.sha256_file(
        tmp_path / by_id["G1"]["expected_result_path"]
    )
    assert verified["G1"]["handoff_sha256"] == rgc.sha256_file(
        tmp_path / by_id["G1"]["handoff_path"]
    )


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        ("schema", "teamcity-programme-goal-receipt-v1"),
        ("goal_id", "G3"),
        ("status", "FAIL_G1"),
        ("evidence_result_sha256", "a" * 64),
        ("handoff_sha256", "b" * 64),
        ("zero_evidence_drift", False),
    ],
)
def test_tampered_or_misrouted_receipt_fails_closed(
    tmp_path: Path, field: str, replacement: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph, by_id = _graph(tmp_path)
    receipt_path = tmp_path / "G1-teamcity.json"
    _write_teamcity_receipt(receipt_path, tmp_path, by_id["G1"], by_id)
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt[field] = replacement
    receipt_path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")

    monkeypatch.setenv("GOAL_G1_SHA256", rgc.sha256_file(receipt_path))
    with pytest.raises(RuntimeError):
        rgc.verify_upstream_receipts(by_id["G2"], graph, [str(receipt_path)], tmp_path)


def test_arbitrary_bytes_cannot_substitute_for_receipt(tmp_path: Path) -> None:
    graph, by_id = _graph(tmp_path)
    arbitrary = tmp_path / "arbitrary.bin"
    arbitrary.write_bytes(b"x")

    with pytest.raises(RuntimeError, match="Invalid upstream goal receipt JSON"):
        rgc.verify_upstream_receipts(by_id["G2"], graph, [str(arbitrary)], tmp_path)


def test_nested_dependency_digest_must_match_trusted_handoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph, by_id = _graph(tmp_path)
    receipt_path = tmp_path / "G2-teamcity.json"
    _write_teamcity_receipt(receipt_path, tmp_path, by_id["G2"], by_id)
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["upstream_goal_receipts"]["G1"]["handoff_sha256"] = "c" * 64
    receipt_path.write_text(json.dumps(receipt) + "\n", encoding="utf-8")

    monkeypatch.setenv("GOAL_G2_SHA256", rgc.sha256_file(receipt_path))
    with pytest.raises(RuntimeError, match="invalid G1 handoff_sha256 binding"):
        rgc.verify_upstream_receipts(by_id["G3"], graph, [str(receipt_path)], tmp_path)


def test_missing_or_extra_dependency_receipts_fail_closed(tmp_path: Path) -> None:
    graph, by_id = _graph(tmp_path)
    receipt_path = tmp_path / "G1-teamcity.json"
    _write_teamcity_receipt(receipt_path, tmp_path, by_id["G1"], by_id)

    with pytest.raises(RuntimeError, match="requires exactly 1 upstream goal receipt"):
        rgc.verify_upstream_receipts(by_id["G2"], graph, [], tmp_path)
    with pytest.raises(RuntimeError, match="requires exactly 1 upstream goal receipt"):
        rgc.verify_upstream_receipts(
            by_id["G2"], graph, [str(receipt_path), str(receipt_path)], tmp_path
        )


def test_checkout_consistent_replacement_requires_producer_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph, by_id = _graph(tmp_path)
    path = tmp_path / "G1.json"
    _write_teamcity_receipt(path, tmp_path, by_id["G1"], by_id)
    monkeypatch.delenv("GOAL_G1_SHA256", raising=False)
    with pytest.raises(RuntimeError, match="producer digest"):
        rgc.verify_upstream_receipts(by_id["G2"], graph, [str(path)], tmp_path)

    monkeypatch.setenv("GOAL_G1_SHA256", rgc.sha256_file(path))
    replacement = json.loads(path.read_bytes())
    replacement["runner_elapsed_s"] = 0
    path.write_text(json.dumps(replacement), encoding="utf-8")
    with pytest.raises(RuntimeError, match="producer digest"):
        rgc.verify_upstream_receipts(by_id["G2"], graph, [str(path)], tmp_path)


def test_producer_publishes_digest_of_consumed_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    graph, by_id = _graph(tmp_path)
    monkeypatch.setattr(pg, "load_graph", lambda path: graph)
    monkeypatch.setattr(pg, "validate_graph", lambda *args, **kwargs: [])
    monkeypatch.setattr(
        rgc, "build_readonly_runner_cmd", lambda goal, exe: [exe, "-c", "print('PASS_G1')"]
    )
    path = tmp_path / "G1.json"
    rgc.verify_goal_for_ci("G1", path, [], root=tmp_path)
    digest = rgc.sha256_file(path)
    assert capsys.readouterr().out.strip() == (
        f"##teamcity[setParameter name='goal.receipt.sha256' value='{digest}']"
    )
    monkeypatch.setenv("GOAL_G1_SHA256", digest)
    records = rgc.verify_upstream_receipts(by_id["G2"], graph, [str(path)], tmp_path)
    assert records["G1"]["artifact_sha256"] == digest
    assert records["G1"]["artifact_bytes"] == path.stat().st_size
