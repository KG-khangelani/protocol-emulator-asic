"""Put the candidate where the official Tiny Tapeout action looks for a project.

Used in a throw-away CI checkout. The repository keeps the submitted chip in src/.
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

from experiments.frame_unit import rtl
from experiments.frame_unit.route import SETTINGS
from tools.production_sram import verify

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
PERIOD = 15.0        # layout target; the chip runs at 60 MHz (16.667 ns)
CLOCK_HZ = 60_000_000


def metadata():
    t = (ROOT / "info.yaml").read_text()
    a, b = t.index('    - "project.v"'), t.index("# The pinout of your project.")
    names = "".join(f'    - "{n}"\n' for n in sorted(rtl.sources(), key=lambda n: n != "project.v"))
    t = t[:a] + names + "\n" + t[b:]
    t = rtl.edit(t, "clock_hz:     50000000 ", f"clock_hz:     {CLOCK_HZ} ")
    t = rtl.edit(t, "Programmable UART, four-mode SPI and I2C engine with qualified 8x4 SRAM design",
                 "Programmable protocol engine with hardware line coding, clock recovery and CRC for USB and Ethernet")
    for old, new in (("loader/runtime_address[0]", "address[0]/host_data[0]"),
                     ("loader/runtime_address[1]", "address[1]/host_data[1]"),
                     ("loader/runtime_address[2]", "address[2]/host_data[2]"),
                     ("loader/runtime_address[3]", "address[3]/host_data[3]"),
                     ("loader/runtime_address[4]", "address[4]/host_toggle"),
                     ('uio[0]: "gpio[0]"', 'uio[0]: "gpio[0]/line_out_p"'),
                     ('uio[1]: "gpio[1]"', 'uio[1]: "gpio[1]/line_out_n"'),
                     ('uio[2]: "gpio[2]"', 'uio[2]: "gpio[2]/line_in"')):
        t = rtl.edit(t, old, new)
    return t


def configuration():
    cfg = json.loads((ROOT / "src/config.json").read_text())
    cfg.update(CLOCK_PERIOD=PERIOD, **SETTINGS, meta={"flow": "ReliefFlow"})
    return json.dumps(cfg, indent=2) + "\n"


def stage(root):
    verify()
    info, cfg = metadata(), configuration()
    names = rtl.sources()
    if root != ROOT:
        for n in ("src", "test", "docs"):
            shutil.copytree(ROOT / n, root / n, ignore=shutil.ignore_patterns("__pycache__"))
        for n in json.loads((ROOT / "tools/production-profile.json").read_text())["files_sha256"]:
            if "/" not in n: shutil.copyfile(ROOT / n, root / n)
    for n, text in names.items(): (root / "src" / n).write_text(text)
    (root / "src/config.json").write_text(cfg)
    (root / "info.yaml").write_text(info)
    # LibreLane loads every module called librelane_plugin_* from the project root.
    shutil.copyfile(HERE / "relief_step.py", root / "librelane_plugin_zz_relief.py")
    shutil.copyfile(HERE / "relief.tcl", root / "relief.tcl")
    shutil.copyfile(HERE / "signoff.sdc", root / "src/signoff.sdc")
    shutil.copyfile(HERE / "info.md", root / "docs/info.md")
    files = [f"src/{n}" for n in names] + ["src/config.json", "src/signoff.sdc", "info.yaml", "docs/info.md", "relief.tcl", "librelane_plugin_zz_relief.py"]
    return {n: hashlib.sha256((root / n).read_bytes()).hexdigest() for n in sorted(files)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, help="stage here; default: this checkout, CI only")
    a = p.parse_args()
    if a.out:
        a.out.mkdir(parents=True)
    else:
        import os
        if os.getenv("GITHUB_ACTIONS") != "true":
            raise SystemExit("in-place staging is for CI only; use --out")
    root = a.out.resolve() if a.out else ROOT
    record = stage(root)
    (root / "frame-inputs.json").write_text(json.dumps(record, indent=1) + "\n")
    print(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()
