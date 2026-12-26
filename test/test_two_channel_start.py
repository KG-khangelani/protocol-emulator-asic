"""Start-up of the two-channel chip from any state, with and without a clock during reset. Needs Verilator.

Hosts exist that pulse rst_n while the clock stands still, or that only select the design.
Then the first clocks after the pulse have to reset the chip, and no pin may be driven before.
"""
import ctypes
import json
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel.board_start import RECORD, STARTS  # noqa: E402
from experiments.two_channel.chip import Asm, Board, build, config  # noqa: E402


class PowerUp(Board):
    """A chip whose registers and memories hold random bits. rst_n is high and the clock stands still."""
    def __init__(self, seed, *lines):
        super().__init__(*lines)
        self.close()
        lib = self.lib = ctypes.CDLL(str(build(shim="experiments/two_channel/start.cpp", flags=("--x-initial", "unique", "--x-assign", "unique"))))
        lib.chip_random.restype = ctypes.c_void_p
        lib.chip_tick.argtypes = lib.chip_still.argtypes = [ctypes.c_void_p] + [ctypes.c_uint] * 4
        lib.chip_still.argtypes = [ctypes.c_void_p] + [ctypes.c_uint] * 3
        lib.chip_free.argtypes = [ctypes.c_void_p]
        self.p, self.t = lib.chip_random(seed), 0

    def still(self, ui, uio, rst):
        """The enable bits, without a clock."""
        return self.lib.chip_still(self.p, ui, uio, rst) >> 16


def blink():
    """Both halves of the pins change all the time, and the received bytes come back changed."""
    a = Asm(); a.set(0x0F, 0x05, 0x0F); a.label("top"); a.set(0x0F, 0x0A, 0x0F); a.wait(7); a.set(0x0F, 0x05, 0x0F)
    a.take(0, "top"); a.give("top", "tx0"); a.goto("top")
    return a.build()


def use(b, rng):
    """Load both channels, run them with some bytes, and give what every pin did on every clock."""
    seen, tick = [], b.tick

    def watch(*a, **kw):
        r = tick(*a, **kw); seen.append((b.uo, *b.pins)); return r
    b.tick = watch
    for n in (0, 1): b.load(n, blink(), config(20), tx1=n + 1, tx0=n + 7)
    b.start(0)
    for _ in range(6):
        p = b.port(rng.randrange(2))
        for x in rng.randbytes(3): p.push(x)
        for _ in range(rng.randrange(60)): b.tick()
        while p.rx_count(): p.pop()
    return seen


@unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
class Start(unittest.TestCase):
    def after(self, b, seed):
        """The first two clocks reset the chip. From then on it is like any other one."""
        for _ in range(2):
            self.assertEqual(b.pins[1], 0, seed); b.tick(0, 0)
        clean = Board()
        for reg in (7, 14): self.assertEqual(b.read(reg), clean.read(reg), seed)
        self.assertEqual(clean.read(14) & 0xC0, 0)              # A is chosen and no program is ready
        self.assertEqual(use(b, random.Random(seed)), use(clean, random.Random(seed)), seed)
        clean.close(); b.close()

    def test_a_reset_pulse_without_a_clock(self):
        for seed in range(1, 60):
            rng = random.Random(seed); b = PowerUp(seed)
            for rst in (0, 1):
                for _ in range(8): self.assertEqual(b.still(rng.getrandbits(8), rng.getrandbits(8), rst), 0, seed)
            b.still(0, 0, 1); b.pins = (0, 0); self.after(b, seed)

    def test_a_reset_with_a_clock(self):
        for seed in range(1, 30):
            b = PowerUp(seed)
            for _ in range(1 + seed % 3): b.tick(seed & 255, 0, 0); self.assertEqual(b.pins[1], 0)
            self.after(b, seed)

    def test_a_running_chip_lets_go_at_once(self):
        for seed in range(1, 12):
            b = PowerUp(seed); b.still(0, 0, 0)
            for _ in range(2): b.tick(0, 0)
            use(b, random.Random(seed)); del b.tick
            self.assertEqual(b.pins[1], 255); self.assertEqual(b.still(b.ui, 0, 0), 0)
            self.assertEqual(b.still(b.ui, 0, 1), 0)
            b.pins = (0, 0); b.toggle = {"n": 0, "c": 0, "p": 0}; self.after(b, seed)

    def test_the_demo_board_software(self):
        """Every way in which Tiny Tapeout's software selects the chip, from 75 random states each, with its real pin order.

        While another project is selected, the multiplexer holds all inputs of this one low."""
        starts = json.loads(RECORD.read_text())["starts"]
        self.assertEqual(set(starts), set(STARTS))
        for name, events in starts.items():
            for seed in range(1, 76):
                b, pin, clocks = PowerUp(seed), {"ui_in": 0, "rst_n": 1, "clk": 0, "selected": 0, "board_oe": 0}, 0

                def look(kind=None):
                    on = pin["selected"]
                    r = b.lib.chip_still(b.p, on and pin["ui_in"], 255 * on, on and pin["rst_n"]) if kind != "tick" else \
                        b.lib.chip_tick(b.p, on and pin["ui_in"], 255 * on, 255 * on, on and pin["rst_n"])
                    if on: self.assertEqual((r >> 16, pin["board_oe"]), (0, 0), (name, seed))
                look()
                for kind, value in ((k, int(v)) for k, v in map(str.split, events)):
                    rise = kind == "clk" and value and not pin["clk"]
                    if kind != "run": pin[kind] = value; look()
                    for _ in range(min(value, 40) if kind == "run" else rise):
                        if pin["selected"]: look("tick"); clocks += 1
                self.assertTrue(pin["selected"] and pin["rst_n"] and clocks >= 40, name)
                self.assertEqual(b.lib.chip_still(b.p, 0x67, 0, 1) & 255, 0x24)
                if seed % 5: b.close(); continue
                clean = Board()
                self.assertEqual(use(b, random.Random(seed)), use(clean, random.Random(seed)), (name, seed))
                clean.close(); b.close()


if __name__ == "__main__":
    unittest.main()
