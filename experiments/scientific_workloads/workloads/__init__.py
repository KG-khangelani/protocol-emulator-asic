# SPDX-License-Identifier: Apache-2.0
"""Built-in G10 multi-domain scientific and educational workload adapters."""
from .casper_sync_adapter import CasperSyncAdapterWorkload, audit_casper_sensor_log
from .continuous_ring_stamper import (
    ContinuousRingStamperBoundaryWorkload,
    check_workload_feasibility_against_isa_spec,
)
from .edu_pulse_delay import EduPulseDelayBenchWorkload

__all__ = [
    "CasperSyncAdapterWorkload",
    "ContinuousRingStamperBoundaryWorkload",
    "EduPulseDelayBenchWorkload",
    "audit_casper_sensor_log",
    "check_workload_feasibility_against_isa_spec",
]
