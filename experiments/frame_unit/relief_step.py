# SPDX-License-Identifier: Apache-2.0
"""Loaded only inside an isolated LibreLane run staged by route.py."""
from pathlib import Path

from librelane_plugin_sram import Flow, SramPortsClassic, Step


@Step.factory.register()
class Relief(Step.factory.get("OpenROAD.RepairDesignPostGRT")):
    id = "Experiment.Relief"
    name = "Buffer SRAM pins and long full nets"
    long_name = "Isolate SRAM outputs, drive SRAM inputs, split long eight-load nets"

    def get_script_path(self):
        return str(Path(__file__).with_name("relief.tcl"))


@Flow.factory.register()
class ReliefFlow(SramPortsClassic):
    Substitutions = [("+Project.BufferSramInputs", Relief)]


assert [s for s in ReliefFlow.Steps if s != Relief] == SramPortsClassic.Steps
