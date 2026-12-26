"""Replay recorded pin traffic in Icarus with the vendor SRAM model, on RTL or a gate netlist.

The Verilator benches record inputs and outputs on every clock. A second
simulator must then give the same outputs. Gate cells come from the pinned PDK.
"""
import argparse
import gzip
import hashlib
import json
import random
import subprocess
from pathlib import Path

from experiments.frame_unit import ethernet, rtl, usb
from experiments.frame_unit.chip import Chip, config
from tools.assembler import assemble

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / "evidence/E0042-sram-prefetch-screen/feasibility/verilog"


def vendor():
    """The IHP SRAM models, checked against the hashes locked for the 0x22 chip."""
    lock = json.loads((ROOT / "tools/production-profile.json").read_text())["model_sha256"]
    files = {n: gzip.decompress((MODELS / (n + ".gz")).read_bytes()) for n in lock}
    for n, raw in files.items():
        if hashlib.sha256(raw).hexdigest() != lock[n]: raise SystemExit("changed SRAM model: " + n)
    return files

BENCH = """`timescale 1ns/1ps
module bench;
  reg [55:0] rows [0:`N-1];
  reg clk = 1; reg [7:0] ui = 0, uio = 0; reg rst_n = 0;
  wire [7:0] uo, out, oe; integer i, bad = 0;
  tt_um_khangelani_protocol_emulator dut (
    .ui_in(ui), .uo_out(uo), .uio_in(uio), .uio_out(out), .uio_oe(oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  initial begin
    $readmemh("rows.hex", rows);
    for (i = 0; i < `N; i = i + 1) begin
      ui = rows[i][47:40]; uio = rows[i][39:32]; rst_n = rows[i][48];
      #4 clk = 0; #2 uio = rows[i][31:24]; #6 clk = 1; #4;
      if (i > 3 && {oe, out, uo} !== rows[i][23:0]) begin
        bad = bad + 1;
        if (bad < 6) $display("MISMATCH clock %0d got %h want %h", i, {oe, out, uo}, rows[i][23:0]);
      end
    end
    $display("REPLAY %0d clocks, %0d mismatches", i, bad);
    $finish;
  end
endmodule
"""


def usb_traffic():
    usb.enumerate_device(usb.Host(seed=7, jitter=3), address=93)


def usb_damage():
    h, rng = usb.Host(), random.Random(3)
    n = len(usb.cells(usb.data(usb.DATA0, bytes(8))))
    for i in rng.sample(range(8, n - 3), 6):
        def damage(s, i=i):
            s = list(s); s[i] = "K" if s[i] == "J" else "J"; return s
        assert h.setup(0, rng.randbytes(8), damage) is None


def ethernet_traffic():
    ethernet.run(seed=2, sizes=(60, 333), ppm=100, jitter=13.5)


def v1_programs():
    folder = ROOT / "programs/od128-sram-v1"
    for path in sorted(folder.glob("*.asm")):
        rng = random.Random(path.name)
        pins = [rng.getrandbits(8)]

        def line(t, drive):
            if rng.random() < .05: pins[0] ^= 1 << rng.randrange(8)
            return pins[0]
        c = Chip(line)
        words = [int(w, 16) if isinstance(w, str) else w for w in assemble(path.read_text())["words"]]
        c.load(words, config(20), tx1=rng.getrandbits(8), tx0=rng.getrandbits(8))
        for _ in range(4000): c.tick()
        c.close()


CASES = dict(usb=usb_traffic, usb_damage=usb_damage, ethernet=ethernet_traffic, v1=v1_programs)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", choices=CASES)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--netlist", type=Path, help="routed netlist without power pins (final/nl); needs --cells")
    p.add_argument("--cells", type=Path, nargs="*", default=[], help="PDK cell models")
    a = p.parse_args()
    a.out.mkdir(parents=True)
    Chip.record = []
    CASES[a.case]()
    (a.out / "rows.hex").write_text("\n".join(f"{x:014x}" for x in Chip.record))
    for name, raw in vendor().items(): (a.out / name).write_bytes(raw)
    (a.out / "bench.v").write_text(BENCH)
    files = [a.out / n for n in vendor()] + [a.out / "bench.v"]
    if a.netlist: files += [a.netlist, *a.cells]
    else: files += [a.out / "src" / n for n in rtl.write(a.out / "src")]
    subprocess.run(["iverilog", "-g2012", "-DFUNCTIONAL", f"-DN={len(Chip.record)}",
                    "-o", str(a.out / "sim"), *map(str, files)], check=True)
    out = subprocess.run(["vvp", "sim"], cwd=a.out, check=True, capture_output=True, text=True).stdout
    print(a.case, out.strip().splitlines()[-6:])
    raise SystemExit(0 if ", 0 mismatches" in out else 1)


if __name__ == "__main__":
    main()
