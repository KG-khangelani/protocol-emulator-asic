# SPDX-License-Identifier: Apache-2.0
"""Tests and negative controls for the chained/parallel Programmability Research Programme DAG."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import programme_goals as pg  # noqa: E402


def _make_passing_goal_artifacts(tmp_root: Path, goal: dict, graph: dict) -> None:
    """Populate minimal valid artifacts and verified handoff for a goal inside a temp root."""
    dec = tmp_root / goal["reserved_decision_path"]
    dec.parent.mkdir(parents=True, exist_ok=True)
    dec.write_text(f"# Decision for {goal['id']}\n", encoding="utf-8")

    res = tmp_root / goal["expected_result_path"]
    res.parent.mkdir(parents=True, exist_ok=True)
    res.write_text(
        json.dumps({"status": goal["expected_status"], "goal": goal["id"]}, indent=2) + "\n",
        encoding="utf-8",
    )

    pg.write_handoff_receipt(
        goal["id"],
        summary=f"Synthetic test pass for {goal['id']}",
        v1_check="PASS_V1_RELEASE_READINESS_AUDIT",
        open_questions=[],
        graph=graph,
        root=tmp_root,
    )


def test_real_programme_graph_is_valid_and_strictly_disjoint() -> None:
    graph = pg.load_graph()
    errors = pg.validate_graph(graph, ROOT, check_specs_exist=True)
    assert errors == [], f"Unexpected graph validation errors: {errors}"

    locked = pg.load_production_locked_paths(ROOT)
    assert len(locked) >= 20, f"Expected >= 20 locked production paths, got {len(locked)}"
    assert "librelane_plugin_sram.py" in locked
    assert "sram_magicrc.tcl" in locked
    assert "src/m1_engine.v" in locked

    order = pg.topological_order(graph["goals"])
    assert order == ["G7", "G8", "G9", "G10", "G11"]

    ev = pg.evaluate_programme(graph, ROOT)
    assert ev["invalid_goals"] == []
    assert set(ev["done_goals"]) | set(ev["ready_goals"]) | set(ev["blocked_goals"]) == set(order)
    if not ev["all_complete"]:
        assert len(ev["ready_goals"]) >= 1


def test_parallel_and_chained_progression_unlocks_waves_in_order(tmp_path: Path) -> None:
    graph = pg.load_graph()
    by_id = {g["id"]: g for g in graph["goals"]}

    # Initially Wave 1 (G7, G8, G9) are all READY simultaneously; G10 & G11 are BLOCKED
    ev0 = pg.evaluate_programme(graph, tmp_path)
    assert ev0["ready_goals"] == ["G7", "G8", "G9"]
    assert ev0["blocked_goals"] == ["G10", "G11"]

    # Completing G7 and G8 alone must NOT unlock G10 while G9 is missing
    _make_passing_goal_artifacts(tmp_path, by_id["G7"], graph)
    _make_passing_goal_artifacts(tmp_path, by_id["G8"], graph)
    ev1 = pg.evaluate_programme(graph, tmp_path)
    assert ev1["done_goals"] == ["G7", "G8"]
    assert ev1["ready_goals"] == ["G9"]
    assert ev1["goals"]["G10"]["waiting_on"] == ["G9"]

    # Completing G9 unlocks Wave 2 (G10)
    _make_passing_goal_artifacts(tmp_path, by_id["G9"], graph)
    ev2 = pg.evaluate_programme(graph, tmp_path)
    assert ev2["ready_goals"] == ["G10"]
    assert ev2["blocked_goals"] == ["G11"]

    # Completing G10 unlocks Wave 3 (G11)
    _make_passing_goal_artifacts(tmp_path, by_id["G10"], graph)
    ev3 = pg.evaluate_programme(graph, tmp_path)
    assert ev3["ready_goals"] == ["G11"]

    # Completing G11 finishes the entire programme
    _make_passing_goal_artifacts(tmp_path, by_id["G11"], graph)
    ev4 = pg.evaluate_programme(graph, tmp_path)
    assert ev4["all_complete"] is True
    assert ev4["ready_goals"] == []


def test_negative_control_overlapping_parallel_paths_rejected() -> None:
    graph = copy.deepcopy(pg.load_graph())
    graph["goals"][1]["owned_paths"].append("docs/research/v1-capability-inventory.json")
    errors = pg.validate_graph(graph, ROOT, check_specs_exist=True)
    assert any("CONCURRENT path overlap between G7" in e and "G8" in e for e in errors)


def test_negative_control_protected_v1_or_shared_index_edit_rejected() -> None:
    graph = copy.deepcopy(pg.load_graph())
    graph["goals"][0]["owned_paths"].append("src/m1_engine.v")
    graph["goals"][1]["owned_paths"].append("docs/state.md")
    errors = pg.validate_graph(graph, ROOT, check_specs_exist=True)
    assert any("overlaps protected v1.0.0 path" in e for e in errors)
    assert any("overlaps shared index path" in e for e in errors)


def test_negative_control_tampered_evidence_invalidates_handoff_and_blocks_chain(tmp_path: Path) -> None:
    graph = pg.load_graph()
    by_id = {g["id"]: g for g in graph["goals"]}
    for gid in ("G7", "G8", "G9"):
        _make_passing_goal_artifacts(tmp_path, by_id[gid], graph)

    # Tamper with G7's evidence JSON after handoff creation
    g7_res = tmp_path / by_id["G7"]["expected_result_path"]
    g7_res.write_text('{"status": "PASS_G7_V1_CAPABILITY_INVENTORY", "tampered": true}\n', encoding="utf-8")

    ev = pg.evaluate_programme(graph, tmp_path)
    assert ev["goals"]["G7"]["state"] == "INVALID_HANDOFF"
    assert ev["goals"]["G10"]["state"] == "BLOCKED"
    assert "G7" in ev["goals"]["G10"]["waiting_on"]


def test_scope_checker_enforces_wave1_isolation_and_allows_wave3_rollup() -> None:
    graph = pg.load_graph()

    # Clean Wave 1 edit passes
    assert pg.check_scope("G7", ["docs/research/v1-capability-inventory.md", "tools/audit_v1_inventory.py"], graph, ROOT) == []

    # Wave 1 touching shared index, frozen v1.0.0, or sibling goal fails
    bad = pg.check_scope(
        "G7",
        ["docs/state.md", "src/project.v", "experiments/astronomy_timestamp/ref_verifier.py"],
        graph,
        ROOT,
    )
    assert any("SHARED_INDEX_VIOLATION" in v for v in bad)
    assert any("PROTECTED_V1_VIOLATION" in v for v in bad)
    assert any("OUT_OF_SCOPE_VIOLATION" in v and "owner=G8" in v for v in bad)

    # Wave 3 (G11) is allowed to roll up shared index files, still forbidden from frozen v1.0.0
    assert pg.check_scope("G11", ["docs/state.md", "docs/goals.md", "docs/reports/programmability-research-v0.2-report.md"], graph, ROOT) == []
    bad_g11 = pg.check_scope("G11", ["info.yaml"], graph, ROOT)
    assert any("PROTECTED_V1_VIOLATION" in v for v in bad_g11)


def test_prompts_render_for_all_goals_and_chain() -> None:
    graph = pg.load_graph()
    for g in graph["goals"]:
        txt = pg.render_goal_prompt(g, graph)
        assert g["id"] in txt
        assert g["spec_path"] in txt
        assert "write-handoff" in txt
    chain_txt = pg.render_chain_prompt(graph)
    assert "G7 -> G8 -> G9 -> G10 -> G11" in chain_txt
    assert "ALL_GOALS_COMPLETE" in chain_txt
