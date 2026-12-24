# SPDX-License-Identifier: Apache-2.0
"""Independent UART framing, capacity, and joined implementation tests."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.resident_io.traces import Trace
from experiments.uart_training import firmware, limit, proof, run, workloads
from tools.assembler import assemble
from tools.production_sram import verify


class Training(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.programs = run.collection()
        cls.report = json.loads(run.EVIDENCE.read_bytes())

    def test_all_subsets_independently(self):
        record = self.report["minimum"]
        for mask in range(512):
            names = {k for i, k in enumerate(record["order"]) if (1 << i) & mask}
            timing = {"SET", "WAIT", "LOOP", "HALT"} <= names
            tx = {"DRIVE", "SAMPLE"} <= names or bool(names & {"SHIFT_BURST", "SHIFT_STEP"})
            spi = {"SET", "WAIT_PIN", "DRIVE", "SAMPLE", "HALT"} <= names
            self.assertEqual(mask in record["uart"]["masks"], timing and tx)
            self.assertEqual(mask in record["combined"]["masks"], timing and tx and spi)
        self.assertEqual(record["combined"]["masks"], [415, 447, 479, 511])
        self.assertEqual(record["uart"]["by_size"], {"5": 2, "6": 8, "7": 10, "8": 5, "9": 1})

    def test_sharp_boundary_and_weaker_crosscheck(self):
        sharp = limit.verify_short(self.programs)
        self.assertEqual(sharp["through_six"], [13, 33, 53, 73, 93, 113, 133])
        self.assertEqual(sharp["six"]["terms"], {"sets": 65, "timing": 65, "launches": 2, "halt": 1})
        self.assertEqual(sharp["six"]["shared_sample_cases"], 2)
        for n in range(17):
            self.assertEqual(limit.address_cost(n)["total"], limit.fixed_positions(n, 128)["required"] - 4)
        with patch.object(limit, "P", 160):
            with self.assertRaisesRegex(ValueError, "compulsory"):
                limit.fixed_positions(6, 128)
        with self.assertRaises(ValueError):
            firmware.compile_train("pin", 6)

    def test_mutate_one_timeout_and_one_constant(self):
        for before, after in (("timeout=432", "timeout=431"), ("value=1 oe=1", "value=0 oe=1")):
            programs = dict(self.programs)
            pin = programs["pin2"]
            bad = assemble(pin.source.replace(before, after, 1))
            programs["pin2"] = pin._replace(image=bad)
            with self.subTest(before=before), self.assertRaisesRegex(ValueError, "short construction"):
                limit.verify_short(programs)

    def test_read_every_tick_without_using_the_generator_or_wire_oracle(self):
        for kind in firmware.FAMILIES:
            n = 1 if kind == "pin" else 2
            program = firmware.compile_train(kind, n, 0x00, 0xff)
            tr = Trace()
            tr.load("different", program.image)
            bits = ("1" + "01"*5*n + "0"*9 + "1" + "0" + "1"*9)
            levels = bytes(int(b) for b in bits for _ in range(434))
            records = tr.run([0]*(len(levels)+2))
            self.assertEqual(bytes(x.value for x in records), levels+b"\x01\x01")
            self.assertTrue(all(x.oe == 1 for x in records))
            self.assertEqual([i for i, x in enumerate(records) if x.halted],
                             [len(levels), len(levels)+1])

    def test_header_cost_and_delay(self):
        for n in (0, 1, 6, 16, 51):
            for kind in ("burst", "step", "split"):
                p = firmware.compile_train(kind, n)
                self.assertEqual(p.image["schedule"]["halt_edge"], 434*(10*n+21)+1)
                self.assertLessEqual(len(p.image["words"]), 22)
        for kind, n, a, b in (("burst", 52, 0, 0), ("split", True, 1, 1), ("pin", 3, -1, 1),
                              ("step", 2, 256, 0), ("?", 1, 0, 0), ("burst", 3, False, 0)):
            with self.assertRaises(ValueError):
                firmware.compile_train(kind, n, a, b)
        with self.assertRaisesRegex(ValueError, "induction"):
            proof.profile(firmware.compile_train("burst", 0))

    def test_proof_controls_and_independent_timeline(self):
        result = self.report
        self.assertEqual(result["production"], verify())
        self.assertEqual(result["inputs"], run.sources())
        self.assertEqual(result["minimum"], limit.census(self.programs))
        self.assertEqual(result["model"]["observations"]["split"]["halt_edge"], 78555)
        self.assertEqual(workloads.frame_bits(0x83), [0, 1, 1, 0, 0, 0, 0, 0, 1, 1])
        self.assertEqual(proof.derivative()[0], proof.derivative(mutant=True)[0])
        self.assertNotEqual(proof.derivative()[1], proof.derivative(mutant=True)[1])
        self.assertEqual(sum(result["digital"]["backends"]["gates"].values()), 719691)
        self.assertEqual(sum(result["digital"]["backends"]["min7"].values()), 358898)
        prior = json.loads(run.ceiling.EVIDENCE.read_bytes())["digital"]["checks"]["rules"]
        for name in ("inputs", "transition"):
            self.assertEqual(prior["v1"][name]["status"], "PASS")
        run.audit(result)

    def test_drift(self):
        for path in (("digital", "build", "seven_netlist"), ("digital", "backends", "min7", "tight"),
                     ("digital", "checks", "waveforms", "pin0", "profile_sha256"),
                     ("digital", "checks", "projection", "bmc", "comparison_sha256"),
                     ("model", "controls", "duplicate", "first_mismatch"),
                     ("model", "observations", "split", "wire_sha256")):
            bad = deepcopy(self.report)
            obj = bad
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = None
            with self.subTest(path=path), self.assertRaises(ValueError):
                run.audit(bad)

    def test_initial_failures_retained(self):
        folder = run.EVIDENCE.parent
        initial = gzip.decompress((folder / "initial-induction.log.gz").read_bytes())
        self.assertIn(b"DONE (UNKNOWN, rc=4)", initial)
        self.assertIn(b"pass for basecase", initial)
        incomplete = gzip.decompress((folder / "unscored-covers.log.gz").read_bytes())
        self.assertEqual(incomplete.count(b"reached cover statement"), 2)
        self.assertIn(b"DONE (PASS, rc=0)", incomplete)
        final = self.report["digital"]["checks"]["projection"]
        self.assertEqual(final["cover"]["reached_steps"], [3, 3, 4, 19])


if __name__ == "__main__":
    unittest.main()
