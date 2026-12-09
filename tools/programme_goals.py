# SPDX-License-Identifier: Apache-2.0
"""Coordinator for the chained and parallel non-overlapping Programmability Research Programme (G7-G11).

Supports two execution workflows over the same frozen goal DAG (docs/programme/goal-graph.json):
  1. Parallel multi-session execution: Wave 1 goals (G7, G8, G9) have strictly disjoint file
     ownership and write atomic handoff receipts under docs/programme/handoffs/ without touching
     shared repo index files or frozen v1.0.0 hardware inputs.
  2. Chained sequential execution: completing each goal writes a SHA-256 verified handoff receipt
     that unlocks downstream goals automatically (G7+G8+G9 -> G10 -> G11).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_GRAPH_PATH = ROOT / "docs/programme/goal-graph.json"
HANDOFF_SCHEMA = "programme-handoff-v1"
GRAPH_SCHEMA = "programmability-programme-graph-v1"


def norm_rel(path: str) -> str:
    """Normalize a repository-relative POSIX path, preserving trailing '/' for directories."""
    trailing = path.endswith("/") or path.endswith("\\")
    cleaned = path.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")
    while "//" in cleaned:
        cleaned = cleaned.replace("//", "/")
    if trailing and cleaned and not cleaned.endswith("/"):
        cleaned += "/"
    return cleaned


def paths_overlap(a: str, b: str) -> bool:
    """Return True if two repo-relative file or directory-prefix patterns overlap."""
    na = norm_rel(a).rstrip("/")
    nb = norm_rel(b).rstrip("/")
    if not na or not nb:
        return False
    return na == nb or na.startswith(nb + "/") or nb.startswith(na + "/")


def path_matches_patterns(rel_path: str, patterns: list[str]) -> bool:
    """Return True if a concrete file path falls inside any declared owned/protected pattern."""
    nr = norm_rel(rel_path).rstrip("/")
    for pat in patterns:
        np = norm_rel(pat)
        if np.endswith("/"):
            if nr == np.rstrip("/") or nr.startswith(np):
                return True
        else:
            if nr == np:
                return True
    return False


FileBytesReader = Callable[[Path], bytes]


def read_file_bytes(path: Path, read_bytes: FileBytesReader | None = None) -> bytes:
    """Read a file through an optional repository-content provider."""
    return read_bytes(path) if read_bytes is not None else path.read_bytes()


def sha256_file(path: Path, read_bytes: FileBytesReader | None = None) -> str:
    return hashlib.sha256(read_file_bytes(path, read_bytes)).hexdigest()


def load_graph(graph_path: Path = DEFAULT_GRAPH_PATH) -> dict[str, Any]:
    return json.loads(graph_path.read_text(encoding="utf-8"))


def load_production_locked_paths(root: Path = ROOT) -> list[str]:
    profile_path = root / "tools/production-profile.json"
    if not profile_path.is_file():
        return []
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    locked: list[str] = []
    for section in ("files_sha256", "files", "physical_inputs", "inputs", "locked_files"):
        items = profile.get(section)
        if isinstance(items, dict):
            locked.extend(norm_rel(k) for k in items.keys())
        elif isinstance(items, list):
            for entry in items:
                if isinstance(entry, dict) and entry.get("path"):
                    locked.append(norm_rel(str(entry["path"])))
                elif isinstance(entry, str):
                    locked.append(norm_rel(entry))
    for block in ("qualification", "combined_regression", "normal_command_verification", "corrected_netlist_pair"):
        item = profile.get(block)
        if isinstance(item, dict) and item.get("path"):
            locked.append(norm_rel(str(item["path"])))
    if isinstance(profile.get("decision"), str):
        locked.append(norm_rel(profile["decision"]))
    return sorted(set(locked))


def all_protected_paths(graph: dict[str, Any], root: Path = ROOT) -> list[str]:
    paths = [norm_rel(p) for p in graph.get("protected_v1_paths", [])]
    paths.extend(load_production_locked_paths(root))
    return sorted(set(paths))


def topological_order(goals: list[dict[str, Any]]) -> list[str]:
    by_id = {g["id"]: g for g in goals}
    indegree = {gid: 0 for gid in by_id}
    children: dict[str, list[str]] = {gid: [] for gid in by_id}
    for g in goals:
        for dep in g.get("depends_on", []):
            if dep not in by_id:
                raise ValueError(f"Goal {g['id']} depends on unknown goal {dep!r}")
            children[dep].append(g["id"])
            indegree[g["id"]] += 1

    queue = sorted([gid for gid, deg in indegree.items() if deg == 0])
    order: list[str] = []
    while queue:
        cur = queue.pop(0)
        order.append(cur)
        for nxt in sorted(children[cur]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
                queue.sort()

    if len(order) != len(by_id):
        remaining = sorted(set(by_id) - set(order))
        raise ValueError(f"Cycle detected in goal DAG involving: {', '.join(remaining)}")
    return order


def ancestors_map(goals: list[dict[str, Any]]) -> dict[str, set[str]]:
    by_id = {g["id"]: g for g in goals}
    memo: dict[str, set[str]] = {}

    def dfs(gid: str) -> set[str]:
        if gid in memo:
            return memo[gid]
        anc: set[str] = set()
        for dep in by_id[gid].get("depends_on", []):
            anc.add(dep)
            anc.update(dfs(dep))
        memo[gid] = anc
        return anc

    for gid in by_id:
        dfs(gid)
    return memo


def validate_graph(graph: dict[str, Any], root: Path = ROOT, check_specs_exist: bool = True) -> list[str]:
    """Validate DAG integrity, strict disjoint ownership, and v1.0.0 immutability guards."""
    errors: list[str] = []
    if graph.get("schema") != GRAPH_SCHEMA:
        errors.append(f"Unexpected graph schema: {graph.get('schema')!r} != {GRAPH_SCHEMA!r}")

    goals = graph.get("goals", [])
    if not goals:
        errors.append("Goal list is empty")
        return errors

    seen_ids: set[str] = set()
    seen_evidence: set[str] = set()
    seen_decisions: set[str] = set()
    seen_handoffs: set[str] = set()
    for g in goals:
        gid = g.get("id", "")
        if not gid:
            errors.append("Encountered goal with empty id")
            continue
        if gid in seen_ids:
            errors.append(f"Duplicate goal id: {gid}")
        seen_ids.add(gid)

        owned = [norm_rel(p) for p in g.get("owned_paths", [])]
        if not owned:
            errors.append(f"{gid}: owned_paths must not be empty")

        spec_path = norm_rel(g.get("spec_path", ""))
        if not spec_path:
            errors.append(f"{gid}: missing spec_path")
        elif check_specs_exist and not (root / spec_path).is_file():
            errors.append(f"{gid}: spec_path does not exist: {spec_path}")

        for field_name, seen_set in (
            ("reserved_evidence_dir", seen_evidence),
            ("reserved_decision_path", seen_decisions),
            ("handoff_path", seen_handoffs),
        ):
            val = norm_rel(g.get(field_name, ""))
            if not val:
                errors.append(f"{gid}: missing {field_name}")
            else:
                key = val.rstrip("/")
                if key in seen_set:
                    errors.append(f"{gid}: duplicate {field_name}: {val}")
                seen_set.add(key)
                if not path_matches_patterns(val, owned):
                    errors.append(f"{gid}: {field_name} ({val}) is not covered by owned_paths")

        res_path = norm_rel(g.get("expected_result_path", ""))
        if not res_path or not path_matches_patterns(res_path, owned):
            errors.append(f"{gid}: expected_result_path ({res_path}) is not covered by owned_paths")

        if g.get("parallel_group") and g.get("allow_shared_index_edits"):
            errors.append(f"{gid}: parallel goal in group {g['parallel_group']!r} cannot allow_shared_index_edits")

    try:
        topological_order(goals)
    except ValueError as exc:
        errors.append(str(exc))
        return errors

    protected = all_protected_paths(graph, root)
    shared_index = [norm_rel(p) for p in graph.get("shared_index_paths", [])]

    for g in goals:
        gid = g["id"]
        owned = [norm_rel(p) for p in g.get("owned_paths", [])]
        for op in owned:
            for pp in protected:
                if paths_overlap(op, pp):
                    errors.append(f"{gid}: owned path {op!r} overlaps protected v1.0.0 path {pp!r}")
            if not g.get("allow_shared_index_edits"):
                for sp in shared_index:
                    if paths_overlap(op, sp):
                        errors.append(f"{gid}: owned path {op!r} overlaps shared index path {sp!r}")

    anc = ancestors_map(goals)
    for i in range(len(goals)):
        for j in range(i + 1, len(goals)):
            ga, gb = goals[i], goals[j]
            ida, idb = ga["id"], gb["id"]
            can_run_in_parallel = (ida not in anc[idb]) and (idb not in anc[ida])
            for pa in ga.get("owned_paths", []):
                for pb in gb.get("owned_paths", []):
                    if paths_overlap(pa, pb):
                        tag = "CONCURRENT" if can_run_in_parallel else "CHAINED"
                        errors.append(
                            f"{tag} path overlap between {ida} ({pa!r}) and {idb} ({pb!r})"
                        )

    return errors


def verify_handoff(
    goal: dict[str, Any],
    graph: dict[str, Any],
    root: Path = ROOT,
    *,
    read_bytes: FileBytesReader | None = None,
) -> dict[str, Any]:
    """Cryptographically verify a goal's handoff receipt and its referenced artifacts."""
    hpath = root / norm_rel(goal["handoff_path"])
    if not hpath.is_file():
        return {"state": "MISSING", "valid": False, "errors": []}

    errors: list[str] = []
    try:
        data = json.loads(read_file_bytes(hpath, read_bytes).decode("utf-8"))
    except Exception as exc:
        return {"state": "INVALID_HANDOFF", "valid": False, "errors": [f"Invalid JSON: {exc}"]}

    if data.get("schema") != HANDOFF_SCHEMA:
        errors.append(f"Unexpected handoff schema: {data.get('schema')!r}")
    if data.get("goal_id") != goal["id"]:
        errors.append(f"Handoff goal_id {data.get('goal_id')!r} != {goal['id']!r}")
    if data.get("status") != "PASS":
        errors.append(f"Handoff status is {data.get('status')!r}, expected 'PASS'")
    if data.get("v1_regression_check") != "PASS_V1_RELEASE_READINESS_AUDIT":
        errors.append(
            f"Handoff v1_regression_check is {data.get('v1_regression_check')!r}, expected 'PASS_V1_RELEASE_READINESS_AUDIT'"
        )

    expected_decision = norm_rel(goal["reserved_decision_path"])
    if norm_rel(str(data.get("decision_path", ""))) != expected_decision:
        errors.append(f"decision_path mismatch: {data.get('decision_path')!r} != {expected_decision!r}")
    elif not (root / expected_decision).is_file():
        errors.append(f"Missing decision file: {expected_decision}")

    expected_result = norm_rel(goal["expected_result_path"])
    if norm_rel(str(data.get("evidence_result_path", ""))) != expected_result:
        errors.append(f"evidence_result_path mismatch: {data.get('evidence_result_path')!r} != {expected_result!r}")
    else:
        rfile = root / expected_result
        if not rfile.is_file():
            errors.append(f"Missing evidence result file: {expected_result}")
        else:
            try:
                result_bytes = read_file_bytes(rfile, read_bytes)
                actual_sha = hashlib.sha256(result_bytes).hexdigest()
                if data.get("evidence_result_sha256") != actual_sha:
                    errors.append(
                        f"evidence_result_sha256 mismatch: recorded {data.get('evidence_result_sha256')!r}, actual {actual_sha!r}"
                    )
                rdata = json.loads(result_bytes.decode("utf-8"))
                if rdata.get("status") != goal["expected_status"]:
                    errors.append(
                        f"Evidence result status {rdata.get('status')!r} != expected {goal['expected_status']!r}"
                    )
            except Exception as exc:
                errors.append(f"Could not parse evidence result JSON {expected_result}: {exc}")

    if data.get("evidence_status") != goal["expected_status"]:
        errors.append(
            f"Handoff evidence_status {data.get('evidence_status')!r} != expected {goal['expected_status']!r}"
        )

    owned_patterns = [norm_rel(p) for p in goal.get("owned_paths", [])]
    protected = all_protected_paths(graph, root)
    artifacts = data.get("owned_artifacts", [])
    if not isinstance(artifacts, list) or not artifacts:
        errors.append("owned_artifacts must be a non-empty list")
    else:
        for item in artifacts:
            ap = norm_rel(str(item.get("path", "")))
            recorded_sha = item.get("sha256")
            if not ap or not recorded_sha:
                errors.append(f"Malformed owned_artifacts entry: {item!r}")
                continue
            if path_matches_patterns(ap, protected):
                errors.append(f"Artifact {ap!r} lies inside protected v1.0.0 paths")
            if not path_matches_patterns(ap, owned_patterns):
                errors.append(f"Artifact {ap!r} is outside {goal['id']} owned_paths")
            full = root / ap
            if not full.is_file():
                errors.append(f"Artifact file missing on disk: {ap}")
            else:
                try:
                    if sha256_file(full, read_bytes) != recorded_sha:
                        errors.append(f"Artifact SHA-256 mismatch for {ap}")
                except Exception as exc:
                    errors.append(f"Could not read artifact {ap}: {exc}")

    valid = len(errors) == 0
    return {
        "state": "DONE" if valid else "INVALID_HANDOFF",
        "valid": valid,
        "errors": errors,
        "handoff": data if valid else None,
    }


