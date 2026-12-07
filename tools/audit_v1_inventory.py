# SPDX-License-Identifier: Apache-2.0
"""Audits the versioned v1.0.0 capability inventory and historical release immutability (G7 / E0084).

Standard library + existing repository modules only (no external packages required).
Validates:
  1. Schema and R1/R4 taxonomy invariants of docs/research/v1-capability-inventory.json
  2. Git tag immutability (v0.1.0, v0.1.1, v1.0.0 tag objects and commits)
  3. All 20 locked physical production inputs via tools/production_sram.py
  4. Cryptographic SHA-256 digests and statuses of all referenced E0045-E0083 evidence manifests
     and release/governance documents (plus parity with E0083's 16 headline records)
  5. Live re-assembly/re-compilation of every .asm and event-program-v1 .json workload
     confirming word_count <= 128, rtl_delta_lines == 0, exact binary_sha256, and zero double-counting
  6. Strict R4 provenance boundaries (FABRICATED_SILICON, flight qualification, radiation tolerance,
     field accuracy, and owner teach-back G6 must remain NOT_EVALUATED)
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.assembler import CAPACITY, assemble  # noqa: E402
from tools.event_program import compile_program  # noqa: E402
from tools.production_sram import verify as verify_production  # noqa: E402

SCHEMA = "v1-capability-inventory-v1"
PASS_STATUS = "PASS_G7_V1_CAPABILITY_INVENTORY"
FAIL_STATUS = "FAIL_G7_V1_CAPABILITY_INVENTORY"
DEFAULT_INVENTORY_PATH = ROOT / "docs/research/v1-capability-inventory.json"
DEFAULT_EVIDENCE_DIR = ROOT / "evidence/E0084-v1-capability-inventory"

R1_LABELS = (
    "REPRESENTABLE_ON_V1",
    "REPRESENTABLE_WITH_HOST_ADAPTER",
    "UNSUPPORTED_BY_V1_ISA",
    "INCONCLUSIVE",
)
R4_STATUSES = (
    "PASS",
    "FAIL",
    "BLOCKED",
    "NOT_EVALUATED",
    "NOT_APPLICABLE",
)
R4_PROVENANCE_TIERS = (
    "MODEL_SIMULATION",
    "POST_ROUTE_SIGNOFF",
    "FPGA_SURROGATE",
    "FABRICATED_SILICON",
    "OFFLINE_SYNTHETIC_FIXTURE",
    "UPSTREAM_OTHER_TECH",
)
MANDATORY_UNVERIFIED_BOUNDARIES = (
    "fabricated_silicon",
    "flight_qualification",
    "radiation_tolerance",
    "field_accuracy",
    "owner_teachback_g6",
)
REQUIRED_UNSUPPORTED_WORKLOAD_IDS = (
    "W15_10BASET_ETHERNET_UNDER_100MHZ",
    "W16_DYNAMIC_BIT_STUFFING_AND_CRC",
    "W17_CONTINUOUS_AUTONOMOUS_REARMING_AND_STREAMING",
    "W18_MONOTONIC_UTC_WALL_CLOCK_TIMESTAMPING",
    "W19_FITS_HEADER_PARSING_AND_HOST_ANALYTICS",
    "W20_DYNAMIC_TX0_SPI_TARGET_ABORT_WITHOUT_COUNCIL_2B11",
)
REQUIRED_EVENT_PROFILES = ("detector", "feed_fixture")


def sha256_file(path: Path) -> str:
    """Return canonical LF SHA-256 so Windows CRLF worktrees and Linux LF checkouts agree."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def sha256_eol_variants(path: Path) -> tuple[str, str]:
    lf = path.read_bytes().replace(b"\r\n", b"\n")
    crlf = lf.replace(b"\n", b"\r\n")
    return hashlib.sha256(lf).hexdigest(), hashlib.sha256(crlf).hexdigest()


def is_exact_int(value: Any) -> bool:
    return type(value) is int


def resolve_repo_file(root: Path, rel_path: str) -> Path | None:
    if not isinstance(rel_path, str) or not rel_path or "\\" in rel_path:
        return None
    posix = PurePosixPath(rel_path)
    if posix.is_absolute() or ".." in posix.parts:
        return None
    full = (root / posix).resolve()
    try:
        full.relative_to(root.resolve())
    except ValueError:
        return None
    return full if full.is_file() else None


