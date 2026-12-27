"""Write the inputs of the 0x23 chip into a copy of this repository. The chip in src/ is made from the same parts.

    python -m experiments.frame_unit.official --out build/0x22       # after tools/use_0x22.py --out build/0x22

The commit that held this chip in src/, with its passing build, is 54b424a.
"""
import argparse
import hashlib
import json
from pathlib import Path

from experiments.frame_unit import rtl
from experiments.frame_unit.route import SETTINGS
from tools.use_0x22 import check_base

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
PERIOD = 15.0        # layout target; the chip runs at 60 MHz (16.667 ns)
CLOCK_HZ = 60_000_000


def metadata():
    t = (rtl.BASE / "info.yaml").read_text()
    a, b = t.index('    - "project.v"'), t.index("# The pinout of your project.")
    names = "".join(f'    - "{n}"\n' for n in sorted(rtl.sources(), key=lambda n: n != "project.v"))
    t = t[:a] + names + "\n" + t[b:]
    t = rtl.edit(t, "# Modified 2026-11-13: D48 exact qualified SRAM production, 8x4 and 20 ns target",
                 "# Interface 0x23, written by experiments/frame_unit/official.py. The 0x22 version is in reference/0x22")
    t = rtl.edit(t, "Don't forget to also update `PROJECT_SOURCES` in test/Makefile.",
                 "The tests are test/test_frame_unit.py; test/Makefile is for the 0x22 chip.")
    t = rtl.edit(t, "Protocol Emulator ASIC - G2", "Protocol Emulator ASIC")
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
    cfg = json.loads((rtl.BASE / "src/config.json").read_text())
    cfg.update(CLOCK_PERIOD=PERIOD, **SETTINGS, meta={"flow": "ReliefFlow"})
    return json.dumps(cfg, indent=2) + "\n"


def files():
    """Path to exact bytes, for every input that differs from the 0x22 chip."""
    out = {f"src/{n}": text.encode() for n, text in rtl.sources().items()}
    out["src/config.json"] = configuration().encode()
    out["info.yaml"] = metadata().encode()
    # LibreLane loads every module called librelane_plugin_* from the project root.
    for name, source in (("librelane_plugin_zz_relief.py", "relief_step.py"), ("relief.tcl", "relief.tcl"),
                         ("src/signoff.sdc", "signoff.sdc"), ("docs/info.md", "info.md")):
        out[name] = (HERE / source).read_bytes()
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, required=True, help="copy of the repository made by tools/use_0x22.py")
    a = p.parse_args()
    check_base()
    if a.out.resolve() == ROOT: raise SystemExit("src/ holds the two-channel chip; use a copy")
    want = files()
    for n, raw in want.items(): (a.out / n).write_bytes(raw)
    print(json.dumps({n: hashlib.sha256(raw).hexdigest() for n, raw in sorted(want.items())}, indent=1))


if __name__ == "__main__":
    main()