def evaluate_programme(
    graph: dict[str, Any],
    root: Path = ROOT,
    *,
    read_bytes: FileBytesReader | None = None,
) -> dict[str, Any]:
    order = topological_order(graph["goals"])
    by_id = {g["id"]: g for g in graph["goals"]}
    statuses: dict[str, dict[str, Any]] = {}
    for gid in order:
        goal = by_id[gid]
        ver = verify_handoff(goal, graph, root, read_bytes=read_bytes)
        if ver["valid"]:
            state = "DONE"
            waiting_on: list[str] = []
        elif ver["state"] == "INVALID_HANDOFF":
            state = "INVALID_HANDOFF"
            waiting_on = []
        else:
            waiting_on = [d for d in goal.get("depends_on", []) if statuses[d]["state"] != "DONE"]
            state = "READY" if not waiting_on else "BLOCKED"
        statuses[gid] = {
            "id": gid,
            "stage": goal["stage"],
            "wave": goal["wave"],
            "parallel_group": goal.get("parallel_group"),
            "title": goal["title"],
            "state": state,
            "depends_on": goal.get("depends_on", []),
            "waiting_on": waiting_on,
            "spec_path": goal["spec_path"],
            "handoff_path": goal["handoff_path"],
            "errors": ver["errors"],
        }

    ready = [gid for gid in order if statuses[gid]["state"] == "READY"]
    done = [gid for gid in order if statuses[gid]["state"] == "DONE"]
    blocked = [gid for gid in order if statuses[gid]["state"] == "BLOCKED"]
    invalid = [gid for gid in order if statuses[gid]["state"] == "INVALID_HANDOFF"]
    return {
        "programme": graph["programme"],
        "spec_version": graph["spec_version"],
        "order": order,
        "goals": statuses,
        "ready_goals": ready,
        "done_goals": done,
        "blocked_goals": blocked,
        "invalid_goals": invalid,
        "all_complete": len(done) == len(order) and not invalid,
    }


