"""Every 0x23 frame-unit test again, on both channels of the 0x24 chip. Needs Verilator.

`Short` classes build the chip with the old 16-byte queues and run test_frame_unit.py as it
is. `Deep` classes use the real 64-byte queues. Four tests name a queue limit or a pin that
no channel drives; EDITS lists each changed expectation, and everything else stays the same.
"""
import inspect
import shutil
import sys
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "test")]

import test_frame_unit as old  # noqa: E402
from experiments.frame_unit import ethernet, usb  # noqa: E402
from experiments.two_channel.chip import one_channel  # noqa: E402

SHORT = {
    # The last place is kept for a byte that ends a frame.
    "test_empty_queue_command_and_reload_forget_marks": [("self.assertEqual(c.look(11) >> 3, 16)", "self.assertEqual(c.look(11) >> 3, 15)")],
}
DEEP = {
    # The same with 64 places. Selector 15 has the exact count.
    "test_empty_queue_command_and_reload_forget_marks": [
        ("for i in range(20): c.push(i)", "for i in range(80): c.push(i)"),
        ("self.assertEqual(c.look(11) >> 3, 16)", "self.assertEqual((c.look(11) >> 3, c.tx_count()), (31, 63))")],
    # Five unread SETUP packets of 11 bytes fit, not one.
    "test_full_queue_never_acknowledges_a_lost_packet": [
        ("self.assertEqual(h.setup(0, bytes(8)), usb.ACK)\n",
         "for _ in range(5): self.assertEqual(h.setup(0, bytes(8)), usb.ACK)\n"),
        ("self.assertEqual(mcu.take()[1:9], bytes(8))\n",
         "for _ in range(5): self.assertEqual(mcu.take()[1:9], bytes(8))\n")],
    # A longer frame, and the same limits 48 byte times later.
    "test_ethernet_overflow_never_joins_frames": [
        ("(8, 14, 15, 16, 17, 20, 40, 100)", "(8, 62, 63, 64, 65, 68, 80, 140)"),
        ("ethernet.frame(rng, 60)", "ethernet.frame(rng, 130)"),
        ("if stop <= 14:", "if stop <= 62:"), ("if stop >= 17:", "if stop >= 65:")],
}
# A pin that channel B does not drive shows channel A's idle value.
TURNED = {
    "test_v1_programs_are_edge_identical": [
        ("(new.uo, *new.drive), (r[\"uo_out\"], r[\"uio_out\"], r[\"uio_oe\"])",
         "(new.uo, new.drive[0] & new.drive[1], new.drive[1]), (r[\"uo_out\"], r[\"uio_out\"] & r[\"uio_oe\"], r[\"uio_oe\"])")],
}


def edited(name, changes):
    """The old test with these texts replaced. Each must be there exactly once."""
    text = textwrap.dedent(inspect.getsource(getattr(old.FrameUnit, name)))
    for before, after in changes:
        assert text.count(before) == 1, (name, before)
        text = text.replace(before, after)
    space = {}
    exec(compile(text, f"{name} edited", "exec"), vars(old), space)
    return space[name]


def on(channel, depth_bits, changes):
    """The old test class, with every chip replaced by one channel of a new chip."""
    class Legacy(old.FrameUnit):
        @classmethod
        def setUpClass(cls):
            cls.kept = [(m, m.Chip) for m in (old, usb, ethernet)]
            for m, _ in cls.kept: m.Chip = one_channel(channel, depth_bits=depth_bits)

        @classmethod
        def tearDownClass(cls):
            for m, chip in cls.kept: m.Chip = chip
    for name, pairs in changes.items(): setattr(Legacy, name, edited(name, pairs))
    return unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")(Legacy)


ShortA, ShortB = on(0, 4, SHORT), on(1, 4, SHORT | TURNED)
DeepA, DeepB = on(0, 6, DEEP), on(1, 6, DEEP | TURNED)
for _name in ("ShortA", "ShortB", "DeepA", "DeepB"):
    globals()[_name].__name__ = globals()[_name].__qualname__ = _name


if __name__ == "__main__":
    unittest.main()
