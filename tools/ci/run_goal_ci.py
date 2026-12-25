# SPDX-License-Identifier: Apache-2.0
"""Generic, data-driven CI runner for any goal declared in docs/programme/goal-graph.json.

Reads the goal definition dynamically from goal-graph.json (no hardcoded G7-G11 logic),
authenticates required upstream goal receipts, verifies DAG & cryptographic handoff integrity,
executes the goal's read-only verification runner, fails if that run touched the tracked evidence,
and emits a shareable JSON receipt. It does not compare the runner's fresh result with the tracked
one: the runners print only a status, and their results hold runtimes that differ on every run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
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

TEAMCITY_RECEIPT_SCHEMA = "teamcity-programme-goal-receipt-v2"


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
    # The final rollup verifier (verify_research_programme.py) does not repeat the full v1 release
    # audit here: this job has no Z3 or web build. The judge-audit job in
    # .github/workflows/host-tests.yaml runs it on every pull request.
    if any(t.endswith("verify_research_programme.py") for t in tokens):
        tokens.extend(["--skip-v1-release", "--require-g11-done"])
    return tokens


def _trusted_goal_binding(goal: dict[str, Any], root: Path) -> dict[str, str]:
    """Return the checked-out evidence and handoff identity for a programme goal."""
    evidence_rel = pg.norm_rel(goal["expected_result_path"])
    handoff_rel = pg.norm_rel(goal["handoff_path"])
    return {
        "evidence_result_path": evidence_rel,
        "evidence_result_sha256": sha256_file(root / evidence_rel),
        "handoff_path": handoff_rel,
        "handoff_sha256": sha256_file(root / handoff_rel),
    }


def verify_upstream_receipts(
    goal: dict[str, Any],
    graph: dict[str, Any],
    upstream_files: list[str],
    root: Path,
) -> dict[str, dict[str, Any]]:
    """Bind each receipt to its successful producer via a separate TeamCity job parameter."""
    by_id = {g["id"]: g for g in graph["goals"]}
    expected_ids = list(goal.get("depends_on", []))
    if len(upstream_files) != len(expected_ids):
        raise RuntimeError(
            f"{goal['id']} requires exactly {len(expected_ids)} upstream goal receipt(s) "
            f"for {expected_ids}, received {len(upstream_files)}"
        )

    verified: dict[str, dict[str, Any]] = {}
    for rel in upstream_files:
        path = Path(rel) if Path(rel).is_absolute() else (root / rel)
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"Missing or empty upstream goal receipt: {rel}")

        try:
            payload = path.read_bytes()
            receipt = json.loads(payload.decode("utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Invalid upstream goal receipt JSON {rel}: {exc}") from exc
        if not isinstance(receipt, dict):
            raise RuntimeError(f"Upstream goal receipt {rel} must contain a JSON object")

        upstream_id = receipt.get("goal_id")
        if upstream_id not in expected_ids:
            raise RuntimeError(
                f"Upstream goal receipt {rel} identifies {upstream_id!r}; "
                f"{goal['id']} directly depends on {expected_ids}"
            )
        if upstream_id in verified:
            raise RuntimeError(f"Duplicate upstream goal receipt for {upstream_id}: {rel}")

        # TeamCity supplies this value independently of the transferred artifact.
        digest = hashlib.sha256(payload).hexdigest()
        if os.environ.get(f"GOAL_{upstream_id}_SHA256") != digest:
            raise RuntimeError(f"{upstream_id} producer digest missing or mismatched for {rel}")

        upstream_goal = by_id[upstream_id]
        handoff_check = pg.verify_handoff(upstream_goal, graph, root)
        if not handoff_check["valid"]:
            raise RuntimeError(
                f"{upstream_id} checked-out handoff verification failed "
                f"({handoff_check['state']}): {handoff_check['errors']}"
            )
        trusted = _trusted_goal_binding(upstream_goal, root)
        expected_fields: dict[str, Any] = {
            "schema": TEAMCITY_RECEIPT_SCHEMA,
            "goal_id": upstream_id,
            "stage": upstream_goal["stage"],
            "wave": upstream_goal["wave"],
            "title": upstream_goal["title"],
            "status": upstream_goal["expected_status"],
            **trusted,
        }
        for field, expected in expected_fields.items():
            if receipt.get(field) != expected:
                raise RuntimeError(
                    f"Upstream goal receipt {rel} has {field}={receipt.get(field)!r}; "
                    f"expected {expected!r}"
                )

        nested = receipt.get("upstream_goal_receipts")
        nested_ids = list(upstream_goal.get("depends_on", []))
        if not isinstance(nested, dict) or set(nested) != set(nested_ids):
            actual_ids = sorted(nested) if isinstance(nested, dict) else None
            raise RuntimeError(
                f"Upstream goal receipt {rel} has dependency bindings {actual_ids!r}; "
                f"expected {nested_ids!r}"
            )
        for nested_id in nested_ids:
            nested_goal = by_id[nested_id]
            nested_handoff = pg.verify_handoff(nested_goal, graph, root)
            if not nested_handoff["valid"]:
                raise RuntimeError(
                    f"{nested_id} checked-out handoff verification failed "
                    f"({nested_handoff['state']}): {nested_handoff['errors']}"
                )
            nested_record = nested[nested_id]
            nested_trusted = _trusted_goal_binding(nested_goal, root)
            if not isinstance(nested_record, dict):
                raise RuntimeError(f"Upstream goal receipt {rel} has malformed {nested_id} binding")
            for field in ("evidence_result_sha256", "handoff_sha256"):
                if nested_record.get(field) != nested_trusted[field]:
                    raise RuntimeError(
                        f"Upstream goal receipt {rel} has invalid {nested_id} {field} binding"
                    )

        verified[upstream_id] = {
            "artifact_path": rel,
            "artifact_bytes": len(payload),
            "artifact_sha256": digest,
            "evidence_result_sha256": trusted["evidence_result_sha256"],
            "handoff_sha256": trusted["handoff_sha256"],
        }

    missing = [upstream_id for upstream_id in expected_ids if upstream_id not in verified]
    if missing:
        raise RuntimeError(f"Missing upstream goal receipt(s) for {missing}")
    return verified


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

    upstream_records = verify_upstream_receipts(goal, graph, upstream_files, root)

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
        "schema": TEAMCITY_RECEIPT_SCHEMA,
        "goal_id": goal["id"],
        "stage": goal["stage"],
        "wave": goal["wave"],
        "title": goal["title"],
        "status": goal["expected_status"],
        "evidence_result_path": ev_rel,
        "evidence_result_sha256": post_sha,
        "handoff_path": handoff_rel,
        "handoff_sha256": sha256_file(root / handoff_rel),
        "upstream_goal_receipts": upstream_records,
        "runner_elapsed_s": elapsed_s,
    }

    out = output_path if output_path.is_absolute() else (root / output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(receipt, indent=2) + "\n").encode("utf-8")
    out.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    print(f"##teamcity[setParameter name='goal.receipt.sha256' value='{digest}']")
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("goal_id", help="Goal ID declared in docs/programme/goal-graph.json (e.g. G7)")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON receipt path")
    parser.add_argument(
        "--upstream",
        action="append",
        default=[],
        help="Required direct-dependency goal receipt with GOAL_<ID>_SHA256 from its producer (repeatable)",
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
