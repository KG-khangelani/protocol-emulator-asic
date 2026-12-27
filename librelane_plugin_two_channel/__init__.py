# SPDX-License-Identifier: Apache-2.0
"""The qualified SRAM flow, for any number of SRAM macros.

The macros and their places come from MACROS in the configuration. Steps that do not
name a macro are the production ones, unchanged. LibreLane finds this folder by its name.
"""
import json
from pathlib import Path

from librelane.flows import Flow
from librelane.state import DesignFormat
from librelane.steps import Step
from librelane.steps.odb import OdbpyStep

import librelane_plugin_sram as production

HERE = Path(__file__).resolve().parent
MASTER = "RM_IHPSG13_1P_256x32_c2_bm_bist"


def macros(config):
    """{instance: [x, y, orientation]} as JSON, for scripts that compare the layout with it."""
    out = {}
    for name, i in config["MACROS"][MASTER].instances.items():
        out[name] = [round(float(i.location[0]) * 1000), round(float(i.location[1]) * 1000), str(getattr(i.orientation, "value", i.orientation))]
    assert out, "no SRAM instance configured"
    return json.dumps(out)


@Step.factory.register()
class ConnectSramPower(OdbpyStep):
    id = "TwoChannel.ConnectSramPower"
    name = "Connect the power edges of every SRAM"
    long_name = name
    config_vars = production.ConnectSramPower.config_vars

    def get_script_path(self):
        return str(HERE / "connect.py")

    def get_subcommand(self):
        return ["--preparation", str(self.config["SRAM_POWER_MANIFEST"]), "--macros", macros(self.config),
                "--report", str(Path(self.step_dir) / "power-connections.json")]


@Step.factory.register()
class BufferSramInputs(Step.factory.get("OpenROAD.RepairDesignPostGRT")):
    id = "TwoChannel.BufferSramInputs"
    name = "Buffer the slow inputs of every SRAM"
    long_name = name

    def get_script_path(self):
        return str(HERE / "input_buffers.tcl")

    def run(self, state_in, **kwargs):
        views, metrics = super().run(state_in, **kwargs)
        self.run_subprocess([
            self.get_openroad_path(), "-no_init", "-exit", "-python", str(HERE / "audit_input_buffers.py"),
            "--before", str(state_in[DesignFormat.ODB]), "--after", str(views[DesignFormat.ODB]),
            "--macros", macros(self.config), "--output", str(Path(self.step_dir) / "connectivity-audit.json"),
        ], log_to=Path(self.step_dir) / "connectivity-audit.log")
        return views, metrics


@Step.factory.register()
class Relief(Step.factory.get("OpenROAD.RepairDesignPostGRT")):
    id = "TwoChannel.Relief"
    name = "Buffer SRAM pins, weak gates and long full nets"
    long_name = name

    def get_script_path(self):
        return str(HERE / "relief.tcl")


@Step.factory.register()
class SelectPowerPorts(OdbpyStep):
    id = "TwoChannel.SelectPowerPorts"
    name = "Keep only full-height supply straps as ports"
    long_name = name

    def get_script_path(self):
        return str(HERE / "power_ports.py")

    def get_subcommand(self):
        return ["--preparation", str(self.config["SRAM_POWER_MANIFEST"]), "--macros", macros(self.config),
                "--audit-directory", str(Path(self.step_dir) / "power-port-audit")]


SelectPowerPorts.config_vars = production.ConnectSramPower.config_vars


@Step.factory.register()
class AuditMacros(Step):
    """Look once more at the finished layout, so later steps cannot undo a connection unseen."""
    id = "TwoChannel.AuditMacros"
    name = "Audit every SRAM in the finished layout"
    long_name = name
    inputs = [DesignFormat.ODB]
    outputs = []
    config_vars = production.ConnectSramPower.config_vars

    def run(self, state_in, **kwargs):
        report = Path(self.step_dir) / "macros.json"
        self.run_subprocess([
            "openroad", "-no_init", "-exit", "-python", str(HERE / "audit_macros.py"),
            "--odb", str(state_in[DesignFormat.ODB]), "--preparation", str(self.config["SRAM_POWER_MANIFEST"]),
            "--macros", macros(self.config), "--output", str(report),
        ], log_to=Path(self.step_dir) / "macros.log")
        return {}, json.loads(report.read_text())["metrics"]


Base = production.SramPortsClassic


@Flow.factory.register()
class TwoChannelFlow(Base):
    Substitutions = [
        ("+Project.BufferSramInputs", Relief),
        ("+Project.SelectSramPowerPorts", AuditMacros),
        ("Project.ConnectSramPower", ConnectSramPower),
        ("Project.BufferSramInputs", BufferSramInputs),
        ("Project.SelectSramPowerPorts", SelectPowerPorts),
    ]


OWN = {ConnectSramPower: production.ConnectSramPower, BufferSramInputs: production.BufferSramInputs,
       SelectPowerPorts: production.SelectSramPowerPorts}
assert [OWN.get(s, s) for s in TwoChannelFlow.Steps if s not in (Relief, AuditMacros)] == Base.Steps
assert len(TwoChannelFlow.Steps) == 87
