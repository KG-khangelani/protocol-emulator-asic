# SPDX-License-Identifier: Apache-2.0
"""Raw-word mutations and sampled-edge controls for the relative arrival codes."""
from collections import deque
from copy import copy, deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.arrival import certificate, decode, firmware
from tools.od128_sim import Od128Chip


def edge(chip, inputs=0, *, ui=0):
    # The other six pins see the preceding outputs, with no additional delay.
    return chip.tick(ui_in=ui, uio_in=chip.outputs(0)["uio_out"] | inputs)


def armed(program, idle=6):
    chip = Od128Chip()
    chip.load_program(program.image)
    for _ in range(idle):
        edge(chip)
    edge(chip, 1)  # A single raw START sample at -1.
    return chip


def observe(chip, duration, limit=16):
    # Fork the current execution without changing its state. All branches
    # share the immutable, already read-back program. No runtime SRAM writes.
    trial = copy(chip)
    for i in range(limit+1):
        pins = edge(trial, 2 if i < duration else 0)
        state = pins["uo_out"] >> 6
        if state == 3:
            raise ValueError("fault during trial")
        if state == 2:
            pc = edge(trial, ui=0x66)["uo_out"]
            if pins != edge(trial):
                raise ValueError("unstable terminal outputs after reading PC")
            return i, pc, pins["uio_out"], pins["uio_oe"]
    return None


