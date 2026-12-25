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
    runner.write_text(script.read_text().replace(seed.relative_to(flow.ROOT).as_posix(),
                                                 folder.relative_to(flow.ROOT).as_posix()))
    return folder, runner


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="new directory below build/routed_pareto")
    p.add_argument("--period", type=float, default=16.666)
    a = p.parse_args()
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
    raise SystemExit(code)


if __name__ == "__main__":
    main()