def git_rev_parse(root: Path, ref: str) -> str | None:
    proc = subprocess.run(
        ["git", "rev-parse", "--verify", ref],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else None


def load_inventory(path: Path = DEFAULT_INVENTORY_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def audit_inventory(
    inventory: dict[str, Any],
    root: Path = ROOT,
    *,
    check_git: bool = True,
    check_production: bool = True,
    reassemble_programs: bool = True,
) -> dict[str, Any]:
    """Run the full schema, R1/R4, program-assembly, and immutability audit."""
    root = Path(root).resolve()
    errors: list[str] = []

    if not isinstance(inventory, dict):
        return {"status": FAIL_STATUS, "errors": ["Inventory root must be a JSON object"]}

    if inventory.get("schema") != SCHEMA:
        errors.append(f"Unexpected schema: {inventory.get('schema')!r} != {SCHEMA!r}")

    vocab = inventory.get("taxonomy_vocabularies", {})
    if tuple(vocab.get("r1_classification_labels", ())) != R1_LABELS:
        errors.append("taxonomy_vocabularies.r1_classification_labels mismatch")
    if tuple(vocab.get("r4_execution_statuses", ())) != R4_STATUSES:
        errors.append("taxonomy_vocabularies.r4_execution_statuses mismatch")
    if tuple(vocab.get("r4_provenance_tiers", ())) != R4_PROVENANCE_TIERS:
        errors.append("taxonomy_vocabularies.r4_provenance_tiers mismatch")

    baseline = inventory.get("baseline_release", {})
    if not isinstance(baseline, dict):
        errors.append("Missing baseline_release object")
        baseline = {}

    if baseline.get("capacity_words") != CAPACITY:
        errors.append(f"baseline_release.capacity_words must be {CAPACITY}, got {baseline.get('capacity_words')!r}")
    if baseline.get("runtime_interface_id") != "0x22":
        errors.append(f"baseline_release.runtime_interface_id must be '0x22', got {baseline.get('runtime_interface_id')!r}")

    # 1. Git tag immutability checks
    git_summary: dict[str, Any] = {}
    if check_git:
        release_tags = baseline.get("release_tags", {})
        if not isinstance(release_tags, dict) or not {"v0.1.0", "v0.1.1", "v1.0.0"} <= set(release_tags):
            errors.append("baseline_release.release_tags must pin v0.1.0, v0.1.1, and v1.0.0")
        else:
            for tag_name, tag_meta in sorted(release_tags.items()):
                actual_obj = git_rev_parse(root, tag_name)
                actual_commit = git_rev_parse(root, f"{tag_name}^{{commit}}")
                expected_obj = tag_meta.get("tag_object_sha")
                expected_commit = tag_meta.get("tag_commit_sha")
                if actual_obj != expected_obj:
                    errors.append(
                        f"Git tag {tag_name} rev-parse mismatch: recorded {expected_obj!r}, actual {actual_obj!r}"
                    )
                if actual_commit != expected_commit:
                    errors.append(
                        f"Git tag {tag_name} commit mismatch: recorded {expected_commit!r}, actual {actual_commit!r}"
                    )
                notes_path = tag_meta.get("release_notes_path", "")
                notes_file = resolve_repo_file(root, notes_path)
                if notes_file is None:
                    errors.append(f"Missing release notes for {tag_name}: {notes_path!r}")
                elif sha256_file(notes_file) != tag_meta.get("release_notes_sha256"):
                    errors.append(f"Release notes SHA-256 mismatch for {tag_name}: {notes_path}")
                git_summary[tag_name] = {
                    "tag_object_sha": actual_obj,
                    "tag_commit_sha": actual_commit,
                    "verified": actual_obj == expected_obj and actual_commit == expected_commit,
                }
        if baseline.get("tag") != "v1.0.0":
            errors.append(f"baseline_release.tag must be 'v1.0.0', got {baseline.get('tag')!r}")
        v1_actual_obj = git_rev_parse(root, "v1.0.0")
        v1_actual_commit = git_rev_parse(root, "v1.0.0^{commit}")
        if v1_actual_obj != baseline.get("tag_object_sha"):
            errors.append(
                f"baseline_release.tag_object_sha mismatch: recorded {baseline.get('tag_object_sha')!r}, actual {v1_actual_obj!r}"
            )
        if v1_actual_commit != baseline.get("tag_commit_sha"):
            errors.append(
                f"baseline_release.tag_commit_sha mismatch: recorded {baseline.get('tag_commit_sha')!r}, actual {v1_actual_commit!r}"
            )

    # 2. Production SRAM 20-file lock check
    production_summary: dict[str, Any] = {}
    if check_production:
        try:
            prod = verify_production(root)
        except Exception as exc:
            errors.append(f"production_sram.verify failed: {exc}")
        else:
            if prod.get("status") != "PASS_PRODUCTION_MATCHES_QUALIFIED_SRAM":
                errors.append(f"Unexpected production_sram status: {prod.get('status')!r}")
            locked = baseline.get("locked_physical_inputs")
            if not isinstance(locked, dict) or len(locked) != 20:
                errors.append(
                    f"baseline_release.locked_physical_inputs must contain 20 files, got {len(locked) if isinstance(locked, dict) else 'non-dict'}"
                )
            elif locked != prod["files_sha256"]:
                errors.append("baseline_release.locked_physical_inputs differs from tools/production-profile.json")
            for key, prod_key in (
                ("profile", "profile"),
                ("qualified_run_id", "qualified_run_id"),
                ("qualified_netlist_sha256", "qualified_netlist_sha256"),
                ("profile_sha256", "profile_sha256"),
                ("metadata_sha256", "metadata_sha256"),
                ("g2_qualification_commit", "qualified_source_commit"),
            ):
                if baseline.get(key) != prod.get(prod_key):
                    errors.append(
                        f"baseline_release.{key} ({baseline.get(key)!r}) differs from production_sram.{prod_key} ({prod.get(prod_key)!r})"
                    )
            production_summary = {
                "status": prod["status"],
                "profile": prod["profile"],
                "qualified_run_id": prod["qualified_run_id"],
                "qualified_netlist_sha256": prod["qualified_netlist_sha256"],
                "locked_physical_input_count": len(prod["files_sha256"]),
                "profile_sha256": prod["profile_sha256"],
                "metadata_sha256": prod["metadata_sha256"],
            }

    # 3. Evidence manifests & release artifacts cryptographic immutability checks
    evidence_manifests = inventory.get("evidence_manifests", {})
    manifest_results: dict[str, Any] = {}
    if not isinstance(evidence_manifests, dict) or not evidence_manifests:
        errors.append("evidence_manifests must be a non-empty mapping")
        evidence_manifests = {}
    else:
        for eid, entry in sorted(evidence_manifests.items()):
            if not isinstance(entry, dict):
                errors.append(f"Malformed evidence_manifests entry for {eid}")
                continue
            rel = entry.get("path", "")
            expected_sha = entry.get("sha256")
            expected_status = entry.get("expected_status")
            tier = entry.get("provenance_tier")
            if tier not in R4_PROVENANCE_TIERS:
                errors.append(f"Manifest {eid} has invalid provenance_tier: {tier!r}")
            full = resolve_repo_file(root, rel)
            if full is None:
                errors.append(f"Missing evidence manifest file for {eid}: {rel!r}")
                continue
            actual_sha = sha256_file(full)
            if actual_sha != expected_sha:
                errors.append(
                    f"Manifest SHA-256 mismatch for {eid} ({rel}): recorded {expected_sha!r}, actual {actual_sha!r}"
                )
            observed_status = None
            if rel.endswith(".json"):
                try:
                    parsed = json.loads(full.read_text(encoding="utf-8"))
                    if isinstance(parsed, dict):
                        observed_status = parsed.get("status")
                except Exception as exc:
                    errors.append(f"Failed to parse JSON manifest {eid} ({rel}): {exc}")
            if expected_status is not None and observed_status != expected_status:
                errors.append(
                    f"Manifest status mismatch for {eid} ({rel}): expected {expected_status!r}, got {observed_status!r}"
                )
            manifest_results[eid] = {
                "path": rel,
                "sha256": actual_sha,
                "status": observed_status,
                "provenance_tier": tier,
            }

    # Cross-check E0083 internal 16-manifest table against disk and inventory
    e83_entry = evidence_manifests.get("E0083")
    e83_parity_count = 0
    if isinstance(e83_entry, dict):
        e83_file = resolve_repo_file(root, e83_entry.get("path", ""))
        if e83_file is not None:
            e83_data = json.loads(e83_file.read_text(encoding="utf-8"))
            if e83_data.get("status") != "PASS_V1_RELEASE_READINESS_AUDIT":
                errors.append(
                    f"E0083 status is {e83_data.get('status')!r}, expected 'PASS_V1_RELEASE_READINESS_AUDIT'"
                )
            ev_audit = e83_data.get("evidence_and_studio_audit", {})
            if not ev_audit.get("ok"):
                errors.append("E0083 evidence_and_studio_audit.ok is not True")
            for rec_id, rec in sorted(ev_audit.get("records", {}).items()):
                rec_path = rec.get("path", "")
                rec_sha = rec.get("sha256")
                rec_file = resolve_repo_file(root, rec_path)
                if rec_file is None:
                    errors.append(f"E0083 referenced evidence missing on disk: {rec_id} ({rec_path})")
                    continue
                lf_sha, crlf_sha = sha256_eol_variants(rec_file)
                if rec_sha not in (lf_sha, crlf_sha):
                    errors.append(f"E0083 referenced evidence tampered on disk: {rec_id} ({rec_path})")
                inv_rec = evidence_manifests.get(rec_id)
                if (
                    not isinstance(inv_rec, dict)
                    or inv_rec.get("path") != rec_path
                    or inv_rec.get("sha256") != lf_sha
                ):
                    errors.append(f"Inventory manifest {rec_id} does not match E0083 record ({rec_path})")
                else:
                    e83_parity_count += 1
    else:
        errors.append("evidence_manifests must include E0083")

    release_artifacts = inventory.get("release_artifacts", {})
    release_artifact_results: dict[str, Any] = {}
    if not isinstance(release_artifacts, dict) or not release_artifacts:
        errors.append("release_artifacts must be a non-empty mapping")
    else:
        for key, item in sorted(release_artifacts.items()):
            rel = item.get("path", "") if isinstance(item, dict) else ""
            expected_sha = item.get("sha256") if isinstance(item, dict) else None
            full = resolve_repo_file(root, rel)
            if full is None:
                errors.append(f"Missing release artifact {key}: {rel!r}")
                continue
            actual_sha = sha256_file(full)
            if actual_sha != expected_sha:
                errors.append(
                    f"Release artifact SHA-256 mismatch for {key} ({rel}): recorded {expected_sha!r}, actual {actual_sha!r}"
                )
            release_artifact_results[key] = {"path": rel, "sha256": actual_sha}

    # 4. R1 workload taxonomy, program re-assembly, and anti-double-counting checks
    workloads = inventory.get("workloads", [])
    seen_workload_ids: set[str] = set()
    seen_family_indices: list[int] = []
    seen_representable_sources: dict[str, str] = {}
    seen_event_profiles: set[str] = set()
    r1_counts: dict[str, int] = {label: 0 for label in R1_LABELS}
    assembled_programs_verified = 0

    if not isinstance(workloads, list) or not workloads:
        errors.append("workloads must be a non-empty list")
        workloads = []

    for w in workloads:
        if not isinstance(w, dict):
            errors.append("Encountered non-object entry in workloads")
            continue
        wid = w.get("workload_id", "")
        if not isinstance(wid, str) or not wid:
            errors.append("Workload entry missing workload_id")
            continue
        if wid in seen_workload_ids:
            errors.append(f"Duplicate workload_id: {wid}")
        seen_workload_ids.add(wid)

        label = w.get("r1_label")
        if label not in R1_LABELS:
            errors.append(f"{wid}: invalid r1_label {label!r}")
        else:
            r1_counts[label] += 1

        status = w.get("execution_status")
        tier = w.get("provenance_tier")
        if status not in R4_STATUSES:
            errors.append(f"{wid}: invalid execution_status {status!r}")
        if tier not in R4_PROVENANCE_TIERS:
            errors.append(f"{wid}: invalid provenance_tier {tier!r}")
        if tier == "FABRICATED_SILICON" and status != "NOT_EVALUATED":
            errors.append(f"{wid}: FABRICATED_SILICON cannot have execution_status {status!r} (must be NOT_EVALUATED)")

        for ap in w.get("additional_provenance", []):
            if not isinstance(ap, dict):
                errors.append(f"{wid}: malformed additional_provenance entry")
                continue
            ap_tier = ap.get("provenance_tier")
            ap_status = ap.get("execution_status")
            if ap_tier not in R4_PROVENANCE_TIERS:
                errors.append(f"{wid}: invalid additional_provenance tier {ap_tier!r}")
            if ap_status not in R4_STATUSES:
                errors.append(f"{wid}: invalid additional_provenance status {ap_status!r}")
            if ap_tier == "FABRICATED_SILICON" and ap_status != "NOT_EVALUATED":
                errors.append(
                    f"{wid}: additional_provenance FABRICATED_SILICON cannot have status {ap_status!r} (must be NOT_EVALUATED)"
                )
            for eid in ap.get("evidence_ids", []):
                if eid not in evidence_manifests:
                    errors.append(f"{wid}: additional_provenance references unknown evidence ID {eid!r}")
                else:
                    if resolve_repo_file(root, evidence_manifests[eid].get("path", "")) is None:
                        errors.append(f"{wid}: additional_provenance evidence file missing for {eid!r}")

        ev_ids = w.get("evidence_ids", [])
        if not isinstance(ev_ids, list):
            errors.append(f"{wid}: evidence_ids must be a list")
            ev_ids = []
        for eid in ev_ids:
            if eid not in evidence_manifests:
                errors.append(f"{wid}: references unknown evidence ID {eid!r}")
            else:
                if resolve_repo_file(root, evidence_manifests[eid].get("path", "")) is None:
                    errors.append(f"{wid}: evidence file missing on disk for {eid!r}")

        if w.get("qualified_v1_family"):
            fidx = w.get("family_index")
            if not is_exact_int(fidx) or not 1 <= fidx <= 12:
                errors.append(f"{wid}: qualified_v1_family requires integer family_index in 1..12, got {fidx!r}")
            else:
                seen_family_indices.append(fidx)
            if label not in ("REPRESENTABLE_ON_V1", "REPRESENTABLE_WITH_HOST_ADAPTER"):
                errors.append(f"{wid}: qualified_v1_family must be REPRESENTABLE_ON_V1 or REPRESENTABLE_WITH_HOST_ADAPTER")

        if label in ("REPRESENTABLE_ON_V1", "REPRESENTABLE_WITH_HOST_ADAPTER"):
            if w.get("rtl_delta_lines") != 0:
                errors.append(f"{wid}: {label} requires rtl_delta_lines == 0, got {w.get('rtl_delta_lines')!r}")
            max_wc = w.get("max_word_count")
            if not is_exact_int(max_wc) or not 1 <= max_wc <= CAPACITY:
                errors.append(f"{wid}: {label} requires integer max_word_count in 1..{CAPACITY}, got {max_wc!r}")
            if not ev_ids:
                errors.append(f"{wid}: {label} requires at least one evidence ID in evidence_ids")
            if label == "REPRESENTABLE_WITH_HOST_ADAPTER" and not w.get("host_adapter_dependency"):
                errors.append(f"{wid}: REPRESENTABLE_WITH_HOST_ADAPTER requires non-empty host_adapter_dependency")

            progs = w.get("programs", [])
            if not isinstance(progs, list) or not progs:
                errors.append(f"{wid}: {label} requires at least one program entry")
                progs = []
            max_observed_prog_words = 0
            for prog in progs:
                if not isinstance(prog, dict):
                    errors.append(f"{wid}: malformed program entry")
                    continue
                wc = prog.get("word_count")
                if not is_exact_int(wc) or not 1 <= wc <= CAPACITY:
                    errors.append(f"{wid}/{prog.get('name')}: word_count must be integer in 1..{CAPACITY}, got {wc!r}")
                else:
                    max_observed_prog_words = max(max_observed_prog_words, wc)
                    if is_exact_int(max_wc) and wc > max_wc:
                        errors.append(f"{wid}/{prog.get('name')}: word_count {wc} exceeds workload max_word_count {max_wc}")
                src_rel = prog.get("source_path", "")
                if src_rel in seen_representable_sources:
                    errors.append(
                        f"{wid}: duplicate source_path {src_rel!r} already counted in {seen_representable_sources[src_rel]} (double-counting forbidden)"
                    )
                else:
                    seen_representable_sources[src_rel] = wid
                src_file = resolve_repo_file(root, src_rel)
                if src_file is None:
                    errors.append(f"{wid}/{prog.get('name')}: missing program source_path {src_rel!r}")
                    continue
                fmt = prog.get("format")
                if fmt == "event_program_json":
                    seen_event_profiles.add(str(prog.get("name", "")))
                if reassemble_programs:
                    try:
                        if fmt == "od128_asm":
                            img = assemble(src_file.read_text(encoding="utf-8"))
                            actual_wc = len(img["words"])
                            actual_bin_sha = img["binary_sha256"]
                            actual_sched = img["schedule"]["status"]
                            if actual_wc != wc:
                                errors.append(
                                    f"{wid}/{prog.get('name')}: assembled word_count {actual_wc} != recorded {wc}"
                                )
                            if actual_wc > CAPACITY:
                                errors.append(f"{wid}/{prog.get('name')}: assembled word_count {actual_wc} > {CAPACITY}")
                            if actual_bin_sha != prog.get("binary_sha256"):
                                errors.append(
                                    f"{wid}/{prog.get('name')}: assembled binary_sha256 {actual_bin_sha} != recorded {prog.get('binary_sha256')}"
                                )
                            if prog.get("schedule_status") and actual_sched != prog.get("schedule_status"):
                                errors.append(
                                    f"{wid}/{prog.get('name')}: schedule_status {actual_sched!r} != recorded {prog.get('schedule_status')!r}"
                                )
                            assembled_programs_verified += 1
                        elif fmt == "event_program_json":
                            _, img, cost = compile_program(json.loads(src_file.read_text(encoding="utf-8")))
                            actual_wc = cost["words"]
                            actual_bin_sha = cost["binary_sha256"]
                            if actual_wc != wc:
                                errors.append(
                                    f"{wid}/{prog.get('name')}: compiled event word_count {actual_wc} != recorded {wc}"
                                )
                            if actual_wc > CAPACITY:
                                errors.append(f"{wid}/{prog.get('name')}: compiled event word_count {actual_wc} > {CAPACITY}")
                            if actual_bin_sha != prog.get("binary_sha256"):
                                errors.append(
                                    f"{wid}/{prog.get('name')}: compiled event binary_sha256 {actual_bin_sha} != recorded {prog.get('binary_sha256')}"
                                )
                            if (
                                prog.get("max_accepted_edges_to_halt") is not None
                                and cost["max_accepted_edges_to_halt"] != prog.get("max_accepted_edges_to_halt")
                            ):
                                errors.append(
                                    f"{wid}/{prog.get('name')}: max_accepted_edges_to_halt {cost['max_accepted_edges_to_halt']} != recorded {prog.get('max_accepted_edges_to_halt')}"
                                )
                            assembled_programs_verified += 1
                        else:
                            errors.append(f"{wid}/{prog.get('name')}: unsupported program format {fmt!r}")
                    except Exception as exc:
                        errors.append(f"{wid}/{prog.get('name')}: failed to assemble/compile {src_rel}: {exc}")
            if is_exact_int(max_wc) and max_observed_prog_words != max_wc:
                errors.append(
                    f"{wid}: workload max_word_count ({max_wc}) != max program word_count ({max_observed_prog_words})"
                )

    if sorted(seen_family_indices) != list(range(1, 13)):
        errors.append(
            f"Expected exactly 12 unique qualified_v1_family indices 1..12, got {sorted(seen_family_indices)}"
        )
    missing_profiles = sorted(set(REQUIRED_EVENT_PROFILES) - seen_event_profiles)
    if missing_profiles:
        errors.append(f"Missing required E0070 event profiles: {missing_profiles}")
    for req_wid in REQUIRED_UNSUPPORTED_WORKLOAD_IDS:
        match = next((w for w in workloads if isinstance(w, dict) and w.get("workload_id") == req_wid), None)
        if match is None:
            errors.append(f"Missing required unsupported workload class: {req_wid}")
        elif match.get("r1_label") != "UNSUPPORTED_BY_V1_ISA":
            errors.append(f"{req_wid} must be classified as UNSUPPORTED_BY_V1_ISA, got {match.get('r1_label')!r}")

    # 5. R4 verification claims and mandatory NOT_EVALUATED boundaries
    claims = inventory.get("verification_and_signoff_claims", [])
    seen_claim_ids: set[str] = set()
    seen_boundaries: dict[str, str] = {}
    provenance_counts: dict[str, int] = {tier: 0 for tier in R4_PROVENANCE_TIERS}
    if not isinstance(claims, list) or not claims:
        errors.append("verification_and_signoff_claims must be a non-empty list")
        claims = []

    for claim in claims:
        if not isinstance(claim, dict):
            errors.append("Encountered non-object claim in verification_and_signoff_claims")
            continue
        cid = claim.get("claim_id", "")
        if not isinstance(cid, str) or not cid:
            errors.append("Claim missing claim_id")
            continue
        if cid in seen_claim_ids:
            errors.append(f"Duplicate claim_id: {cid}")
        seen_claim_ids.add(cid)

        cstatus = claim.get("execution_status")
        ctier = claim.get("provenance_tier")
        if cstatus not in R4_STATUSES:
            errors.append(f"{cid}: invalid execution_status {cstatus!r}")
        if ctier not in R4_PROVENANCE_TIERS:
            errors.append(f"{cid}: invalid provenance_tier {ctier!r}")
        else:
            provenance_counts[ctier] += 1

        if ctier == "FABRICATED_SILICON" and cstatus != "NOT_EVALUATED":
            errors.append(
                f"{cid}: FABRICATED_SILICON claim cannot be promoted to {cstatus!r} (must remain NOT_EVALUATED)"
            )

        boundary = claim.get("mandatory_unverified_boundary")
        if boundary is not None:
            if boundary in seen_boundaries:
                errors.append(f"Duplicate mandatory_unverified_boundary: {boundary}")
            seen_boundaries[boundary] = str(cstatus)
            if cstatus != "NOT_EVALUATED":
                errors.append(
                    f"{cid}: mandatory unverified boundary {boundary!r} must be NOT_EVALUATED, got {cstatus!r}"
                )

        for eid in claim.get("evidence_ids", []):
            if eid not in evidence_manifests:
                errors.append(f"{cid}: references unknown evidence ID {eid!r}")
            elif resolve_repo_file(root, evidence_manifests[eid].get("path", "")) is None:
                errors.append(f"{cid}: evidence file missing on disk for {eid!r}")

        t_art = claim.get("tracking_artifact")
        if t_art is not None and resolve_repo_file(root, t_art) is None:
            errors.append(f"{cid}: missing tracking_artifact on disk: {t_art!r}")

    for req_b in MANDATORY_UNVERIFIED_BOUNDARIES:
        if req_b not in seen_boundaries:
            errors.append(f"Missing mandatory NOT_EVALUATED boundary claim: {req_b!r}")

    # Cross-check docs/learning/progress.json to ensure G6 teach-back boundary agrees with disk
    progress_file = resolve_repo_file(root, "docs/learning/progress.json")
    g6_fluency_status = None
    if progress_file is None:
        errors.append("Missing docs/learning/progress.json")
    else:
        prog_data = json.loads(progress_file.read_text(encoding="utf-8"))
        m0 = next((m for m in prog_data.get("milestones", []) if m.get("id") == "M0"), None)
        g6_fluency_status = m0.get("fluency_gate", {}).get("status") if isinstance(m0, dict) else None
        if g6_fluency_status != "PENDING":
            errors.append(f"Expected M0 fluency_gate.status == 'PENDING', got {g6_fluency_status!r}")

    ok = len(errors) == 0
    return {
        "schema": "g7-v1-capability-inventory-audit-v1",
        "status": PASS_STATUS if ok else FAIL_STATUS,
        "inventory_schema": inventory.get("schema"),
        "baseline_tag": baseline.get("tag"),
        "baseline_tag_object_sha": baseline.get("tag_object_sha"),
        "baseline_tag_commit_sha": baseline.get("tag_commit_sha"),
        "silicon_commit": baseline.get("silicon_commit"),
        "runtime_interface_id": baseline.get("runtime_interface_id"),
        "git_tags_verified": git_summary,
        "production_lock": production_summary,
        "workload_summary": {
            "total_workloads": len(workloads),
            "qualified_v1_families": len(seen_family_indices),
            "event_profiles_verified": sorted(seen_event_profiles),
            "r1_counts": r1_counts,
            "assembled_programs_verified": assembled_programs_verified,
            "max_program_words_used": max(
                (w["max_word_count"] for w in workloads if isinstance(w, dict) and is_exact_int(w.get("max_word_count"))),
                default=0,
            ),
            "capacity_words": CAPACITY,
        },
        "claims_summary": {
            "total_claims": len(claims),
            "provenance_tier_counts": provenance_counts,
            "mandatory_unverified_boundaries": seen_boundaries,
            "g6_m0_fluency_gate_status": g6_fluency_status,
        },
        "immutability_audit": {
            "evidence_manifests_verified": len(manifest_results),
            "e0083_headline_parity_count": e83_parity_count,
            "release_artifacts_verified": len(release_artifact_results),
            "evidence_manifests": manifest_results,
            "release_artifacts": release_artifact_results,
        },
        "errors": errors,
    }


def render_evidence_markdown(report: dict[str, Any]) -> str:
    ws = report["workload_summary"]
    cs = report["claims_summary"]
    imm = report["immutability_audit"]
    prod = report["production_lock"]
    lines = [
        "# E0084 — `G7` Versioned `v1.0.0` Capability Inventory & Immutability Audit",
        "",
        f"Generated deterministically via `python tools/audit_v1_inventory.py --write-evidence` -> **`{report['status']}`**.",
        "",
        "## 1. Frozen `v1.0.0` Hardware & Git Tag Immutability",
        "",
        "| Check | Verified Result |",
        "|---|---|",
        f"| `v1.0.0` tag object (`git rev-parse v1.0.0`) | `{report['baseline_tag_object_sha']}` |",
        f"| `v1.0.0` tagged commit (`git rev-parse v1.0.0^{{commit}}`) | `{report['baseline_tag_commit_sha']}` |",
        f"| Frozen silicon producer commit (`E0047`) | `{report['silicon_commit']}` |",
        f"| Production lock (`tools/production_sram.py`) | `{prod.get('status')}` (`{prod.get('locked_physical_input_count')}/20` files, run `{prod.get('qualified_run_id')}`) |",
        f"| Submitted CMOS5L netlist SHA-256 | `{prod.get('qualified_netlist_sha256')}` |",
        f"| Pinned `E0045`–`E0083` manifests verified | `{imm['evidence_manifests_verified']}` (including `{imm['e0083_headline_parity_count']}/16` exact `E0083` parity) |",
        f"| Pinned release & governance files verified | `{imm['release_artifacts_verified']}` |",
        "",
        "## 2. R1 Workload Classification Summary (Zero Double-Counting)",
        "",
        "| R1 Label | Count |",
        "|---|---:|",
    ]
    for label in R1_LABELS:
        lines.append(f"| `{label}` | `{ws['r1_counts'].get(label, 0)}` |")
    lines.extend([
        "",
        f"- **Qualified `v1.0.0` protocol/waveform families:** `{ws['qualified_v1_families']}` (`0` RTL delta, max `{ws['max_program_words_used']}/{ws['capacity_words']}` words)",
        f"- **Bounded `E0070` event profiles verified:** `{', '.join(ws['event_profiles_verified'])}`",
        f"- **Re-assembled/re-compiled program binaries verified against SHA-256:** `{ws['assembled_programs_verified']}`",
        "",
        "## 3. R4 Provenance Separation & Mandatory `NOT_EVALUATED` Boundaries",
        "",
        "| Mandatory Unverified Boundary | Recorded Execution Status |",
        "|---|---|",
    ])
    for bkey in MANDATORY_UNVERIFIED_BOUNDARIES:
        lines.append(f"| `{bkey}` | `{cs['mandatory_unverified_boundaries'].get(bkey)}` |")
    lines.extend([
        "",
        f"- Owner teach-back `M0` fluency gate in `docs/learning/progress.json`: `{cs['g6_m0_fluency_gate_status']}`.",
        "",
        "## 4. Pinned Evidence Manifest Chain (`E0045`–`E0083`)",
        "",
        "| ID | Provenance Tier | Path | SHA-256 (prefix) | Status |",
        "|---|---|---|---|---|",
    ])
    for eid, rec in sorted(imm["evidence_manifests"].items()):
        lines.append(
            f"| `{eid}` | `{rec['provenance_tier']}` | `{rec['path']}` | `{rec['sha256'][:16]}...` | `{rec['status'] or 'VERIFIED'}` |"
        )
    lines.extend([
        "",
        "## Claim Boundary",
        "",
        "E0084 freezes and verifies the machine-checkable `v1.0.0` capability inventory (`docs/research/v1-capability-inventory.json`) and historical evidence immutability. It adds zero RTL changes and makes no fabricated silicon, flight, radiation, field-accuracy, or owner teach-back (`G6`) claims.",
    ])
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=DEFAULT_INVENTORY_PATH, help="Path to v1-capability-inventory.json")
    parser.add_argument("--write-evidence", action="store_true", help="Write evidence/E0084-v1-capability-inventory/{result.json,README.md}")
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE_DIR, help="Output directory when --write-evidence is set")
    args = parser.parse_args(argv)

    inventory = load_inventory(args.inventory)
    report = audit_inventory(inventory, ROOT)
    report["inventory_path"] = args.inventory.resolve().relative_to(ROOT.resolve()).as_posix() if args.inventory.resolve().is_relative_to(ROOT.resolve()) else str(args.inventory)
    report["inventory_sha256"] = sha256_file(args.inventory)

    if args.write_evidence:
        args.evidence_dir.mkdir(parents=True, exist_ok=True)
        (args.evidence_dir / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        (args.evidence_dir / "README.md").write_text(render_evidence_markdown(report), encoding="utf-8", newline="\n")

    if report["errors"]:
        for err in report["errors"]:
            print(f"ERROR: {err}", file=sys.stderr)
    print(report["status"])
    return 0 if report["status"] == PASS_STATUS else 1


if __name__ == "__main__":
    raise SystemExit(main())