class ArrivalTests(unittest.TestCase):
    def test_full_second_partition_and_all_carry_lengths(self):
        program = firmware.second()
        result = certificate.certify(program)
        table = decode.layout(program)
        self.assertEqual((len(program.image["words"]), len(table.bins), table.period, table.hold),
                         (128, 3392, 50_000_000, 9))
        self.assertEqual(result["carries_by_bit"], [32, 16, 8, 4, 2, 1])
        self.assertEqual((result["observed_ticks"], result["blind_ticks"]), (49_999_744, 256))
        self.assertEqual((result["min_width"], result["max_width"]), (14733, 14741))
        tick, longest = 0, []
        for i, bucket in enumerate(table.bins):
            count, slot = divmod(i, 53)
            gap = 0
            if not slot and count:
                k = next(bit for bit in range(6) if count & (1 << bit))
                gap = (3, 4, 6, 6, 8, 8)[k]
            if gap == 8:
                longest.append(tick)
            width = 14733 if not slot else (14741 if slot <= 33 else 14740)
            self.assertEqual(bucket.code, (23+2*slot, count))
            self.assertEqual((bucket.lo, bucket.first, bucket.hi), (tick, tick+gap, tick+gap+width-1))
            self.assertEqual(table.pins(bucket.pc, count << 2, 252), bucket)
            self.assertEqual(table.lookup(tick), bucket.code)
            self.assertEqual(table.sample(tick), tick+gap)
            self.assertEqual(table.halt(tick), tick+gap+3)
            tick += gap+width
            self.assertEqual(table.lookup(tick-1), bucket.code)
        self.assertEqual(tick, 50_000_000)
        self.assertEqual(longest, [12_499_994, 24_999_996, 37_499_998])
        self.assertEqual(table.lookup(tick), (7, 63))
        self.assertEqual(table.halt(None), 50_000_008)
        self.assertIsNone(table.decode((7, 63)))
        self.assertNotEqual(table.bins[0].code, table.bins[16].code)
        self.assertEqual(table.bins[0].pc & 31, table.bins[16].pc & 31)

    def test_first_last_and_overflow_around_one_wait(self):
        # A second program adds 62 windows. Its first boundary has no blind tick.
        for program, after in ((firmware.baseline(), 3), (firmware.straight(), 4)):
            table = decode.layout(program)
            self.assertEqual(table.hold, 1)
            chip = armed(program)
            self.assertEqual(observe(chip, 1), (3, 2, 0, 0))
            for _ in range(65535):
                edge(chip)
            self.assertEqual(observe(chip, 1), (3, 2, 0, 0))
            edge(chip)
            self.assertEqual(observe(chip, 1), (2 if after == 3 else 3, after, 0, 0))
        self.assertEqual(table.lookup(4_128_767), (126, 0))
        self.assertEqual(table.lookup(4_128_768), (127, 0))

    def test_every_onset_with_short_windows(self):
        # Same 128-word structure, all 63 carry paths, one clock per STOP window.
        program = firmware.ladder(53, 1, 6, padding=(0, 0, 1, 0, 1, 0))
        table = decode.layout(program)
        self.assertEqual(table.period, 3648)
        chip = armed(program)
        for tick in range(table.period+2):
            pc, count = table.lookup(tick)
            self.assertEqual(observe(chip, 9), (table.halt(tick)-tick, pc, count << 2, 252))
            if tick < table.period and table.sample(tick)-tick == 8:
                self.assertEqual(observe(chip, 8, table.period), (table.halt(None)-tick, 7, 252, 252))
            edge(chip)
        self.assertEqual(observe(chip, 0), (6, 7, 252, 252))

    def test_wrap_tails_and_missing_stop(self):
        for program in (firmware.ladder(63, 1, wrap=True), firmware.ladder(4, 1, 5, wrap=True)):
            table = decode.layout(program)
            chip = armed(program)
            self.assertTrue(table.wrap)
            self.assertIsNone(table.lookup(None))
            self.assertIsNone(table.halt(None))
            for tick in range(table.period*3):
                pc, count = table.lookup(tick)
                self.assertEqual(observe(chip, table.hold),
                                 (table.halt(tick)-tick, pc, count << 2, table.mask))
                edge(chip)
            self.assertIsNone(observe(chip, 0, 2*table.period))
        medium = decode.layout(firmware.ladder(32, 55, 5, wrap=True))
        self.assertEqual((medium.period, medium.hold), (56446, 8))
        self.assertEqual(medium.bins[0], (21, 0, -7, 54, 0))
        self.assertEqual(medium.sample(56439), 56446)
        self.assertEqual(medium.lookup(56445), medium.lookup(0))

    def test_feedback_latency_boundary(self):
        program = firmware.ladder(3, 1, 3)
        self.assertEqual(certificate.certify(program)["max_extra_feedback_ticks"], 2)
        for delay in range(4):
            chip = armed(program)
            history = deque([0]*(delay+1))
            levels = []
            for _ in range(55):
                pins = chip.tick(uio_in=history.popleft())
                history.append(pins["uio_out"])
                if not levels or levels[-1] != pins["uio_out"] >> 2:
                    levels.append(pins["uio_out"] >> 2)
            if delay <= 2:
                self.assertEqual(levels, list(range(8)))
                self.assertEqual(observe(chip, 0), (0, 4, 28, 28))
            else:
                self.assertEqual(levels, [0, 1, 2, 4, 5, 6])
                with self.assertRaises(ValueError):
                    decode.layout(program).pins(4, pins["uio_out"], pins["uio_oe"])

    def test_reset_and_repeated_start_wait(self):
        program = firmware.ladder(2, 1, 2)
        chip = armed(program, idle=65542)
        self.assertEqual(observe(chip, 1), (3, 11, 0, 12))
        for _ in range(30):
            edge(chip)
        self.assertEqual(observe(chip, 0), (0, 3, 12, 12))
        self.assertEqual(chip.tick(rst_n=0)["uio_oe"], 0)
        chip.load_program(program.image)
        for _ in range(5):
            edge(chip)
        edge(chip, 1)
        self.assertEqual(observe(chip, 1), (3, 11, 0, 12))

    def test_rehashed_mutations(self):
        base = firmware.baseline()
        before = deepcopy(base)
        self.assertEqual(certificate.mutations(base), dict(tested=128, rejected=128))
        self.assertEqual(base, before)
        for pc, mask in ((0, 1), (1, 1 << 26), (3, 1), (7, 1), (8, 4), (9, 1 << 24),
                         (20, 1 << 10), (21, 1), (22, 1), (23, 1), (126, 1 << 16)):
            with self.subTest(pc=pc):
                p = deepcopy(firmware.second())
                words = p.image["words"]
                words[pc] = f"{int(words[pc], 16) ^ mask:08x}"
                data = b"".join(int(w, 16).to_bytes(4, "little") for w in words)
                p.image["binary_sha256"] = sha256(data).hexdigest()
                with self.assertRaises(ValueError):
                    certificate.certify(p)

    def test_invalid_configuration_and_terminal_codes(self):
        for args in ((True, 1), (64, 1), (3, 0), (1, 65537), (2, [1]), (1, 1, 7), (54, 1, 6)):
            with self.assertRaises(ValueError):
                firmware.ladder(*args)
        table = decode.layout(firmware.second().image)
        for pair in ((7, 62), (21, 0), (23, 64), (True, 0), (127, -1)):
            with self.assertRaises(ValueError):
                table.decode(pair)
        with self.assertRaises(ValueError):
            table.lookup(-1)
        with self.assertRaises(ValueError):
            table.pins(23, 0, 0)


if __name__ == "__main__":
    unittest.main()
