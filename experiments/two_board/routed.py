"""Simulate the finished image file in place of its Verilog sources.

    python3 -m experiments.two_board routed --suite full --out build/two_board/routed-full

IceStorm turns the bits of shared.bin back into logic cells, wires, RAM blocks and pins. So this also
checks synthesis, placement, routing and packing. It has no delays: timing is nextpnr's report.
"""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from experiments.frame_board import build, sim


def swap(pattern, new, text, count):
    text, n = re.subn(pattern, new, text, flags=re.M)
    assert n == count, (pattern, n)
    return text


def model(_=None, images=build.ROOT / "build/two_board"):
    image = images / json.loads((images / "images.json").read_text())["shared"]["file"]
    work = images / "routed" / hashlib.sha256(image.read_bytes()).hexdigest()[:16]
    if (work / "obj/libtop.so").exists(): return work / "obj/libtop.so"
    work.mkdir(parents=True, exist_ok=True)
    (work / "pins.pcf").write_text("\n".join(re.findall(r"^set_io .*", build.PCF.read_text(), re.M)).replace("-nowarn ", "") + "\n")
    subprocess.run(["iceunpack", image, work / "image.asc"], check=True)
    text = subprocess.run(["icebox_vlog", "-s", "-c", "-d", "sg48", "-n", "tt_fpga_top", "-p", work / "pins.pcf", work / "image.asc"],
                          check=True, capture_output=True, text=True).stdout
    # Four changes of form for Verilator: real inout pins, no second declaration of the ports, no empty RAM contents.
    text = swap(r"input \[7:0\] \\uio ", "inout [7:0] uio ", text, 1)
    text = swap(r"assign \\uio\[(\d)\]  = (\w+ \? \w+ : 1'bz;)", r"assign uio[\1] = \2", text, 4)
    text = swap(r"^(wire .*?)(?:\b(?:clk|rst_n), |, (?:clk|rst_n)(?=;))", r"\1", text, 2)
    text = swap(r",\s*\.INIT_\w\(256'h0{64}\)", "", text, 96)
    (work / "top.v").write_text(text)
    r = subprocess.run(["verilator", "--cc", "--build", "-j", "2", "-O3", "--lib-create", "top", "-Wno-fatal", "-Wno-lint",
                        "--pins-inout-enables", "--top-module", "tt_fpga_top", "-CFLAGS", "-fPIC -O2", "--Mdir", work / "obj",
                        work / "top.v", sim.HERE / "sim_shim.cpp", sim.HERE / "sim_cells.v"], capture_output=True, text=True)
    if r.returncode: raise SystemExit(r.stdout[-3000:] + r.stderr[-3000:])
    return work / "obj/libtop.so"