def check_scope(
    goal_id: str, changed_paths: list[str], graph: dict[str, Any], root: Path = ROOT
) -> list[str]:
    """Verify every changed path is legally owned by goal_id and touches zero protected files."""
    by_id = {g["id"]: g for g in graph["goals"]}
    if goal_id not in by_id:
        return [f"Unknown goal id: {goal_id!r}"]
    goal = by_id[goal_id]
    protected = all_protected_paths(graph, root)
    shared_index = [norm_rel(p) for p in graph.get("shared_index_paths", [])]
    allowed = [norm_rel(p) for p in goal.get("owned_paths", [])]
    if goal.get("allow_shared_index_edits"):
        allowed.extend(shared_index)

    violations: list[str] = []
    for raw in changed_paths:
        rel = norm_rel(raw)
        if not rel:
            continue
        if path_matches_patterns(rel, protected):
            violations.append(f"PROTECTED_V1_VIOLATION: {rel} (frozen v1.0.0 baseline)")
            continue
        if not path_matches_patterns(rel, allowed):
            if path_matches_patterns(rel, shared_index):
                violations.append(
                    f"SHARED_INDEX_VIOLATION: {rel} (only Wave 3 G11 may edit shared index files)"
                )
            else:
                owner = next(
                    (
                        other["id"]
                        for other in graph["goals"]
                        if other["id"] != goal_id and path_matches_patterns(rel, other.get("owned_paths", []))
                    ),
                    "UNOWNED",
                )
                violations.append(f"OUT_OF_SCOPE_VIOLATION: {rel} (not owned by {goal_id}; owner={owner})")
    return violations


