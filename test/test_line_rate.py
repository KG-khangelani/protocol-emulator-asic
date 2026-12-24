# SPDX-License-Identifier: Apache-2.0
"""Falsify Manchester timing, CRC, restart, and feedback assumptions."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.line_rate.frame import compile_frame, frame_bytes, manchester
from experiments.line_rate.oracle import crc_register, decode, frame_oracle, frame_pair, serve
from experiments.line_rate.pipeline import compile_byte
from experiments.line_rate.timing import parse
from experiments.resident_io.traces import Trace


class ManchesterTests(unittest.TestCase):
    def test_frame_fields_and_residue(self):
        payload = b"\x55"*46
        encoded = frame_bytes(payload)
        self.assertEqual(encoded[:22], bytes.fromhex("55"*7+"d5"+"ff"*6+"fe"+"ff"*5+"88b5"))
        self.assertEqual(encoded[-4:], bytes.fromhex("b5216a6a"))
        self.assertEqual(crc_register(encoded[8:]), 0xc704dd7b)
        samples = [int(v) for v in manchester(encoded) for _ in range(2)]
        self.assertEqual(frame_oracle(samples, payload), encoded)
        samples[-4:] = [s ^ 1 for s in samples[-4:]]
        with self.assertRaisesRegex(ValueError, "FCS"):
            frame_oracle(samples, payload)
        samples[0] ^= 1
        with self.assertRaisesRegex(ValueError, "edge placement"):
            frame_oracle(samples, payload)

    def test_polarity_and_truncation(self):
        samples = [0, 0, 1, 1, 1, 1, 0, 0]
        self.assertEqual(decode(samples, 2), [1, 0])
        self.assertEqual(decode(samples, 2, ethernet=False), [0, 1])
        with self.assertRaisesRegex(ValueError, "truncated"):
            decode(samples[:-1], 2)

    def test_bad_inputs(self):
        for data in (bytes(45), bytes(47), bytearray(46)):
            with self.assertRaises(ValueError):
                compile_frame(data)
        for source in (bytes(6), b"\xff"*6, bytes(5)):
            with self.assertRaises(ValueError):
                compile_frame(bytes(46), source=source)
        for bad in (True, -1, 256, "0"):
            with self.assertRaises(ValueError):
                compile_byte(payload=bad)

    def test_dynamic_byte_and_slot_independence(self):
        for ethernet, size in ((True, 127), (False, 123)):
            image = compile_byte(ethernet=ethernet).image
            self.assertEqual(len(image["words"]), size)
            self.assertEqual(image["words"], compile_byte(ethernet=ethernet, payload=0).image["words"])
            self.assertFalse(any(i["opcode"].startswith("SHIFT") for i in image["instructions"]))
            trace = Trace()
            trace.load("hello", image)
            for value in (0, 1, 0x81, 0xa5, 0x69, 0xff):
                self.assertEqual(serve(trace, value, ethernet=ethernet), value)

    def test_delayed_and_missing_readback(self):
        trace = Trace()
        trace.load("test", compile_byte().image)
        for option, value in (("stuck", 0), ("delayed", 0x52), ("direct", 0xa5)):
            self.assertEqual(serve(trace, 0xa5, feedback=option), value)

    def test_overflow_then_slot_reuse(self):
        data = b"\x69"*46
        with self.assertRaisesRegex(ValueError, "131 words"):
            compile_frame(data)
        schedule = compile_frame(data, bursts=True)
        self.assertEqual((len(schedule.image["words"]), schedule.params["bursts"]), (106, 94))
        self.assertEqual(frame_pair(Trace(), "test", schedule, data), frame_bytes(data))

    def test_gpio_restart(self):
        data = b"\x55"*46
        p = compile_frame(data)
        self.assertEqual((len(p.image["words"]), p.params["bursts"]), (111, 0))
        self.assertEqual(frame_pair(Trace(), "test", p, data), frame_bytes(data))

    def test_constant_trigger_waits_for_low(self):
        trace = Trace()
        trace.load("hold", compile_frame(bytes(46)).image)
        trace.run([0]*6)
        observed = trace.run([8]*6000)
        self.assertEqual(sum(r.oe for r in observed), 2304)
        self.assertTrue(all(not r.halted for r in observed))
        trace.run([0]*12)
        observed = trace.run([8]+[0]*2687)
        self.assertEqual(sum(r.oe for r in observed), 2304)

    def test_trigger_separation_boundary(self):
        # A pulse during the final low check follows a different control
        # path than either an earlier, missed pulse or a legal new request.
        for fill, bursts in ((0x55, False), (0x69, True)):
            data = bytes([fill])*46
            p = compile_frame(data, bursts=bursts)
            for spacing in (2686, 2687, 2688):
                with self.subTest(fill=fill, spacing=spacing):
                    trace = Trace()
                    trace.load("gap", p.image)
                    trace.run([0]*6)
                    rows = trace.run([8]+[0]*(spacing-1)+[8]+[0]*2687)
                    starts = [4, 2692] if spacing == 2688 else [4]
                    for start in starts:
                        samples = [r.value for r in rows[start:start+2304]]
                        self.assertEqual(frame_oracle(samples, data), frame_bytes(data))
                    for tick, row in enumerate(rows):
                        active = any(start <= tick < start+2304 for start in starts)
                        self.assertEqual(row.oe, int(active), tick)
                        self.assertEqual(row.halted, spacing == 2687 and tick >= 2690, tick)
                        if not active:
                            self.assertEqual(row.value, 0, tick)

    def test_timing_requires_complete_reports(self):
        with self.assertRaises(ValueError):
            parse("worst slack max 1.000\nworst slack min 1.000\n")
        with self.assertRaises(ValueError):
            parse("Warning: unknown clock\n")


if __name__ == "__main__":
    unittest.main()
