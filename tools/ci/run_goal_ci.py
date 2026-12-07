# SPDX-License-Identifier: Apache-2.0
"""Generic, data-driven CI runner for any goal declared in docs/programme/goal-graph.json.

Reads the goal definition dynamically from goal-graph.json (no hardcoded G7-G11 logic),
checks required upstream shared files, verifies DAG & cryptographic handoff integrity,
executes the goal's read-only verification runner without mutating tracked evidence,
asserts zero byte drift against expected_result_path, and emits a shareable JSON receipt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import programme_goals as pg  # noqa: E402


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_readonly_runner_cmd(goal: dict[str, Any], python_exe: str) -> list[str]:
    """Derive the read-only verification command from goal-graph.json verification_commands[0]."""
    cmds = goal.get("verification_commands") or []
    if not cmds:
        raise ValueError(f"{goal['id']}: verification_commands is empty in goal-graph.json")
    tokens = shlex.split(cmds[0])
    if tokens and tokens[0] in ("python", "python3"):
        tokens = [python_exe, "-B", *tokens[1:]]
    # Run strictly read-only in CI so tracked evidence files never drift.
    tokens = [t for t in tokens if t != "--write-evidence"]
    # For final rollup verifier (verify_research_programme.py), skip full v1 release here
    # because ProductionInputs already verified the 20 locked SRAM inputs upstream, and
    # skip nested pytest because TeamCity runs each goal's pytest suite explicitly in its job.
    if any(t.endswith("verify_research_programme.py") for t in tokens):
        tokens.extend(["--skip-v1-release", "--require-g11-done"])
    return tokens


def verify_goal_for_ci(
    goal_id: str,
    output_path: Path,
    upstream_files: list[str],
    graph_path: Path = pg.DEFAULT_GRAPH_PATH,
    root: Path = ROOT,
) -> dict[str, Any]:
    graph = pg.load_graph(graph_path)
    graph_errors = pg.validate_graph(graph, root, check_specs_exist=True)
    if graph_errors:
        raise RuntimeError(f"Programme graph invalid: {graph_errors}")

    by_id = {g["id"]: g for g in graph["goals"]}
    if goal_id not in by_id:
        raise ValueError(f"Unknown goal id {goal_id!r} in {graph_path}")
    goal = by_id[goal_id]

    upstream_records: dict[str, dict[str, Any]] = {}
    for rel in upstream_files:
        up = Path(rel) if Path(rel).is_absolute() else (root / rel)
        if not up.is_file() or up.stat().st_size == 0:
            raise FileNotFoundError(f"Missing or empty upstream shared artifact: {rel}")
        upstream_records[rel] = {
            "bytes": up.stat().st_size,
            "sha256": sha256_file(up),
        }

    handoff_check = pg.verify_handoff(goal, graph, root)
    if not handoff_check["valid"]:
        raise RuntimeError(
            f"{goal_id} handoff verification failed ({handoff_check['state']}): {handoff_check['errors']}"
        )

    ev_rel = pg.norm_rel(goal["expected_result_path"])
    ev_path = root / ev_rel
    pre_sha = sha256_file(ev_path)

    cmd = build_readonly_runner_cmd(goal, sys.executable)
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, check=False)
    elapsed_s = round(time.monotonic() - t0, 2)
    combined = (proc.stdout + "\n" + proc.stderr).strip()

    if proc.returncode != 0:
        raise RuntimeError(
            f"{goal_id} live runner failed (rc={proc.returncode}): {' '.join(cmd)}\n{combined[-1200:]}"
        )
    if goal["expected_status"] not in combined:
        raise RuntimeError(
            f"{goal_id} live runner did not emit expected status {goal['expected_status']!r}:\n{combined[-800:]}"
        )

    post_sha = sha256_file(ev_path)
    if post_sha != pre_sha:
        raise RuntimeError(f"{goal_id} live runner mutated tracked evidence {ev_rel}: {pre_sha} != {post_sha}")

    handoff_rel = pg.norm_rel(goal["handoff_path"])
    receipt = {
        "schema": "teamcity-programme-goal-receipt-v1",
        "goal_id": goal["id"],
        "stage": goal["stage"],
        "wave": goal["wave"],
        "title": goal["title"],
        "status": goal["expected_status"],
        "evidence_result_path": ev_rel,
        "evidence_result_sha256": post_sha,
        "handoff_path": handoff_rel,
        "handoff_sha256": sha256_file(root / handoff_rel),
        "zero_evidence_drift": True,
        "upstream_files_verified": upstream_records,
        "runner_elapsed_s": elapsed_s,
    }

    out = output_path if output_path.is_absolute() else (root / output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("goal_id", help="Goal ID declared in docs/programme/goal-graph.json (e.g. G7)")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON receipt path")
    parser.add_argument(
        "--upstream",
        action="append",
        default=[],
        help="Required upstream shared file passed from TeamCity dependency (repeatable)",
    )
    args = parser.parse_args(argv)

    try:
        receipt = verify_goal_for_ci(args.goal_id, args.output, args.upstream)
    except Exception as exc:
        print(f"FAIL[{args.goal_id}]: {exc}", file=sys.stderr)
        return 1

    print(
        f"PASS_TEAMCITY_GOAL[{receipt['goal_id']}]: {receipt['status']} "
        f"({receipt['runner_elapsed_s']:.2f} s, 0 drift -> {args.output.as_posix()})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
