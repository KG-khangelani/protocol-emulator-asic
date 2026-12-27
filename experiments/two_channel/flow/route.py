"""Stage and run one layout of the two-channel chip with the pinned flow. Needs Docker, the PDK volume
and the copy of the repository made by tools/use_0x22.py, whose src/ holds the locked base files.

    python3 -m experiments.two_channel.flow.route --out build/routed_pareto/NAME

The design comes from sources() in experiments/two_channel/rtl.py. Until that file exists, or with
--mock, it is the stand-in in mock.py. The SRAM steps are in librelane_plugin_two_channel/.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess

from experiments.frame_unit import route as single
from experiments.routed_pareto import run_routed_pareto as flow
from tools.production_sram import verify

HERE = Path(__file__).parent
SIGNOFF = HERE.parents[1] / "frame_unit/signoff.sdc"
PLUGIN = "librelane_plugin_two_channel"
FLOW = "TwoChannelFlow"
MASTER = "RM_IHPSG13_1P_256x32_c2_bm_bist"
# Lower left corners in um, in the order the channels appear in project.v. A shift of 600 um or a multiple is a
# multiple of the 50 um strap pitch and of the 0.48 um site, so every SRAM meets the regular straps in the same way.
# They lie at the lower edge. At half height the wires between left and right had to go over a memory.
PLACES = (20.16, 30.24), (1220.16, 30.24)
# With one SRAM the router kept 30% of the tracks in reserve. Around two SRAMs that made it send Metal4 wires
# over a memory, which detailed routing cannot clean. 15% leaves no overflow. The density leaves room for the
# hold, SRAM and antenna cells added after placement; it must stay above the cell area before clock tree
# synthesis divided by the free core area (0.52 for the real design, 0.25 for the stand-in).
SETTINGS = dict(single.SETTINGS, GRT_ADJUSTMENT=0.15, PL_TARGET_DENSITY_PCT=55)
PERIOD = 15.0        # layout target in ns; signoff.sdc judges the real 60 MHz clock


def sources(mock=False):
    if not mock and importlib.util.find_spec("experiments.two_channel.rtl"):
        from experiments.two_channel import rtl
        return rtl.sources()
    from experiments.two_channel.flow.mock import sources as stand_in
    return stand_in()


def memories(files):
    """Flattened names of the program memories, from the channel instances in project.v and their generate labels.

    The step OpenROAD.CheckMacroInstances stops the flow if one of them is not in the netlist.
    """
    found = re.findall(r"(?:\bbegin\s*:\s*(\w+)\s+)?\bchannel\s*(?:#\s*\((?:[^()]|\([^()]*\))*\)\s*)?(\w+)\s*\(", files["project.v"])
    names = [".".join(filter(None, (*parts, "store.program_memory"))) for parts in found]
    if len(names) != len(PLACES): raise ValueError(f"expected {len(PLACES)} channels in project.v, found {names}")
    return names


def configure(cfg, names):
    """Turn a one-SRAM configuration into one for the named SRAMs."""
    cfg["MACROS"][MASTER]["instances"] = {n: {"location": list(xy), "orientation": "FS"} for n, xy in zip(names, PLACES, strict=True)}
    cfg.update(PDN_CFG=f"dir::../{PLUGIN}/pdn.tcl", meta={"flow": FLOW},
               PDN_MACRO_CONNECTIONS=[f"^{n.replace('.', chr(92) + '.')}$ VPWR VGND {supply} VSS!"
                                      for n in names for supply in ("VDD!", "VDDARRAY!")], **SETTINGS)
    return cfg


def copy_plugin(root):
    shutil.copytree(HERE / PLUGIN, root / PLUGIN, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(SIGNOFF, root / "src/signoff.sdc")


RUNNER = '''import argparse, json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import {plugin}
from librelane.flows import Flow
from librelane.state import State
p = argparse.ArgumentParser()
p.add_argument("--frm")
p.add_argument("--to")
a = p.parse_args()
flow = Flow.factory.get("{name}")(str(here / "src/config_routed.json"), pdk_root="{pdk}",
                                  pdk="ihp-sg13cmos5l", scl="sg13cmos5l_stdcell")
state = None
if a.frm:      # repeat from the last time this step ran, with the state it had, or go on from the newest state
    slug = a.frm.lower().replace(".", "-")
    old = [d for d in (here / "src/runs/routed").iterdir() if d.name.partition("-")[2] == slug]
    if old: state = State.loads((max(old, key=lambda d: int(d.name.split("-")[0])) / "state_in.json").read_text())
flow.start(tag="routed", overwrite=not a.frm, with_initial_state=state, frm=a.frm, to=a.to)
'''


def stage(out, period=PERIOD, mock=False, settings=None):
    root = flow.resolve_work_root(out)
    root.mkdir(parents=True, exist_ok=False)
    seed = root / "setup/no_phase"
    flow.stage_variant("no_phase", seed)      # reuses the qualified configuration
    folder = root / "chip"
    shutil.copytree(seed, folder)
    for old in (folder / "src").glob("*.v"): old.unlink()
    files = sources(mock)
    for name, text in files.items(): (folder / "src" / name).write_text(text)
    copy_plugin(folder)
    path = folder / "src/config_routed.json"
    cfg = configure(json.loads(path.read_text()), memories(files))
    cfg.update(CLOCK_PERIOD=period, OPENROAD_THREADS=4, RUN_LINTER=1, VERILOG_FILES=[f"dir::{n}" for n in sorted(files)])
    cfg.update(settings or {})
    path.write_text(json.dumps(cfg, indent=2) + "\n")
    return folder


def run(folder, *extra):
    (folder / "_run_librelane.py").write_text(RUNNER.format(plugin=PLUGIN, name=FLOW, pdk=flow.PDK_BASE))
    where = "/workspace/" + folder.relative_to(flow.ROOT).as_posix()
    with (folder / "librelane_stdout.log").open("ab") as log:
        return subprocess.run(
            ["docker", "run", "--rm", "--pull", "never", "--network", "none",
             "--mount", f"type=bind,src={folder},target={where}",
             "--mount", f"type=volume,source={flow.PDK_VOLUME},target=/pdk,readonly",
             "-w", where, flow.LIBRELANE_IMAGE, "python3", f"{where}/_run_librelane.py", *extra],
            stdout=log, stderr=subprocess.STDOUT).returncode


def check(path, count=len(PLACES)):
    """The checks of the one-channel candidate, and the audit of every SRAM in the finished layout."""
    m = json.loads(Path(path).read_text())
    audit = {k: m.get(k) for k in ("sram__macro__count", "sram__power_bridge__count", "sram__supply_rectangle__count")}
    good = single.check(path)
    print("SRAM audit", audit)
    return good and list(audit.values()) == [count, 144 * count, 104 * count]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", type=Path, help="only judge this metrics.json")
    p.add_argument("--out", type=Path, help="new directory below build/routed_pareto")
    p.add_argument("--period", type=float, default=PERIOD,
                   help="target for placement and routing in ns; signoff.sdc sets the final one")
    p.add_argument("--mock", action="store_true", help="lay out the stand-in even if the real design exists")
    p.add_argument("--set", action="append", default=[], metavar="NAME=JSON", help="override one LibreLane setting")
    p.add_argument("--to", help="stop after this step, for a quick trial")
    p.add_argument("--again-from", metavar="STEP", help="repeat or continue an existing --out from this step on, with the current plugin")
    a = p.parse_args()
    if a.check: raise SystemExit(not check(a.check))
    if not a.out: p.error("--out or --check is required")
    before = verify()
    if a.again_from:
        folder = flow.resolve_work_root(a.out) / "chip"
        shutil.rmtree(folder / PLUGIN)
        copy_plugin(folder)
        if a.set:
            path = folder / "src/config_routed.json"
            path.write_text(json.dumps(json.loads(path.read_text()) | parse(a.set), indent=2) + "\n")
    else:
        folder = stage(a.out, a.period, a.mock, parse(a.set))
    extra = (["--frm", a.again_from] if a.again_from else []) + (["--to", a.to] if a.to else [])
    code = run(folder, *extra)
    assert verify() == before
    print("flow exit", code)
    if code: raise SystemExit(code)
    if a.to: return
    raise SystemExit(not check(folder / "src/runs/routed/final/metrics.json"))


def parse(items):
    return {k: json.loads(v) for k, _, v in (i.partition("=") for i in items)}


if __name__ == "__main__":
    main()
