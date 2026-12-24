# SPDX-License-Identifier: Apache-2.0
"""Replay and challenge E0115 using the standard library only."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from experiments.seven_i2c import cases, proof, replay, run
from tools.i2c_oracle import observation_edge


class Programs(unittest.TestCase):
    def test_exact_translation(self):
        programs = cases.images()
        self.assertEqual(programs["write_read"]["binary_sha256"],
                         "bb59ec592423671ddc53489824320114fe50f4be99734c4273b2242f506db7ad")
        for k, v in programs.items():
            self.assertEqual(v["words"], run.translation(k))
            self.assertEqual(len(v["words"]), 97 if k == "write_read" else 54)
            self.assertEqual({w["opcode"] for w in v["instructions"]}, cases.CLASSES)
        for case in cases.cases():
            self.assertTrue(all(proof.accepts(w) for w in case.load()[0]))
        for words in cases.removed().values():
            self.assertFalse(proof.accepts(words[0]))

    def test_original_matrix(self):
        matrix = list(cases.matrix())
        self.assertEqual((len(matrix), sum(bool(c.errors) for c in matrix)), (1160, 6))
        for kind, n in (("write", 19), ("read", 19), ("write_read", 38)):
            by_name = {c.name: c for c in matrix if c.intent.kind == kind}
            for value in range(256):
                c = by_name[f"{kind}-{value:02x}"]
                self.assertEqual(c.intent.address, 8+value % 112)
                self.assertEqual((c.intent.tx, c.intent.rx), (value, (37*value+83) % 256))
                self.assertEqual(c.response, (4, 5, 690, 7)[value % 4])
                self.assertEqual(c.load()[1], {1: 2*c.intent.address + int(kind == "read"), 4: value})
            actual = Counter((k, v) for c in by_name.values() if not c.errors
                             for k, v in (c.stretches or {}).items())
            expected = Counter((k, v) for k in range(1, n+1)
                               for v in (1001, 199987, 199991, 199992, None))
            self.assertEqual(actual, expected)

    def test_capture_window(self):
        # In 5 ns ticks, D is DRIVE. The next edge consumes SAMPLE.
        # A target change strictly after a bus fall enters two flops
        # before the engine can observe it.
        for bit in (0, 1):
            for delay in range(3):
                sample = 4*(1+delay)
                fall = 4*(2+delay) if bit else 0
                visible = [offset for offset in range(1, 691)
                           if observation_edge(fall+offset) <= sample]
                self.assertEqual(visible, [1, 2, 3] if bit == 0 and delay == 2 else [])


class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = run.EVIDENCE.parent
        cls.receipt = json.loads((cls.folder/run.RECEIPT).read_bytes())
        cls.raw = run.unpack(cls.folder)

    def test_full_replay(self):
        result = run.replay_audit(self.folder)
        self.assertEqual(result, json.loads(run.EVIDENCE.read_bytes()))
        self.assertEqual(result["gate_cases"], 1183)
        obs = result["observations"]
        self.assertEqual(obs["historical_matches"], {"write": 353, "read": 352, "write_read": 455})
        self.assertEqual(obs["sample_offsets"], {"1": 2894, "-1": 2570})
        self.assertEqual(obs["accepted_matrix_outcomes"], {"OK": 996, "NACK": 6, "TIMEOUT": 152})
        for k, bad in (("read", 0xfe), ("write_read", 0xff)):
            for delay, response in ((1, 1), (2, 1), (2, 3), (2, 4)):
                received = obs["extra_reads"][f"{k}-delay-{delay}-{response}"]["rx"]
                self.assertEqual(received, bad if delay == 2 and response < 4 else 0xaa)

    def test_bad_receipts(self):
        for key in (("backends", "gates", "cases"), ("backends", "verilator", "events_sha256"),
                    ("backends", "icarus", "faults"), ("checks", "bmc", "counterexample_step"),
                    ("checks", "cover", "reached_steps"), ("checks", "prove", "status"),
                    ("checks", "write_read", "depth"), ("checks", "read", "engine"),
                    ("proof_inputs",), ("alignment_inputs",), ("simulation_inputs",)):
            broken = deepcopy(self.receipt)
            node = broken
            for k in key[:-1]:
                node = node[k]
            node[key[-1]] = None
            with self.subTest(key=key), self.assertRaises(ValueError):
                run.validate(broken, self.raw)

    def test_changed_pins_and_payload(self):
        case = next(cases.matrix())
        record = json.loads(self.raw.split(b"\n", 1)[0])
        for k in ("address", "target", "terminal", "valid"):
            bad = deepcopy(record)
            if k == "address":
                bad[2] ^= 2
            elif k == "target":
                bad[-1][3][cases.FIELDS.index("target_oe")] ^= 2
            elif k == "terminal":
                bad[-1][-1][0] -= 1
            else:
                bad[-1][0][cases.FIELDS.index("rx_valid")] = 1
            with self.subTest(which=k), self.assertRaises(ValueError):
                replay.inspect(case, bad)

    def test_independent_target_timing(self):
        # The original STEP falls one core clock later on TX zeros.
        # The peer must move each subsequent data change along with it.
        index = 257
        case = list(cases.matrix())[index]
        row = json.loads(self.raw.splitlines()[index])
        trace, report = replay.inspect(case, row)
        current = replay.capture(case, trace, report, row[2])
        old = replay.reference_trace(case, trace)
        self.assertEqual(case.response, 5)
        self.assertEqual(set(current[1]), {-1, 1})
        self.assertEqual(old[-1], dict(trace[-1], pc=trace[-1]["pc"]-1))

        def changes(events, field, mask):
            return [q["t"] for p, q in zip(events, events[1:]) if (p[field] ^ q[field]) & mask]

        for field, mask in (("bus", 1), ("target_oe", 2)):
            delta = [a-b for a, b in zip(changes(old, field, mask), changes(trace, field, mask), strict=True)]
            self.assertEqual(set(delta), {0, 4})
        omitted = next(i for i, event in enumerate(row[-1]) if event[0] % 4)
        del row[-1][omitted]
        with self.assertRaisesRegex(ValueError, "target or change times disagree"):
            replay.inspect(case, row)


if __name__ == "__main__":
    unittest.main()
