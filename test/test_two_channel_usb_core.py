"""The USB keyboard on a host that somebody else wrote. Needs Verilator, and a network for the first run.

Judge: nand2mario's usb_hid_host, unmodified, with both of its engines. It resets the bus, reads the
descriptors, sets address and configuration, asks for boot reports and gives the keys to its user.
"""
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel import usb_keyboard as kb  # noqa: E402
from experiments.two_channel.chip import Board  # noqa: E402
from experiments.two_channel.third_party import fetch  # noqa: E402
from experiments.two_channel.usb_core import KEYBOARD, Socket  # noqa: E402
from experiments.two_channel.usb_keyboard import MS, Desk, Keyboard, letters  # noqa: E402

ADDRESS, CONFIGURE, IDLE, BOOT = (b"\0\5\1", b"\0\t\1", b"\x21\n\0", b"\x21\x0b\0")


class OtherHost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("verilator"): raise unittest.SkipTest("Verilator is not installed")
        try: fetch("usb_hid_host")
        except OSError as e: raise unittest.SkipTest(f"no network: {e}")

    def session(self, engine, channel, ppm, requests):
        """Plug in, wait until the host knows the keyboard, then type. ppm: how much faster the host's clock is."""
        line, k = Socket(engine, ppm), Keyboard(); self.addCleanup(line.close)
        board = Board(*((None, line) if channel else (line, None))); self.addCleanup(board.close)
        board.load(channel, kb.firmware(), kb.CFG); board.start(channel)
        desk = Desk(board, {channel: k.run()})
        for _ in range(1000): desk.tick()
        self.assertGreater(line.plug(), 90)                    # the host gives the device time before the first reset

        def wait(done, limit):
            for _ in range(limit * 4):
                if done(): return
                for _ in range(MS // 4): desk.tick()
                line.state()
            self.fail(f"nothing after {limit} ms: {line.state()} {[r.hex() for r in k.seen]}")
        wait(lambda: k.configured and any(r[:3] == BOOT for r in k.seen), 250)
        self.assertEqual([r[:3] for r in k.seen if not r[0] & 0x80], requests)
        self.assertEqual(k.protocol, 0)
        k.type("Hi"); wait(lambda: len(line.got) >= 4, 80)
        self.assertEqual(letters(line.got), "Hi"); self.assertEqual(line.got[1::2], [bytes(8)] * 2)
        s = line.state()
        self.assertEqual((s.slots, s.kind, s.error, s.full_speed, s.reports, line.fights), (1, KEYBOARD, 0, 0, 4, 0))

    def test_processor_with_a_usb_stack_fast(self): self.session("full", 0, 15_000, [ADDRESS, CONFIGURE, IDLE, BOOT])
    def test_processor_with_a_usb_stack_slow(self): self.session("full", 1, -15_000, [ADDRESS, CONFIGURE, IDLE, BOOT])
    def test_small_sequencer_fast(self): self.session("small", 1, 15_000, [ADDRESS, CONFIGURE, BOOT])
    def test_small_sequencer_slow(self): self.session("small", 0, -15_000, [ADDRESS, CONFIGURE, BOOT])


if __name__ == "__main__":
    unittest.main()
