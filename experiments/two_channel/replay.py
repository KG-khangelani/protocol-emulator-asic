"""Replay recorded pin traffic of the two-channel chip in Icarus with the vendor SRAM model, on RTL or a gate netlist.

    python3 -m experiments.two_channel.replay CASE --out DIRECTORY [--netlist N --cells FILES]

As in experiments/frame_unit/replay.py: the Verilator benches record the pins on every clock, and
a second simulator must then give the same outputs. Gate cells come from the pinned PDK.
The clock stands still while rst_n is low, so every register starts unknown and the reset
has to work without a clock.
"""
import argparse
import random
import subprocess
import sys
import unittest
from pathlib import Path

from experiments.frame_unit.replay import ROOT, usb, vendor
from experiments.two_channel import both, can, rtl
from experiments.two_channel.chip import Board, config
from tools.assembler import assemble


BENCH = """`timescale 1ns/1ps
module bench;
  reg [55:0] rows [0:`N-1];
  reg clk = 0; reg [7:0] ui = 0, uio = 0; reg rst_n = 1;
  wire [7:0] uo, out, oe; integer i, bad = 0; reg clocked;
  tt_um_khangelani_protocol_emulator dut (
    .ui_in(ui), .uo_out(uo), .uio_in(uio), .uio_out(out), .uio_oe(oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));
  initial begin
    $readmemh("rows.hex", rows); #10;
    for (i = 0; i < `N; i = i + 1) begin
      ui = rows[i][47:40]; uio = rows[i][39:32]; rst_n = rows[i][48];
      #4 clk = 0; #2 uio = rows[i][31:24]; #6 clk = rst_n; #4;
      clocked = rst_n;
      if (oe !== rows[i][23:16] || clocked && {out, uo} !== rows[i][15:0]) begin
        bad = bad + 1;
        if (bad < 6) $display("MISMATCH clock %0d got %h want %h", i, {oe, out, uo}, rows[i][23:0]);
      end
    end
    $display("REPLAY %0d clocks, %0d mismatches", i, bad);
    $finish;
  end
endmodule
"""


def usb_and_ethernet():
    """USB enumeration and transfers on A during full-duplex Ethernet on B."""
    h, traffic = both.start(0, sizes=(60, 61, 200))
    both.talk(h, 4); traffic.stop = True; h.idle(30_000); traffic.check(); h.chip.close()


def damaged_usb():
    """Setup packets with one wrong cell, on channel B."""
    rng, bus = random.Random(3), usb.Bus(random.Random(1)); board = Board(None, bus)
    board.load(1, usb.firmware(), usb.CFG); board.start(1); h = both.UsbHost(board.port(1), bus, rng)
    n = len(usb.cells(usb.data(usb.DATA0, bytes(8))))
    for i in rng.sample(range(8, n - 3), 6):
        def damage(s, i=i):
            s = list(s); s[i] = "K" if s[i] == "J" else "J"; return s
        assert h.setup(0, rng.randbytes(8), damage) is None


def can_two_nodes():
    """Both channels are nodes of one bus with a third one, and some bits are wrong for everybody."""
    rng = random.Random(4); peer = can.Node(60.1); bus = can.Bus([peer])
    hits = {rng.randrange(90_000) // 60 for _ in range(4)}
    bus.damage = lambda t, level: level ^ (t // 60 in hits)
    c = can.join(bus, 1_000_000, (0, 1)); sent = {}
    for p in c.ports:
        sent[p] = [can.random_frame(rng) for _ in range(3)]
        for f in sent[p]: c.send(p, *can.as_sent(f))
    peer.queue += [can.random_frame(rng) for _ in range(3)]; c.run(130_000)
    a, b = c.ports
    assert not peer.queue and all(f in peer.got for p in c.ports for f in sent[p])
    assert all(f in c.got[b] for f in sent[a]) and all(f in c.got[a] for f in sent[b])
    a.close()


def old_programs():
    """Every program of the submitted chip, on A and B in turn, while its twin runs on the other channel."""
    folder = ROOT / "programs/od128-sram-v1"
    for k, path in enumerate(sorted(folder.glob("*.asm"))):
        rng = random.Random(path.name); pins = [rng.getrandbits(8)]

        def line(t, drive):
            if rng.random() < .05: pins[0] ^= 1 << rng.randrange(8)
            return pins[0]
        words = [int(w, 16) if isinstance(w, str) else w for w in assemble(path.read_text())["words"]]
        board = Board(line)
        for n in (0, 1): board.load(n, words, config(20), tx1=rng.getrandbits(8), tx0=rng.getrandbits(8))
        board.start(k % 2)
        for _ in range(4000): board.tick()
        board.close()


def tests(*names):
    """Tests that already exist. Together they use every new instruction, both ways of loading and all queues."""
    def run():
        sys.path.insert(0, str(ROOT / "test")); result = unittest.TestResult()
        unittest.defaultTestLoader.loadTestsFromNames(names).run(result)
        bad = result.errors + result.failures
        assert not bad and not result.skipped, bad or result.skipped
    return run


ADDED, MOVES, WIDE = "test_two_channel_additions.", "test_two_channel_moves.Words.test_", "test_two_channel_wide."
CASES = dict(
    usb_ethernet=usb_and_ethernet, usb_damage=damaged_usb, can=can_two_nodes, v1=old_programs,
    words=tests(ADDED + "Queue", *(ADDED + "Words.test_" + n for n in (
        "a_give_waits_for_room a_named_burst a_wait_keeps_the_loop parallel_output quad_spi_write_and_read unused_bits_fault").split()),
        *(MOVES + n for n in ("a_give_beside_a_received_byte exact_time_choice no_take_while_the_unit_sends receiver_off "
                              "the_host_goes_first the_place_for_the_end_of_a_frame_is_kept two_parts_in_one_move_fault").split())),
    live=tests(*(ADDED + "Live.test_" + n for n in (
        "a_chip_that_never_was_in_load_mode a_refused_byte_is_reported_and_forgotten both_start_in_one_clock "
        "load_mode_after_an_open queues_pins_and_marks_after_an_open").split()),
        WIDE + "Together.test_a_recorder_on_the_flashs_own_pins", WIDE + "Bus.test_the_other_channel_paints"),
    flash=tests(WIDE + "Together.test_a_recorder_beside_the_flash"))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("case", choices=CASES)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--netlist", type=Path, help="routed netlist without power pins (final/nl); needs --cells")
    p.add_argument("--cells", type=Path, nargs="*", default=[], help="PDK cell models")
    a = p.parse_args()
    a.out.mkdir(parents=True)
    Board.record = rows = []
    CASES[a.case]()
    Board.record = None
    (a.out / "rows.hex").write_text("\n".join(f"{x:014x}" for x in rows))
    for name, raw in vendor().items(): (a.out / name).write_bytes(raw)
    (a.out / "bench.v").write_text(BENCH)
    files = [a.out / n for n in vendor()] + [a.out / "bench.v"]
    if a.netlist: files += [a.netlist, *a.cells]
    else: files += [a.out / "src" / n for n in rtl.write(a.out / "src")]
    subprocess.run(["iverilog", "-g2012", "-DFUNCTIONAL", f"-DN={len(rows)}",
                    "-o", str(a.out / "sim"), *map(str, files)], check=True)
    out = subprocess.run(["vvp", "sim"], cwd=a.out, check=True, capture_output=True, text=True).stdout
    print(a.case, out.strip().splitlines()[-6:])
    raise SystemExit(0 if ", 0 mismatches" in out else 1)


if __name__ == "__main__":
    main()
