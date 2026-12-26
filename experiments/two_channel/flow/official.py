"""Write the chip inputs that the official Tiny Tapeout action reads: src/, info.yaml, docs/info.md and the plugin.

    python3 -m experiments.two_channel.flow.official            # write them into this repository
    python3 -m experiments.two_channel.flow.official --check    # write nothing, fail if one differs

They are committed. LibreLane loads librelane_plugin_two_channel from the project root, and
src/config.json names its flow and both SRAMs.
"""
import argparse
import hashlib
import json
from pathlib import Path

from experiments.frame_unit import official as single
from experiments.frame_unit.rtl import BASE
from experiments.two_channel.flow import route
from experiments.two_channel.rtl import edit
from tools.use_0x22 import check_base

ROOT = Path(__file__).resolve().parents[3]
INFO = ROOT / "experiments/two_channel/info.md"      # datasheet text


def metadata(names):
    """The 0x23 chip's info.yaml with this design's files, one-line description and pin names."""
    t = single.metadata()
    a, b = t.index('    - "project.v"'), t.index("# The pinout of your project.")
    t = t[:a] + "".join(f'    - "{n}"\n' for n in sorted(names, key=lambda n: (n != "project.v", n))) + "\n" + t[b:]
    t = edit(t, "# Interface 0x23, written by experiments/frame_unit/official.py.", "# Interface 0x24, written by experiments/two_channel/flow/official.py.")
    t = edit(t, "The tests are test/test_frame_unit.py;", "The tests are test/test_two_channel*.py;")
    t = edit(t, "Programmable protocol engine with hardware line coding, clock recovery and CRC for USB and Ethernet",
             "Two programmable protocol channels at once, with hardware line coding, CAN rules, CRC and 64-byte queues")
    line = {0: "_line_out_p", 1: "_line_out_n", 2: "_line_in"}
    for i in range(8):
        j = (i + 4) % 8                 # channel B sees the pins turned by four
        t = edit(t, f'uio[{i}]: "gpio[{i}]{line.get(i, "").replace("_", "/", 1)}"', f'uio[{i}]: "a{i}{line.get(i, "")}/b{j}{line.get(j, "")}"')
    return t


def configuration(sources):
    cfg = route.configure(json.loads((BASE / "src/config.json").read_text()), route.memories(sources))
    cfg["CLOCK_PERIOD"] = route.PERIOD
    return json.dumps(cfg, indent=2) + "\n"


def files():
    """Path to exact bytes, for every input that differs from the 0x22 chip."""
    sources = route.sources()
    out = {f"src/{n}": text.encode() for n, text in sources.items()}
    out["src/config.json"] = configuration(sources).encode()
    out["src/signoff.sdc"] = route.SIGNOFF.read_bytes()
    out["info.yaml"] = metadata(sources).encode()
    out["docs/info.md"] = INFO.read_bytes()
    out.update({f"{route.PLUGIN}/{p.name}": p.read_bytes() for p in (route.HERE / route.PLUGIN).iterdir() if p.is_file()})
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="write nothing")
    a = p.parse_args()
    check_base()
    want = files()
    if a.check:
        wrong = [n for n, raw in want.items() if not (ROOT / n).is_file() or (ROOT / n).read_bytes() != raw]
        if wrong: raise SystemExit("differs from its source: " + ", ".join(wrong))
    else:
        for n, raw in want.items():
            (ROOT / n).parent.mkdir(exist_ok=True); (ROOT / n).write_bytes(raw)
    print(json.dumps({n: hashlib.sha256(raw).hexdigest() for n, raw in sorted(want.items())}, indent=1))


if __name__ == "__main__":
    main()
