# SPDX-License-Identifier: Apache-2.0
"""Pin deadlines and falsifiers for the independent B1 programs."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.spi import frame, registers, check_transfer
from experiments.rows_service import pairs, profiles, run, standalone
from experiments.spi_aperture.workloads import perturb
from experiments.subset_frontier.workloads import start
from experiments.timed_rows import assembler
from experiments.uart_training.workloads import levels


class Standalone(unittest.TestCase):
    def test_words_targets_and_duration(self):
        p = standalone.spi()
        self.assertEqual((len(p.image["words"]), p.image["interface_id"]), (67, 0xb1))
        self.assertEqual(len(p.image["schedule"]["reachable_superset"]), 67)
        self.assertEqual(p.image["labels"]["park"], 64)
        self.assertEqual(p.image["labels"]["stall"], 65)
        self.assertEqual(len(assembler.binary(p.image)), 4*67)
        self.assertEqual(p.image["instructions"][61]["spacing_edges"], {"min": 1, "max": 14})
        u = standalone.uart()
        self.assertEqual((u.image["words"][6], len(u.image["words"])), ("07021c4f", 48))
        for n in (0, 1, 5, 6, 16, 51):
            self.assertEqual(len(standalone.uart(n).image["words"]), 48 if n else 43)
        for params in (dict(count=-1), dict(count=52), dict(period=2), dict(period=514),
                       dict(tx0=-1), dict(tx1=False)):
            with self.subTest(params=params), self.assertRaises(ValueError):
                standalone.uart(**params)

    def test_public_lower_witness(self):
        tr = profiles.Wire()
        tr.load("deadline", standalone.spi().image)
        proof = profiles.minimum(tr)
        for name, offset in (("low", 0), ("high", 16)):
            self.assertEqual(proof["examples"][name], dict(raw_onset=offset+16, still_driving=offset+18,
                                                            first_off=offset+19, halted=offset+20))

    def test_payload_and_sck_are_independent(self):
        tr = profiles.Wire()
        tr.load("varied", standalone.spi().image)
        for i in range(32):
            width = [(15+(j*i+i//2+j//2) % 2) for j in range(16)]
            reply, data = (i*133) % 256, (i*71+13) % 256
            pins = perturb(data, width, 29)
            start(tr, reply)
            original = tr.run(pins)
            check_transfer(original, reply, width)
            registers(tr, data, reply)
            # Change every raw MOSI except the one sample per bit actually consumed.
            altered = [v ^ 2 for v in pins]
            begin = 0
            for j in range(8):
                altered[begin+width[2*j]+14] ^= 2
                begin += width[2*j]+width[2*j+1]
            start(tr, reply)
            self.assertEqual(tr.run(altered), original)
            registers(tr, data, reply)

    def test_stale_and_invalid_are_distinguished(self):
        tr = profiles.Wire()
        tr.load("late-cut", standalone.spi().image)
        start(tr, 0xa5)
        pins = frame(0x69)
        tr.run(pins[:256])
        tr.run([pins[255] | 4]*4+[4]*4)
        self.assertEqual((tr.chip.rx_valid, tr.chip.rx_result, tr.chip.gpio_value), (1, 0x69, 0))
        clean = tr.run(frame(0x96))
        self.assertTrue(clean[-1].halted)
        registers(tr, 0x96, 0xa5)
        start(tr, 0x55)
        self.assertEqual(tr.chip.rx_valid, 0)

    def test_earlier_capture_and_stationary_changes(self):
        results = profiles.casualties(profiles.Wire(), profiles.suite())
        self.assertEqual(results["earlier"]["shortest_rx"], 0x96)
        self.assertEqual(results["earlier"]["shortest_marker"], 16)
        self.assertEqual(results["unguarded"]["early_high_release_halt"], [33, 34])
        self.assertEqual(results["short"]["shortest_marker"], 32)
        self.assertEqual(results["long"]["missing_deselect_release_halt"], [5, 22])

    def test_training_halts_after_last_whole_cell(self):
        for n, p in ((0, 3), (1, 9), (51, 3), (2, 513)):
            trace = profiles.Wire()
            program = standalone.uart(n, period=p, tx0=73, tx1=162)
            trace.load("uart", program.image)
            expected = [b for b in levels(n, 73, 162) for _ in range(p)]
            samples = trace.run([0]*len(expected))
            self.assertEqual([r.value for r in samples], expected)
            self.assertTrue(all(r.oe == 1 and not r.halted for r in samples))
            self.assertTrue(trace.run([0])[0].halted)

    def test_job_binding(self):
        programs = profiles.suite()
        jobs = run.formal(programs)
        self.assertEqual({n for n, j in jobs.items() if j["status"] == "FAIL"},
                         {"earlier", "unguarded", "release17", "halt18"})
        self.assertNotIn("binary_sha256", jobs["causality"])
        self.assertEqual(jobs["stream"]["binary_sha256"], jobs["stationary"]["binary_sha256"])
        self.assertNotEqual(jobs["earlier"]["binary_sha256"], jobs["stream"]["binary_sha256"])
        info = pairs.run(programs["spi"])
        self.assertEqual(info["waveform_edges"], 65536*(16*15+8+26+5))
        self.assertEqual(info["pairs"], info["widths"])


if __name__ == "__main__":
    unittest.main()
