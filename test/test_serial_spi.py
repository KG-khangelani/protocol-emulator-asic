# SPDX-License-Identifier: Apache-2.0
"""Independent public timing checks for serial classification followed by SPI."""
from hashlib import sha256
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.serial import majority_table, parity_table
from experiments.resident_io.traces import Trace
from experiments.serial_spi import proof
from experiments.serial_spi.firmware import compile_bridge
from tools.assembler import program_bytes

IDLE = 0x84
WIDTHS = (15, 16, 16, 15) * 4


def serial(symbol, bits, period):
    data = format(symbol, f"0{bits}b")[::-1]
    return [4 + 128*int(b) for b in "0"+data+"1" for _ in range(period)]


def transfer(request, reply):
    """Send the correct MOSI bit exclusively at high age 2."""
    raw, outputs = [], [(16, 16)] * 4
    for i, (low, high) in enumerate(zip(WIDTHS[::2], WIDTHS[1::2])):
        data = (request >> (7-i)) & 1
        for tick in range(low+high):
            mosi = data if tick == low+2 else 1-data
            raw.append(128 | 2*mosi | int(tick >= low))
        miso = (reply >> (7-i)) & 1
        outputs.extend([(16 + 8*miso, 24)] * (low+high))
    # Last drive ends at end+4, DONE occupies end+19, then release.
    return raw + [128]*16 + [IDLE]*10, outputs + [(16, 16)]*15 + [(32, 32)] + [(0, 0)]*6


class ServiceTests(unittest.TestCase):
    def listen(self, program):
        trace = Trace()
        trace.load("one-load", program.image)
        self.assertTrue(all(p.value == p.oe == 0 for p in trace.run([IDLE]*6)))
        return trace

    def classify(self, trace, symbol, bits=9, period=16):
        rows = trace.run(serial(symbol, bits, period) + [IDLE]*6)
        ready = (bits+1)*period + period//2 + 4
        self.assertEqual([(r.value, r.oe) for r in rows],
                         [(0, 0)]*ready + [(16, 16)]*(len(rows)-ready))

    def exchange(self, trace, request, reply):
        raw, expected = transfer(request, reply)
        for i, pins in enumerate(raw):
            selector = {sum(WIDTHS)+19: 0x62, sum(WIDTHS)+20: 0x63}.get(i, 0)
            row = trace.edge(pins, ui=selector)
            self.assertEqual((row.value, row.oe), expected[i], i)
            if selector:
                self.assertEqual(row.status, request if selector == 0x62 else 1)
            else:
                self.assertLess(row.status >> 6, 2)

    def test_abort_at_last_sample_then_retry_and_change_class(self):
        trace = self.listen(compile_bridge(yes=0x96, no=0x69))
        self.classify(trace, 0x101)
        raw, expected = transfer(0x52, 0x96)
        for cut in (5, sum(WIDTHS[:-1])+2):
            rows = trace.run(raw[:cut])
            self.assertEqual([(r.value, r.oe) for r in rows], expected[:cut])
            recovery = trace.run([raw[cut-1] | 4]*4 + [IDLE]*3)
            self.assertTrue(all(r.oe == r.value == 16 for r in recovery[5:]))
            # The interrupted final SAMPLE can set valid without DONE.
            last = trace.edge(IDLE, ui=0x63)
            self.assertEqual((last.value, last.oe, last.status), (16, 16, int(cut != 5)))
        self.exchange(trace, 0xef, 0x96)
        self.classify(trace, 0x100)
        self.exchange(trace, 0x23, 0x69)

    def test_non_symmetric_predicate_at_two_serial_rates(self):
        table = (0, 1, 0, 0, 0, 0, 0, 0)
        for period in (8, 434):
            with self.subTest(period=period):
                trace = self.listen(compile_bridge(table, period=period))
                for symbol, reply in ((1, 0xa5), (4, 0x3c)):
                    self.classify(trace, symbol, 3, period)
                    self.exchange(trace, 0x9f, reply)

    def test_old_select_timeout_expires_inside_stop_cell(self):
        trace = self.listen(compile_bridge(period=434, original=True))
        rows = trace.run(serial(0, 9, 434))
        self.assertEqual([i for i, r in enumerate(rows) if r.oe == 64], [4643, 4644])
        self.assertFalse(rows[-1].oe)

    def test_stuck_serial_low_across_break_retry(self):
        trace = self.listen(compile_bridge())
        rows = trace.run([4]*66000 + [IDLE]*10)
        self.assertEqual([(i, r.oe, r.value) for i, r in enumerate(rows) if r.oe or r.value],
                         [(171, 64, 64)])
        self.assertFalse(any(r.halted for r in rows))
        self.classify(trace, 1)
        self.exchange(trace, 0xb2, 0x3c)

    def test_safety_boundaries_at_the_pins(self):
        for stimulus, start, bound in (([128]*14 + [129]*30, 14, 22), ([128]*7 + [IDLE]*12, 7, 6)):
            trace = self.listen(compile_bridge())
            self.classify(trace, 0)
            rows = trace.run(stimulus)[start:]
            self.assertTrue(rows[bound-2].oe & 8)
            self.assertTrue(all(not r.oe & 8 for r in rows[bound-1:]))

    def test_invalid_inputs_and_expanded_capacity(self):
        for kwargs in (dict(table=()), dict(table=(0, 1, 1)), dict(table=(0, 2)),
                       dict(yes=True), dict(no=-1), dict(yes=256), dict(no=1.0),
                       dict(period=7), dict(period=15), dict(period=65538)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                compile_bridge(**kwargs)
        # The serial predicate by itself fits, the two full service arms overflow.
        with self.assertRaisesRegex(ValueError, "128 words"):
            compile_bridge(majority_table())

    def test_proof_requires_the_declared_image(self):
        program = compile_bridge()
        self.assertEqual(len(program_bytes(proof._image(program))), 4*126)
        data = program_bytes(program.image)[:-4]
        short = dict(program.image, words=program.image["words"][:-1],
                     binary_sha256=sha256(data).hexdigest())
        for wrong in (program._replace(image=short), compile_bridge(period=18),
                      compile_bridge(tuple(1-x for x in parity_table()))):
            with self.assertRaisesRegex(ValueError, "126-word"):
                proof._image(wrong)


if __name__ == "__main__":
    unittest.main()
