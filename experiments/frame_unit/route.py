"""Stage and run one trial layout of the candidate with the pinned flow. Needs Docker and the PDK volume."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

from experiments.frame_unit import rtl
from experiments.routed_pareto import run_routed_pareto as flow
from tools.production_sram import verify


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
    return folder, runner


ZERO = """antenna__violating__nets antenna__violating__pins design__critical_disconnected_pin__count
design__lvs_error__count design__max_cap_violation__count design__max_fanout_violation__count
design__max_slew_violation__count magic__illegal_overlap__count route__antenna_violation__count
route__drc_errors""".split()


def check(path):
    """Fail unless every electrical, timing and connection count is clean."""
    m = json.loads(Path(path).read_text())
    bad = {k: m.get(k) for k in ZERO if m.get(k) != 0}
    for k in ("klayout__drc_error__count", "magic__drc_error__count"):     # one of them always runs
        if m.get(k, 0) != 0: bad[k] = m[k]
    if "klayout__drc_error__count" not in m and "magic__drc_error__count" not in m: bad["drc"] = "not run"
    slack = {k: m[f"timing__{k}__ws"] for k in ("setup", "hold")}
    bad.update({k: v for k, v in slack.items() if v < 0})
    print("slack ns", slack, "| core use", round((m["design__instance__area__stdcell"]
          + m["design__instance__area__macros"]) / m["design__core__area"], 4), "| problems", bad or "none")
    return not bad


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", type=Path, help="only judge this metrics.json")
    p.add_argument("--out", type=Path, help="new directory below build/routed_pareto")
    p.add_argument("--period", type=float, default=15.0,
                   help="layout target in ns; the chip runs at 16.666")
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
