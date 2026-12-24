# SPDX-License-Identifier: Apache-2.0
"""Independent table, phase and wire checks for the combined B1 service."""
from pathlib import Path
from random import Random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.spi import frame
from experiments.rows_service import arm_cases, arm_proof, certificate, firmware, profiles
from experiments.serial_spi.workloads import IDLE, expect, offer
from experiments.timed_choice import firmware as reference
from experiments.timed_rows import assembler


class Bridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.images = arm_cases.suite()

    def test_residuals_and_capacity_boundary(self):
        for bits, worst in ((8, 185), (9, 249)):
            p = firmware.assemble(reference.pressure(bits))
            proof = certificate.evaluate(p)
            self.assertEqual(proof["words"], worst)
            self.assertEqual(proof["ready_addresses"], [worst-98, worst-53])
            self.assertEqual(len(p.image["schedule"]["reachable_superset"]), worst)
            self.assertEqual(proof["samples"], [24+16*i for i in range(bits)])
            self.assertEqual(proof["ready_raw"], 16*bits+28)
            bound = certificate.price()[str(bits)]
            self.assertEqual(bound["separate_phase_words"], worst+16)
            self.assertEqual(proof["layers"], bound["maximum"])
            self.assertEqual(len(assembler.binary(p.image)), worst*4)
        self.assertEqual(arm_cases.separate(self.images["nine"])["words"], 265)
        self.assertEqual(certificate.price()["10"]["decisions"], 275)

    def test_other_functions_and_periods(self):
        rng = Random(0x125128)
        for n in (8, 9):
            tables = [[b]*(1 << n) for b in (0, 1)]
            tables += [[(i >> k) & 1 for i in range(1 << n)] for k in range(n)]
            tables += [[rng.randrange(2) for _ in range(1 << n)] for _ in range(10)]
            for sequence, table in enumerate(tables):
                p = firmware.assemble(table, period=rng.randrange(8, 513, 2), yes=0xff, no=0)
                proof = certificate.evaluate(p)
                self.assertLessEqual(proof["words"], {8: 185, 9: 249}[n])
                if sequence in (0, 1):
                    self.assertEqual(proof["layers"], [1]*n)
                self.assertEqual(proof["arms"], [table.count(0), table.count(1)])

    def test_changed_center_wrong_table_and_late_capture_rejected(self):
        p = self.images["nine"]
        invalid = (p._replace(image=arm_proof.early(p)), p._replace(period=18),
                   p._replace(table=tuple(1-t for t in p.table)), self.images["falling"])
        for other in invalid:
            with self.assertRaises(ValueError):
                certificate.evaluate(other)
        for args in (dict(period=7), dict(period=513), dict(period=17), dict(tick=True),
                     dict(tick=30), dict(yes=256), dict(no=False)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                firmware.assemble(p.table, **args)
        for table in (p.table[:-1], [False]*256, [2]*512, reference.pressure(10)):
            with self.assertRaises(ValueError):
                firmware.assemble(table)

    def test_unseen_table_odd_clock_combinations_and_partial_retry(self):
        rng = Random(0xf15e)
        table = [rng.randrange(2) for _ in range(512)]
        p = firmware.assemble(table, period=26, yes=0x69, no=0x96)
        t = profiles.Wire()
        t.load("independent", p.image)
        for command in (0, 1, 78, 140, 255, 256, 257, 511, 101, 431):
            offer(t, command, 9, 26)
            reply = 0x69 if table[command] else 0x96
            request = command & 255
            durations = tuple(rng.randrange(7, 17) for _ in range(16))
            dropped = [128 | b for b in frame(request ^ 255, durations)][:sum(durations)]
            expect(t.run(dropped), reply, durations, partial=True)
            released = t.run([dropped[-1] | 4]*4+[IDLE]*4)
            self.assertTrue(all(r.oe == r.value == 16 for r in released[4:]))
            signal = [128 | b for b in frame(request, durations)]
            # Change all selected MOSI levels except raw high age two.
            agree = {sum(durations[:2*i+1])+2 for i in range(8)}
            for tick in range(sum(durations)):
                if tick not in agree:
                    signal[tick] ^= 2
            expect(t.run(signal), reply, durations)
            self.assertEqual(t.edge(IDLE, ui=0x62).status, request)
            self.assertEqual(t.edge(IDLE, ui=0x63).status, 1)
            t.run([IDLE]*3)

    def test_late_data_and_nonserial_control(self):
        result = arm_cases.contrast(profiles.Wire(), self.images)
        self.assertEqual(result["read"]["nine"], [0x69, 0x96, 0x96, 0x96])
        self.assertEqual(result["read"]["falling"], [0x69, 0x69, 0x69, 0x96])
        control = arm_cases.controls(profiles.Wire(), self.images)
        self.assertEqual(control["replies"], [0xa5, 0x3c])
        self.assertEqual(control["masks"], [16, 32])
        self.assertEqual(len(self.images["coincidence"].image["words"]), 25)


if __name__ == "__main__":
    unittest.main()
