"""Start-up of the two-channel chip from any state, with and without a clock during reset. Needs Verilator.

Hosts exist that pulse rst_n while the clock stands still, or that only select the design.
Then the first clocks after the pulse have to reset the chip, and no pin may be driven before.
"""
import ctypes
import json
import random
import re
import shutil
import sys
import types
import unittest
from unittest import mock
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


class DemoBoard:
    """What the listing on the project page uses of the board's MicroPython object `tt`, around a chip with random state.
    Two drivers on one pin are an error. A pin that nobody drives has a random level, except ui_in, which then
    follows the board's switches, all off. After the Commander app was used, enable() gives no clock. With settings
    that the app saved, enable() sets the mode in which the switches drive ui_in."""
    HOW = "plain", "after the app", "saved settings"

    def __init__(self, seed, how="plain"):
        self.chip, self.rng, self.t, self.how = PowerUp(seed), random.Random(seed), 0, how
        self.ui, self.level, self.oe, self.running, self.seen, self.rst, self.mode = 0, 0, 0, False, [], 1, "switches"
        def port(get, put=None): return type("Port", (), {"value": property(get, put)})()
        def put(name): return lambda _, v: (setattr(self, name, v), self.look())
        self.ui_in = port(None, put("ui")); self.uio_in = port(None, put("level")); self.uio_oe_pico = port(None, put("oe"))
        self.uo_out = port(lambda _: self.look() & 255); self.uio_out = port(lambda _: self.look() >> 8 & 255)
        self.shuttle = types.SimpleNamespace(tt_um_khangelani_protocol_emulator=self)

    def look(self, tick=False):
        chip, rst, ui, uio = self.chip, self.rst, self.ui * (self.mode == "board"), self.level & self.oe | self.rng.getrandbits(8) & ~self.oe
        r = chip.lib.chip_still(chip.p, ui, uio, rst)
        out, oe = r >> 8 & 255, r >> 16
        assert not oe & self.oe, "the board and the chip drive the same pin"
        uio = uio & ~oe | out & oe
        r = chip.lib.chip_tick(chip.p, ui, uio, uio, rst) if tick else chip.lib.chip_still(chip.p, ui, uio, rst)
        self.t += tick
        return r

    def enable(self):
        self.reset_project(True); self.reset_project(False)
        if self.how != "after the app": self.clock_project_PWM(60_000_000, 50)
        if self.how == "saved settings": self.mode = "switches"

    def reset_project(self, on): self.rst = int(not on); self.look()

    def clock_project_stop(self): self.running = False

    def clock_project_once(self):
        assert not self.running
        self.look(tick=True)

    def clock_project_PWM(self, hertz, clocks=400_000):
        assert hertz == 60_000_000
        self.running = True; self.seen = [self.look(tick=True) >> 8 for _ in range(clocks)]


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
        """Four ways in which Tiny Tapeout's software selects the chip, from 75 random states of its own each, with the
        real pin order. Every one of the 300 then runs like a clean chip.

        While another project is selected, the multiplexer holds all inputs of this one low."""
        starts = json.loads(RECORD.read_text())["starts"]
        self.assertEqual(set(starts), set(STARTS))
        for i, (name, events) in enumerate(starts.items()):
            for seed in range(75 * i + 1, 75 * i + 76):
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
                    for _ in range(value if kind == "run" else rise):
                        if pin["selected"]: look("tick"); clocks += 1
                self.assertTrue(pin["selected"] and pin["rst_n"] and clocks >= 40, name)
                self.assertEqual(b.lib.chip_still(b.p, 0x67, 0, 1) & 255, 0x24)
                clean = Board()
                self.assertEqual(use(b, random.Random(seed)), use(clean, random.Random(seed)), (name, seed))
                clean.close(); b.close()

    def test_the_listing_on_the_project_page(self):
        """Run it as it is printed, then measure both pins."""
        listing = re.search(r"```python\n(.*?)```", (ROOT / "experiments/two_channel/info.md").read_text(), re.S)[1]
        for seed, how in enumerate(2 * DemoBoard.HOW):
            tt, printed = DemoBoard(seed + 1, how), []
            mode = types.SimpleNamespace(RPMode=types.SimpleNamespace(ASIC_RP_CONTROL="board"))
            with mock.patch.dict(sys.modules, {"ttboard": types.ModuleType("ttboard"), "ttboard.mode": mode}):
                exec(listing, {"tt": tt, "print": printed.append})
            self.assertEqual((tt.mode, printed), ("board", ["0x24"]))
            for pin, hertz in ((0, 500), (4, 1000)):
                self.assertTrue(all(x >> 8 + pin & 1 for x in tt.seen))
                rises = [i for i, (a, b) in enumerate(zip(tt.seen, tt.seen[1:])) if ~a & b & 1 << pin]
                self.assertGreater(len(rises), 2)
                self.assertEqual({b - a for a, b in zip(rises, rises[1:])}, {60_000_000 // hertz})
            self.assertTrue(all(x >> 8 == 0x11 for x in tt.seen))
            tt.chip.close()


if __name__ == "__main__":
    unittest.main()
