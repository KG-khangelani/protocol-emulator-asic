# SPDX-License-Identifier: Apache-2.0
"""End-to-end checks for the aligned G48 binary interface."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.byte_reply import firmware, paths, proof, run, sweep, workloads
from experiments.dense_store import assembler, model
from experiments.serial_spi.workloads import exchange, offer


class ByteReply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = firmware.pressure()
        cls.program = firmware.assemble(cls.table)

    def test_no_truncation_or_implicit_boolean_coercion(self):
        for data in (self.table[:-1], self.table+(1,), (0,)*255+(False,), (0,)*255+(1.0,), (0,)*255+(2,)):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                firmware.assemble(data)
        for kw in (dict(period=18726), dict(period=17), dict(period=4), dict(period=8.0), dict(yes=256),
                   dict(no=False), dict(no=-1), dict(kind="v1"), dict(packing="auto")):
            with self.subTest(options=kw), self.assertRaises(ValueError):
                firmware.assemble(self.table, **kw)

    def test_both_stops_at_every_command_and_period_extremes(self):
        rng = random.Random(11474)
        for i in range(12):
            data = tuple(rng.randrange(2) for _ in range(256))
            for packing in firmware.PACKINGS:
                prg = firmware.assemble(data, period=(8, 16, 434, 18724)[i % 4], packing=packing)
                result = paths.evaluate(prg)
                with self.subTest(seed=11474, index=i, packing=packing):
                    self.assertEqual((result["valid"], result["rejected"]), (256, 256))
                    self.assertEqual(result["rom_sha256"], prg.image["binary_sha256"])
                    self.assertEqual(result["ready_step"], prg.period*9+prg.period//2+2)
                    self.assertLessEqual(result["words"], 250 if packing == "compact" else 255)

    def test_upper_half_payloads_and_unexpected_selection(self):
        for kind in ("full", "seven"):
            tr = workloads.Wire(kind)
            program = firmware.assemble(self.table, kind=kind, packing="explicit", yes=0, no=255)
            tr.load("explicit", program.image)
            for v in (32, 33):
                offer(tr, v, 8)
                exchange(tr, 0 if self.table[v] else 255, v)
            self.assertEqual(tr.chip.rx_result, 33)
            self.assertGreater(max(tr.records[6::11]), 128)
        with self.assertRaises(ValueError):
            model.Device("full").load_program(self.program.image)

    def test_corrupt_rom_rejected_by_independent_path_check(self):
        data = paths.evaluate(self.program)
        for pc, bit in ((0, 0), (4, 0), (data["ready"][0]-2, 26), (data["ready"][1]+3, 1),
                        (data["bad"]+2, 16)):
            bad = deepcopy(self.program)
            bad.image["words"][pc] = f"{int(bad.image['words'][pc], 16) ^ (1 << bit):08x}"
            with self.subTest(pc=pc), self.assertRaises(ValueError):
                paths.evaluate(bad)

    def test_disturbances_on_and_away_from_the_center(self):
        raw = gzip.decompress((run.EVIDENCE / "flips.bin.gz").read_bytes())
        self.assertEqual(raw, sweep.predict(self.program))
        info = sweep.analyze(self.program, raw)
        self.assertEqual(info["off_center"], dict(on_time_changed=532, late_changed=7169,
                                                  on_time_same=16493, late_same=6526))
        self.assertEqual(info["maximum_ready_delay"], 16)
        self.assertEqual(raw[32*640:32*640+10], bytes((32, 0, 0, 156, 0xa5, 32, 1, 0, 172, 0xa5)))
        for data in (raw[:-5], raw[5:10]+raw[5:], b"\x00\x00\x00\xff\x00"+raw[5:]):
            with self.assertRaises(ValueError):
                sweep.analyze(self.program, data)

    def test_rejected_control_is_the_sole_changed_drive(self):
        mutated = proof.rom(self.program, 177)
        a, b = (assembler.binary(image) for image in (self.program.image, mutated))
        delta = [(i, x ^ y) for i, (x, y) in enumerate(zip(a, b)) if x != y]
        self.assertEqual(delta, [(4*(paths.evaluate(self.program)["ready"][1]+3), 2)])
        receipt = json.loads((run.EVIDENCE / "result.json").read_bytes())
        recorded = receipt["proofs"]
        expected = run.run_proofs({k: workloads.suite(k) for k in ("full", "seven")}, None)
        self.assertEqual(recorded, expected)
        self.assertEqual([k for k in recorded if recorded[k]["status"] != "PASS"], ["wrong"])
        self.assertEqual(recorded["wrong"]["counterexample_step"], 177)


if __name__ == "__main__":
    unittest.main()
