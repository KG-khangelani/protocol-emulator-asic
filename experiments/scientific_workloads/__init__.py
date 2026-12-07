# SPDX-License-Identifier: Apache-2.0
"""G10 multi-domain scientific and educational workload evaluation package."""
from .registry import (
    R1_CLASSIFICATION_LABELS,
    R4_EXECUTION_STATUSES,
    R4_PROVENANCE_TIERS,
    WorkloadAdapter,
    WorkloadRegistry,
    WorkloadValidationError,
    build_default_registry,
    load_v1_inventory_signatures,
)

__all__ = [
    "R1_CLASSIFICATION_LABELS",
    "R4_EXECUTION_STATUSES",
    "R4_PROVENANCE_TIERS",
    "WorkloadAdapter",
    "WorkloadRegistry",
    "WorkloadValidationError",
    "build_default_registry",
    "load_v1_inventory_signatures",
]
