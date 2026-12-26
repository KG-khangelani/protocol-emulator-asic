"""Build the FPGA image of the 0x23 candidate and record timing and sizes.

    python3 -m experiments.frame_board.build --out build/frame_board

The chip's top module gets a neutral name. Nothing else in the candidate changes.
"""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

from experiments.frame_unit import rtl

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OLD, CHIP = "tt_um_khangelani_protocol_emulator", "tt_um_frame_bench"
PCF = ROOT / "experiments/fpga_uart/tt_fpga_fabricfoxv2.pcf"
CLOCK = 12.0       # MHz on the board
SCREEN = 13.2      # MHz asked of the router: 10% more than the clock used


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sources(out, chip=None):
    """Candidate RTL with the neutral top name, plus the two FPGA files. chip: {name: text} of another chip."""
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    names = []
    for name, text in (chip or rtl.sources()).items():
        (out / name).write_text(re.sub(OLD, CHIP, text)); names.append(out / name)
    return names + [ROOT / "experiments/fpga_uart/program_ram.v", HERE / "bench_top.v"]


def image(out, name, seeds, chip=None):
    work = out / name; files = sources(work / "src", chip)
    script = f"read_verilog -sv -DCHIP={CHIP} {' '.join(map(str, files))}\nsynth_ice40 -top tt_fpga_top -json {work}/design.json\n"
    (work / "synth.ys").write_text(script)
    with open(work / "synth.log", "w") as log:
        subprocess.run(["yosys", "-s", work / "synth.ys"], check=True, stdout=log, stderr=log)
    best = None
    for seed in seeds:
        base = work / f"seed{seed}"
        cmd = ["nextpnr-ice40", "--up5k", "--package", "sg48", "--seed", str(seed), "--freq", str(SCREEN),
               "--pcf", PCF, "--json", work / "design.json", "--asc", f"{base}.asc", "--report", f"{base}.json"]
        with open(f"{base}.log", "w") as log:
            code = subprocess.run(cmd, stdout=log, stderr=log).returncode
        report = json.loads(Path(f"{base}.json").read_text())
        slowest = min(c["achieved"] for c in report["fmax"].values())
        ok = code == 0 and all(c["achieved"] >= SCREEN for c in report["fmax"].values())
        print(name, "seed", seed, "fmax", {k: round(v["achieved"], 2) for k, v in report["fmax"].items()}, "pass" if ok else "FAIL")
        if ok and (best is None or slowest > best[0]): best = (slowest, seed, report)
    if best is None: raise SystemExit(name + ": no seed met timing")
    slowest, seed, report = best
    binary = out / f"{name}.bin"
    subprocess.run(["icepack", work / f"seed{seed}.asc", binary], check=True)
    if b"khangelani" in binary.read_bytes(): raise SystemExit("name left in the image")
    return dict(file=binary.name, sha256=sha(binary), bytes=binary.stat().st_size, seed=seed,
                fmax_mhz={k: round(v["achieved"], 2) for k, v in report["fmax"].items()}, screen_mhz=SCREEN,
                utilization={k: v for k, v in report["utilization"].items() if v["used"]},
                sources={Path(f).name: sha(f) for f in files})


def main(chip=None, out="build/frame_board"):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT / out)
    p.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    a = p.parse_args(); a.out = a.out.resolve(); a.out.mkdir(parents=True, exist_ok=True)
    record = a.out / "images.json"
    result = dict(shared=image(a.out, "shared", a.seeds, chip))
    tools = {n: subprocess.run(c, capture_output=True, text=True) for n, c in
             (("yosys", ["yosys", "-V"]), ("nextpnr", ["nextpnr-ice40", "--version"]))}
    result["tools"] = {n: (r.stdout + r.stderr).strip() for n, r in tools.items()}
    record.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v.get("fmax_mhz") for k, v in result.items() if k != "tools"}))


if __name__ == "__main__":
    main()
