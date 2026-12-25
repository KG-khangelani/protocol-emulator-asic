"""Stage and run one trial layout of the candidate with the pinned flow. Needs Docker and the PDK volume."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from experiments.frame_unit import rtl
from experiments.routed_pareto import run_routed_pareto as flow
from experiments.routed_pareto.quality import quality
from tools.production_sram import verify


# The first antenna repair uses metal jumpers, which add no loads. The few nets left
# after routing get diodes; relief.tcl leaves room for them under the fanout limit.
SETTINGS = dict(SIGNOFF_SDC_FILE="dir::signoff.sdc", GRT_ANTENNA_REPAIR_JUMPER_ONLY=True)


def stage(out, period):
    root = flow.resolve_work_root(out)
    root.mkdir(parents=True, exist_ok=False)
    seed = root / "setup/no_phase"
    script = flow.stage_variant("no_phase", seed)      # reuses the qualified configuration
    folder = root / "frame"
    shutil.copytree(seed, folder)
    names = rtl.write(folder / "src")
    path = folder / "src/config_routed.json"
    cfg = json.loads(path.read_text())
    cfg.update(CLOCK_PERIOD=period, OPENROAD_THREADS=4,
               **SETTINGS,
               VERILOG_FILES=[f"dir::{n}" for n in names])
    path.write_text(json.dumps(cfg, indent=2) + "\n")
    runner = folder / script.name
    code = script.read_text()
    for old, new in ((seed.relative_to(flow.ROOT).as_posix(), folder.relative_to(flow.ROOT).as_posix()),
                     ("import librelane_plugin_sram\n", "import relief_step\n"),
                     ("'SramPortsClassic'", "'ReliefFlow'")):
        if code.count(old) != 1:
            raise ValueError("changed launcher: " + old)
        code = code.replace(old, new)
    runner.write_text(code)
    for name in ("relief.tcl", "relief_step.py"):
        shutil.copyfile(Path(__file__).with_name(name), folder / name)
    shutil.copyfile(Path(__file__).with_name("signoff.sdc"), folder / "src/signoff.sdc")
    return folder, runner


EXTRA = ("design__critical_disconnected_pin__count", "magic__illegal_overlap__count")


def check(path):
    """Fail unless every measured timing, electrical, power-grid and connection count is present and clean."""
    m = json.loads(Path(path).read_text())
    q = quality(m, drc="klayout" if "klayout__drc_error__count" in m else "magic")
    extra = {k: m.get(k) for k in EXTRA if m.get(k) != 0}
    for name, c in q["corners"].items():
        print(f"{name}: setup {c['setup_ns']:+.3f} ns, hold {c['hold_ns']:+.3f} ns, slew {c['slew']}, cap {c['cap']}, fanout {c['fanout']}")
    print("other checks", q["checks"], extra or "")
    print("core use", round((m["design__instance__area__stdcell"] + m["design__instance__area__macros"])
                            / m["design__core__area"], 4), q["status"])
    return q["status"] == "PASS_MEASURED_CHECKS" and not extra


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", type=Path, help="only judge this metrics.json")
    p.add_argument("--out", type=Path, help="new directory below build/routed_pareto")
    p.add_argument("--period", type=float, default=15.0,
                   help="target for placement and routing in ns; signoff.sdc sets the final one")
    a = p.parse_args()
    if a.check: raise SystemExit(not check(a.check))
    before = verify()
    folder, runner = stage(a.out, a.period)
    where = "/workspace/" + folder.relative_to(flow.ROOT).as_posix()
    with (folder / "librelane_stdout.log").open("wb") as log:
        code = subprocess.run(
            ["docker", "run", "--rm", "--pull", "never", "--network", "none",
             "--mount", f"type=bind,src={folder},target={where}",
             "--mount", f"type=volume,source={flow.PDK_VOLUME},target=/pdk,readonly",
             "-w", where, flow.LIBRELANE_IMAGE, "python3", f"{where}/{runner.name}"],
            stdout=log, stderr=subprocess.STDOUT).returncode
    assert verify() == before
    print("flow exit", code)
    if code: raise SystemExit(code)
    raise SystemExit(not check(folder / "src/runs/routed/final/metrics.json"))


if __name__ == "__main__":
    main()
