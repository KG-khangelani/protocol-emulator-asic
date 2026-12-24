# SPDX-License-Identifier: Apache-2.0
"""Loaded only inside an isolated LibreLane run staged by repair.py."""
from pathlib import Path

from librelane_plugin_sram import Flow, SramPortsClassic, Step


@Step.factory.register()
class PinBuffers(Step.factory.get("OpenROAD.RepairDesignPostGRT")):
    id = "Experiment.PinBuffers"
    name = "Buffer six GPIO-only SRAM nets"
    long_name = "Isolate five SRAM read loads and drive the slow write pin"

    def get_script_path(self):
        return str(Path(__file__).with_name("pin_buffers.tcl"))


@Flow.factory.register()
class IsolatedPins(SramPortsClassic):
    Substitutions = [("+Project.BufferSramInputs", PinBuffers)]


assert len(IsolatedPins.Steps) == 86
assert [s for s in IsolatedPins.Steps if s != PinBuffers] == SramPortsClassic.Steps