def collect_owned_files(goal: dict[str, Any], root: Path = ROOT) -> list[str]:
    handoff_norm = norm_rel(goal["handoff_path"])
    files: set[str] = set()
    for pat in goal.get("owned_paths", []):
        np = norm_rel(pat)
        target = root / np.rstrip("/")
        if np.endswith("/"):
            if target.is_dir():
                for item in sorted(target.rglob("*")):
                    if item.is_file():
                        rel = norm_rel(str(item.relative_to(root)))
                        if rel != handoff_norm:
                            files.add(rel)
        else:
            if target.is_file() and np != handoff_norm:
                files.add(np)
    return sorted(files)


def current_git_commit(root: Path = ROOT) -> str:
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=False
    )
    return proc.stdout.strip() if proc.returncode == 0 else "UNKNOWN"


def git_changed_paths(root: Path = ROOT, base_ref: str | None = None) -> list[str]:
    if base_ref:
        proc = subprocess.run(
            ["git", "diff", "--name-only", base_ref], cwd=root, capture_output=True, text=True, check=False
        )
        return [norm_rel(line) for line in proc.stdout.splitlines() if line.strip()]
    proc = subprocess.run(
        ["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, check=False
    )
    paths: list[str] = []
    for line in proc.stdout.splitlines():
        if len(line) >= 4:
            entry = line[3:].strip()
            if " -> " in entry:
                entry = entry.split(" -> ", 1)[1].strip()
            paths.append(norm_rel(entry.strip('"')))
    return paths


def write_handoff_receipt(
    goal_id: str,
    summary: str,
    v1_check: str,
    open_questions: list[str],
    graph: dict[str, Any],
    root: Path = ROOT,
) -> Path:
    by_id = {g["id"]: g for g in graph["goals"]}
    if goal_id not in by_id:
        raise ValueError(f"Unknown goal id: {goal_id!r}")
    goal = by_id[goal_id]
    ev_path = root / norm_rel(goal["expected_result_path"])
    if not ev_path.is_file():
        raise FileNotFoundError(f"Expected evidence result not found: {goal['expected_result_path']}")
    ev_data = json.loads(ev_path.read_text(encoding="utf-8"))
    if ev_data.get("status") != goal["expected_status"]:
        raise ValueError(
            f"Evidence result status {ev_data.get('status')!r} != expected {goal['expected_status']!r}"
        )
    dec_path = root / norm_rel(goal["reserved_decision_path"])
    if not dec_path.is_file():
        raise FileNotFoundError(f"Reserved decision file not found: {goal['reserved_decision_path']}")

    owned_files = collect_owned_files(goal, root)
    artifacts = [{"path": rel, "sha256": sha256_file(root / rel)} for rel in owned_files]
    receipt = {
        "schema": HANDOFF_SCHEMA,
        "goal_id": goal_id,
        "stage": goal["stage"],
        "wave": goal["wave"],
        "status": "PASS",
        "completed_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": current_git_commit(root),
        "decision_path": norm_rel(goal["reserved_decision_path"]),
        "evidence_result_path": norm_rel(goal["expected_result_path"]),
        "evidence_result_sha256": sha256_file(ev_path),
        "evidence_status": goal["expected_status"],
        "v1_regression_check": v1_check,
        "owned_artifacts": artifacts,
        "summary": summary,
        "open_questions": open_questions,
    }
    hpath = root / norm_rel(goal["handoff_path"])
    hpath.parent.mkdir(parents=True, exist_ok=True)
    hpath.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n")

    check = verify_handoff(goal, graph, root)
    if not check["valid"]:
        hpath.unlink(missing_ok=True)
        raise ValueError(f"Written handoff failed self-verification: {check['errors']}")
    return hpath


def render_goal_prompt(goal: dict[str, Any], graph: dict[str, Any]) -> str:
    owned_lines = "\n".join(f"  - `{p}`" for p in goal["owned_paths"])
    cmd_lines = "\n".join(f"  - `{c}`" for c in goal["verification_commands"])
    deps = ", ".join(goal["depends_on"]) if goal["depends_on"] else "None (Wave 1 — ready immediately)"
    shared_rule = (
        "Authorized to perform the single Wave 3 rollup into `docs/state.md`, `docs/goals.md`, "
        "`docs/backlog.md`, `docs/research-ledger.md` (keeping H1–H4 table intact for Atlas), and `evidence/README.md`."
        if goal.get("allow_shared_index_edits")
        else "DO NOT edit shared index files (`docs/state.md`, `docs/goals.md`, `docs/backlog.md`, "
        "`docs/research-ledger.md`, `evidence/README.md`, or `docs/research/source-lock.json`) — "
        "this guarantees zero merge conflicts with sibling sessions."
    )
    return (
        f"Execute research programme goal **{goal['id']} ({goal['stage']}, Wave {goal['wave']})**: {goal['title']}.\n\n"
        f"1. Read `{goal['spec_path']}` and `docs/programme/goal-graph.json` in full before editing anything.\n"
        f"2. Confirm prerequisites (`{deps}`) via `.venv\\Scripts\\python.exe tools\\programme_goals.py status`.\n"
        f"3. Work STRICTLY within your owned paths (never alter frozen `v1.0.0` / `src/` / 20 locked physical inputs):\n"
        f"{owned_lines}\n"
        f"4. Shared-file rule: {shared_rule}\n"
        f"5. Run all required verification gates and negative controls:\n"
        f"{cmd_lines}\n"
        f"6. Emit your cryptographically verified handoff receipt:\n"
        f"   `.venv\\Scripts\\python.exe tools\\programme_goals.py write-handoff {goal['id']} "
        f"--v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary \"<verified summary>\"`\n"
        f"7. Run `.venv\\Scripts\\python.exe tools\\programme_goals.py next` and report which downstream goal(s) are now unlocked.\n"
    )


def render_chain_prompt(graph: dict[str, Any]) -> str:
    order = " -> ".join(topological_order(graph["goals"]))
    return (
        f"Execute the chained **Programmability Research Programme v0.2** ({order}) autonomously from start to finish.\n\n"
        "Loop rule (repeat until `tools/programme_goals.py next` reports `ALL_GOALS_COMPLETE` or a genuine blocker occurs):\n"
        "1. Run `.venv\\Scripts\\python.exe tools\\programme_goals.py next --json` and pick the first `READY` goal.\n"
        "2. Read its frozen acceptance contract (`spec_path` in `docs/programme/goal-graph.json`) in full.\n"
        "3. Implement every required deliverable and mandatory negative control strictly inside that goal's `owned_paths`.\n"
        "4. Never alter frozen `v1.0.0` silicon inputs (`src/`, `info.yaml`, `tools/production-profile.json`, `evidence/E0045`–`E0083`, `docs/research/source-lock.json`).\n"
        "5. Run all verification commands in the spec, including `.venv\\Scripts\\python.exe tools\\verify_v1_release.py` and `check-scope <GOAL_ID>`.\n"
        "6. Write the verified handoff receipt via `.venv\\Scripts\\python.exe tools\\programme_goals.py write-handoff <GOAL_ID> --v1-check PASS_V1_RELEASE_READINESS_AUDIT --summary \"...\"`.\n"
        "7. Commit the cohesive verified goal cleanly, then immediately re-run `programme_goals.py next` and continue to the next unlocked goal.\n"
        "8. Stop only when all five goals (`G7`–`G11`) show `DONE` and `verify_research_programme.py` + `verify_v1_release.py` pass, or if an unresolvable falsification/blocker occurs (record it honestly rather than forging a pass).\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", type=Path, default=DEFAULT_GRAPH_PATH, help="Path to goal-graph.json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("validate", help="Validate DAG acyclicity, disjoint ownership, and v1.0.0 protection")

    p_status = sub.add_parser("status", help="Show verified status of all goals and waves")
    p_status.add_argument("--json", action="store_true", help="Emit JSON output")

    p_next = sub.add_parser("next", help="Print currently unlocked READY goals")
    p_next.add_argument("--json", action="store_true", help="Emit JSON output")

    p_prompt = sub.add_parser("prompt", help="Print a self-contained session prompt for a goal or full chain")
    p_prompt.add_argument("goal_id", nargs="?", help="Goal ID (G7..G11)")
    p_prompt.add_argument("--chain", action="store_true", help="Emit chained autonomous master prompt")

    p_scope = sub.add_parser("check-scope", help="Check modified files against a goal's disjoint owned_paths")
    p_scope.add_argument("goal_id", help="Goal ID (G7..G11)")
    p_scope.add_argument("--base", help="Git ref to diff against instead of working-tree status")
    p_scope.add_argument("paths", nargs="*", help="Explicit file paths to check")

    p_wh = sub.add_parser("write-handoff", help="Compute SHA-256 digests and write a verified handoff receipt")
    p_wh.add_argument("goal_id", help="Goal ID (G7..G11)")
    p_wh.add_argument("--summary", required=True, help="One-line verified outcome summary")
    p_wh.add_argument("--v1-check", required=True, help="Recorded status from tools/verify_v1_release.py")
    p_wh.add_argument("--open-question", action="append", default=[], help="Optional open question (repeatable)")

    args = parser.parse_args(argv)
    graph = load_graph(args.graph)

    if args.cmd == "validate":
        errors = validate_graph(graph, ROOT)
        if errors:
            for err in errors:
                print(f"FAIL: {err}")
            return 1
        order = topological_order(graph["goals"])
        wave1 = [g["id"] for g in graph["goals"] if g["wave"] == 1]
        print(
            f"PASS_PROGRAMME_GRAPH_VALID: {len(order)} goals ({' -> '.join(order)}), "
            f"Wave 1 parallel={wave1}, 0 overlaps, {len(all_protected_paths(graph, ROOT))} protected v1.0.0 paths"
        )
        return 0

    if args.cmd == "status":
        errors = validate_graph(graph, ROOT)
        if errors:
            for err in errors:
                print(f"GRAPH_ERROR: {err}", file=sys.stderr)
            return 1
        ev = evaluate_programme(graph, ROOT)
        if args.json:
            print(json.dumps(ev, indent=2))
        else:
            print(f"{ev['programme']} ({ev['spec_version']})")
            for gid in ev["order"]:
                info = ev["goals"][gid]
                deps = ",".join(info["depends_on"]) or "-"
                mode = info["parallel_group"] or "chained"
                extra = ""
                if info["waiting_on"]:
                    extra = f" (waiting on {', '.join(info['waiting_on'])})"
                elif info["errors"]:
                    extra = f" (errors: {'; '.join(info['errors'])})"
                print(
                    f"  {gid:4s} | Wave {info['wave']} ({mode:7s}) | {info['state']:15s} | deps={deps:10s} | {info['title']}{extra}"
                )
            if ev["all_complete"]:
                print("ALL_GOALS_COMPLETE")
            else:
                print(f"READY_NOW: {', '.join(ev['ready_goals']) or 'NONE'}")
        return 1 if ev["invalid_goals"] else 0

    if args.cmd == "next":
        ev = evaluate_programme(graph, ROOT)
        payload = {
            "all_complete": ev["all_complete"],
            "ready_goals": ev["ready_goals"],
            "parallel_executable": len(ev["ready_goals"]) > 1,
            "invalid_goals": ev["invalid_goals"],
            "specs": {gid: ev["goals"][gid]["spec_path"] for gid in ev["ready_goals"]},
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            if ev["all_complete"]:
                print("ALL_GOALS_COMPLETE")
            elif ev["ready_goals"]:
                mode = "PARALLEL_WAVE" if len(ev["ready_goals"]) > 1 else "CHAINED_NEXT"
                print(f"{mode}: {' '.join(ev['ready_goals'])}")
            else:
                print("NO_READY_GOALS")
        return 1 if ev["invalid_goals"] else 0

    if args.cmd == "prompt":
        if args.chain:
            print(render_chain_prompt(graph))
            return 0
        if not args.goal_id:
            print("Specify a GOAL_ID (G7..G11) or --chain", file=sys.stderr)
            return 2
        by_id = {g["id"]: g for g in graph["goals"]}
        if args.goal_id not in by_id:
            print(f"Unknown goal id: {args.goal_id}", file=sys.stderr)
            return 2
        print(render_goal_prompt(by_id[args.goal_id], graph))
        return 0

    if args.cmd == "check-scope":
        paths = [norm_rel(p) for p in args.paths] if args.paths else git_changed_paths(ROOT, args.base)
        violations = check_scope(args.goal_id, paths, graph, ROOT)
        if violations:
            for v in violations:
                print(f"FAIL: {v}")
            return 1
        print(f"PASS_SCOPE_CLEAN: {args.goal_id} ({len(paths)} checked path(s), 0 violations)")
        return 0

    if args.cmd == "write-handoff":
        try:
            hpath = write_handoff_receipt(
                args.goal_id, args.summary, args.v1_check, args.open_question, graph, ROOT
            )
        except Exception as exc:
            print(f"FAIL: {exc}", file=sys.stderr)
            return 1
        print(f"PASS_HANDOFF_WRITTEN: {norm_rel(str(hpath.relative_to(ROOT)))}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
