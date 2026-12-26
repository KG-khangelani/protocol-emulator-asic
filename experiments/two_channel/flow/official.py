"""Put the two-channel chip where the official Tiny Tapeout action looks for a project.

    python3 -m experiments.two_channel.flow.official --out DIRECTORY     # stage a copy anywhere
    python3 -m experiments.two_channel.flow.official                     # in place, throw-away CI checkout only

The repository keeps the submitted chip in src/. The action needs no change: LibreLane loads
librelane_plugin_two_channel from the project root, and src/config.json names its flow and both SRAMs.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil

from experiments.frame_unit import official as single
from experiments.two_channel.flow import route
from experiments.two_channel.rtl import edit
from tools.production_sram import verify

ROOT = Path(__file__).resolve().parents[3]
INFO = ROOT / "experiments/two_channel/info.md"      # datasheet text


def metadata(names):
    """The 0x23 candidate's info.yaml with this design's files, one-line description and pin names."""
    t = single.metadata()
    a, b = t.index('    - "project.v"'), t.index("# The pinout of your project.")
    t = t[:a] + "".join(f'    - "{n}"\n' for n in sorted(names, key=lambda n: (n != "project.v", n))) + "\n" + t[b:]
    t = edit(t, "Programmable protocol engine with hardware line coding, clock recovery and CRC for USB and Ethernet",
             "Two programmable protocol channels at once, with hardware line coding, CAN rules, CRC and 64-byte queues")
    line = {0: "_line_out_p", 1: "_line_out_n", 2: "_line_in"}
    for i in range(8):
        j = (i + 4) % 8                 # channel B sees the pins turned by four
        t = edit(t, f'uio[{i}]: "gpio[{i}]{line.get(i, "").replace("_", "/", 1)}"', f'uio[{i}]: "a{i}{line.get(i, "")}/b{j}{line.get(j, "")}"')
    return t


def configuration(files):
    cfg = route.configure(json.loads((ROOT / "src/config.json").read_text()), route.memories(files))
    cfg["CLOCK_PERIOD"] = route.PERIOD
    return json.dumps(cfg, indent=2) + "\n"


def stage(root, mock=False):
    verify()
    files = route.sources(mock)
    info, cfg = metadata(files), configuration(files)
    if root != ROOT:
        for n in ("src", "test", "docs"):
            shutil.copytree(ROOT / n, root / n, ignore=shutil.ignore_patterns("__pycache__"))
        for n in json.loads((ROOT / "tools/production-profile.json").read_text())["files_sha256"]:
            if "/" not in n: shutil.copyfile(ROOT / n, root / n)
        shutil.copyfile(ROOT / "LICENSE", root / "LICENSE")
    for n, text in files.items(): (root / "src" / n).write_text(text)
    (root / "src/config.json").write_text(cfg)
    (root / "info.yaml").write_text(info)
    route.copy_plugin(root)
    shutil.copyfile(INFO if INFO.exists() else ROOT / "experiments/frame_unit/info.md", root / "docs/info.md")
    staged = [root / "src" / n for n in files] + [root / n for n in ("src/config.json", "src/signoff.sdc", "info.yaml", "docs/info.md")]
    staged += [p for p in (root / route.PLUGIN).iterdir() if p.is_file()]
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(staged)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, help="stage here; default: this checkout, CI only")
    p.add_argument("--mock", action="store_true", help="stage the stand-in even if the real design exists")
    a = p.parse_args()
    if a.out:
        a.out.mkdir(parents=True)
    elif os.getenv("GITHUB_ACTIONS") != "true":
        raise SystemExit("in-place staging is for CI only; use --out")
    root = a.out.resolve() if a.out else ROOT
    record = stage(root, a.mock)
    (root / "two-channel-inputs.json").write_text(json.dumps(record, indent=1) + "\n")
    print(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()
