# SPDX-License-Identifier: Apache-2.0
"""R2 pluggable workload adapter interface and R1/R4 invariant enforcement for G10.

Enforces:
- Frozen R1 disjoint workload taxonomy cross-checked against G7's
  docs/research/v1-capability-inventory.json.
- Frozen R4 execution-status and provenance-tier separation.
- Zero-duplication invariants across registered G10 workloads AND against
  existing G7 (W01-W21) and G8 (optical_witness_trigger.asm) workloads.
- Clean R2 extensibility: new workloads plug into WorkloadRegistry by
  subclassing WorkloadAdapter without editing core runner code.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
INVENTORY_PATH = ROOT / "docs" / "research" / "v1-capability-inventory.json"
G8_EVIDENCE_PATH = ROOT / "evidence" / "E0085-astronomy-timestamp-demo" / "result.json"
ISA_SPEC_PATH = ROOT / "docs" / "specs" / "od128-isa-reference-v1.json"

R1_CLASSIFICATION_LABELS: tuple[str, ...] = (
    "REPRESENTABLE_ON_V1",
    "REPRESENTABLE_WITH_HOST_ADAPTER",
    "UNSUPPORTED_BY_V1_ISA",
    "INCONCLUSIVE",
)

R4_EXECUTION_STATUSES: tuple[str, ...] = (
    "PASS",
    "FAIL",
    "BLOCKED",
    "NOT_EVALUATED",
    "NOT_APPLICABLE",
)

R4_PROVENANCE_TIERS: tuple[str, ...] = (
    "MODEL_SIMULATION",
    "POST_ROUTE_SIGNOFF",
    "FPGA_SURROGATE",
    "FABRICATED_SILICON",
    "OFFLINE_SYNTHETIC_FIXTURE",
    "UPSTREAM_OTHER_TECH",
)

V1_CAPACITY_WORDS = 128


class WorkloadValidationError(ValueError):
    """Fail-closed exception raised when a workload violates R1/R2/R4 invariants."""


def load_v1_inventory_signatures() -> dict[str, Any]:
    """Load frozen G7 taxonomy, workload IDs, and G7/G8 binary SHA-256 digests."""
    inv = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
    tax = inv["taxonomy_vocabularies"]
    if tuple(tax["r1_classification_labels"]) != R1_CLASSIFICATION_LABELS:
        raise WorkloadValidationError("R1 taxonomy mismatch vs docs/research/v1-capability-inventory.json")
    if tuple(tax["r4_execution_statuses"]) != R4_EXECUTION_STATUSES:
        raise WorkloadValidationError("R4 execution status mismatch vs docs/research/v1-capability-inventory.json")
    if tuple(tax["r4_provenance_tiers"]) != R4_PROVENANCE_TIERS:
        raise WorkloadValidationError("R4 provenance tier mismatch vs docs/research/v1-capability-inventory.json")

    known_ids: set[str] = set()
    known_binary_hashes: dict[str, str] = {}
    for w in inv["workloads"]:
        known_ids.add(w["workload_id"])
        for prog in w.get("programs", []):
            if prog.get("binary_sha256"):
                known_binary_hashes[prog["binary_sha256"]] = f"G7:{w['workload_id']}:{prog['name']}"

    if G8_EVIDENCE_PATH.is_file():
        g8 = json.loads(G8_EVIDENCE_PATH.read_text(encoding="utf-8"))
        t2_sha = g8.get("track2_v1_trigger_boundary", {}).get("binary_sha256")
        if t2_sha:
            known_binary_hashes[t2_sha] = "G8:optical_witness_trigger.asm"

    return {
        "inventory_schema": inv["schema"],
        "known_workload_ids": sorted(known_ids),
        "known_binary_hashes": known_binary_hashes,
    }


def validate_workload_result(
    report: dict[str, Any],
    *,
    existing_binary_hashes: dict[str, str] | None = None,
) -> None:
    """Fail-closed validation of a single executed workload report against R1/R4 rules."""
    required_keys = (
        "workload_id",
        "domain",
        "title",
        "r1_label",
        "execution_status",
        "provenance_tier",
        "distinctness_signature",
        "rtl_delta_lines",
        "negative_controls",
        "all_checks_passed",
    )
    missing = [k for k in required_keys if k not in report]
    if missing:
        raise WorkloadValidationError(f"Workload report missing required keys: {', '.join(missing)}")

    wid = report["workload_id"]
    r1 = report["r1_label"]
    status = report["execution_status"]
    prov = report["provenance_tier"]

    if not isinstance(wid, str) or not wid.strip():
        raise WorkloadValidationError("workload_id must be a non-empty string")
    if r1 not in R1_CLASSIFICATION_LABELS:
        raise WorkloadValidationError(f"{wid}: invalid R1 label {r1!r}; expected one of {R1_CLASSIFICATION_LABELS}")
    if status not in R4_EXECUTION_STATUSES:
        raise WorkloadValidationError(f"{wid}: invalid R4 execution_status {status!r}")
    if prov not in R4_PROVENANCE_TIERS:
        raise WorkloadValidationError(f"{wid}: invalid R4 provenance_tier {prov!r}")
    if prov == "FABRICATED_SILICON" and status != "NOT_EVALUATED":
        raise WorkloadValidationError(f"{wid}: FABRICATED_SILICON must remain NOT_EVALUATED")

    rtl_delta = report["rtl_delta_lines"]
    if r1 in ("REPRESENTABLE_ON_V1", "REPRESENTABLE_WITH_HOST_ADAPTER"):
        if rtl_delta != 0:
            raise WorkloadValidationError(
                f"{wid}: {r1} requires rtl_delta_lines == 0 on frozen v1.0.0, got {rtl_delta!r}"
            )
        fw = report.get("firmware")
        if not isinstance(fw, dict):
            raise WorkloadValidationError(f"{wid}: {r1} must include verified 'firmware' evidence")
        wc = fw.get("word_count")
        if not isinstance(wc, int) or wc <= 0 or wc > V1_CAPACITY_WORDS:
            raise WorkloadValidationError(
                f"{wid}: {r1} firmware word_count must be 1..{V1_CAPACITY_WORDS}, got {wc!r}"
            )
        if not fw.get("all_bit_exact"):
            raise WorkloadValidationError(f"{wid}: {r1} firmware must achieve bit-exact Py<->JS parity")
        bsha = fw.get("binary_sha256")
        if not isinstance(bsha, str) or len(bsha) != 64:
            raise WorkloadValidationError(f"{wid}: missing valid 64-hex binary_sha256")
        if existing_binary_hashes and bsha in existing_binary_hashes:
            raise WorkloadValidationError(
                f"{wid}: binary_sha256 {bsha[:12]}... duplicates existing workload {existing_binary_hashes[bsha]}"
            )

    if r1 == "REPRESENTABLE_WITH_HOST_ADAPTER":
        contract = report.get("host_adapter_contract")
        if not isinstance(contract, dict) or not contract.get("on_chip_scope") or not contract.get("host_adapter_scope"):
            raise WorkloadValidationError(
                f"{wid}: REPRESENTABLE_WITH_HOST_ADAPTER must declare host_adapter_contract "
                "with non-empty on_chip_scope and host_adapter_scope"
            )

    if r1 == "UNSUPPORTED_BY_V1_ISA":
        obstructions = report.get("obstructions")
        if not isinstance(obstructions, list) or not obstructions:
            raise WorkloadValidationError(
                f"{wid}: UNSUPPORTED_BY_V1_ISA must record concrete hardware obstructions"
            )
        if status == "PASS":
            raise WorkloadValidationError(
                f"{wid}: UNSUPPORTED_BY_V1_ISA workload execution_status cannot be PASS (use FAIL or NOT_APPLICABLE)"
            )

    neg_controls = report["negative_controls"]
    if not isinstance(neg_controls, list) or not neg_controls:
        raise WorkloadValidationError(f"{wid}: must include at least one negative control")


class WorkloadAdapter(ABC):
    """Abstract R2 contract for pluggable scientific/educational workload evaluators."""

    workload_id: str
    domain: str
    title: str
    r1_label: str
    provenance_tier: str
    distinctness_signature: str

    def metadata(self) -> dict[str, Any]:
        return {
            "workload_id": self.workload_id,
            "domain": self.domain,
            "title": self.title,
            "r1_label": self.r1_label,
            "provenance_tier": self.provenance_tier,
            "distinctness_signature": self.distinctness_signature,
            "adapter_class": type(self).__name__,
        }

    def validate_metadata(self) -> None:
        if not getattr(self, "workload_id", "").strip():
            raise WorkloadValidationError("Adapter missing non-empty workload_id")
        if not getattr(self, "domain", "").strip():
            raise WorkloadValidationError(f"{self.workload_id}: missing non-empty domain")
        if not getattr(self, "title", "").strip():
            raise WorkloadValidationError(f"{self.workload_id}: missing non-empty title")
        if getattr(self, "r1_label", None) not in R1_CLASSIFICATION_LABELS:
            raise WorkloadValidationError(f"{self.workload_id}: invalid r1_label {self.r1_label!r}")
        if getattr(self, "provenance_tier", None) not in R4_PROVENANCE_TIERS:
            raise WorkloadValidationError(f"{self.workload_id}: invalid provenance_tier {self.provenance_tier!r}")
        if not getattr(self, "distinctness_signature", "").strip():
            raise WorkloadValidationError(f"{self.workload_id}: missing distinctness_signature")

    @abstractmethod
    def execute(self) -> dict[str, Any]:
        """Run positive scenarios and negative controls, returning a structured R1/R4 report."""


class WorkloadRegistry:
    """R2 workload registry enforcing anti-duplication and R1/R4 invariants."""

    def __init__(self, *, check_against_v1_inventory: bool = True) -> None:
        self._adapters: dict[str, WorkloadAdapter] = {}
        self._domains: dict[str, str] = {}
        self._signatures: dict[str, str] = {}
        self._baseline = load_v1_inventory_signatures() if check_against_v1_inventory else {
            "known_workload_ids": [],
            "known_binary_hashes": {},
        }

    def register(self, adapter: WorkloadAdapter) -> None:
        adapter.validate_metadata()
        wid = adapter.workload_id
        if wid in self._adapters:
            raise WorkloadValidationError(f"Duplicate workload_id registered: {wid!r}")
        if wid in self._baseline["known_workload_ids"]:
            raise WorkloadValidationError(f"workload_id {wid!r} collides with frozen G7 inventory")
        dom_key = adapter.domain.strip().lower()
        if dom_key in self._domains:
            raise WorkloadValidationError(
                f"Duplicate workload domain {adapter.domain!r}: already owned by {self._domains[dom_key]!r}"
            )
        sig_key = adapter.distinctness_signature.strip().lower()
        if sig_key in self._signatures:
            raise WorkloadValidationError(
                f"Duplicate distinctness_signature {adapter.distinctness_signature!r}: "
                f"already owned by {self._signatures[sig_key]!r} (renamed duplicates forbidden by R1)"
            )
        self._adapters[wid] = adapter
        self._domains[dom_key] = wid
        self._signatures[sig_key] = wid

    def get(self, workload_id: str) -> WorkloadAdapter:
        if workload_id not in self._adapters:
            raise WorkloadValidationError(
                f"Unknown workload_id {workload_id!r}; registered: {sorted(self._adapters)}"
            )
        return self._adapters[workload_id]

    def list_adapters(self) -> list[dict[str, Any]]:
        return [self._adapters[k].metadata() for k in sorted(self._adapters)]

    def execute_all(self) -> list[dict[str, Any]]:
        seen_hashes = dict(self._baseline["known_binary_hashes"])
        reports: list[dict[str, Any]] = []
        for wid in sorted(self._adapters):
            adapter = self._adapters[wid]
            report = adapter.execute()
            validate_workload_result(report, existing_binary_hashes=seen_hashes)
            fw = report.get("firmware")
            if isinstance(fw, dict) and fw.get("binary_sha256"):
                seen_hashes[fw["binary_sha256"]] = f"G10:{wid}"
            reports.append(report)
        return reports


def build_default_registry() -> WorkloadRegistry:
    """Construct the canonical G10 workload registry with all 3 built-in adapters."""
    from .workloads import (
        CasperSyncAdapterWorkload,
        ContinuousRingStamperBoundaryWorkload,
        EduPulseDelayBenchWorkload,
    )

    reg = WorkloadRegistry(check_against_v1_inventory=True)
    reg.register(EduPulseDelayBenchWorkload())
    reg.register(CasperSyncAdapterWorkload())
    reg.register(ContinuousRingStamperBoundaryWorkload())
    return reg
