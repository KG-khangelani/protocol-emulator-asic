# SPDX-License-Identifier: Apache-2.0
"""Adversarial checks of the G57 separation, exact clocks, controls and retained receipt."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.payload_bound import controls, proof, results, run, witness as w
from experiments.timed_rows import assembler, model, rtl
from tools.assembler import json_bytes
from tools.production_sram import verify


class Continuations(unittest.TestCase):
    def test_independent_raw_points(self):
        for a in (0, 1, 0x80, 0x82, 0x4b, 0xff):
            for b in (0, 2, 0x40, 0x81, 0xca, 255):
                ack = w.timelines(a, b, True)
                retry = w.timelines(a, b, False)
                self.assertEqual([len(ack), len(retry)], [673, 985])
                self.assertEqual(ack[:454], retry[:454])
                self.assertEqual(ack[454], retry[454]+2)
                self.assertEqual(ack[438:441], bytes([128])*3)
                self.assertEqual(sum((ack[40+16*i] >> 7) << i for i in range(8)), a)
                self.assertEqual(sum((ack[198+32*i] >> 1 & 1) << (7-i) for i in range(8)), b)
                self.assertEqual(ack[484:], bytes([0x84])*189)
                self.assertEqual(w.verify_tails(ack, retry), b)
                for value in (a, b):
                    self.assertEqual(w.sample_spi(w.reply(value)), value)
                    self.assertEqual(w.sample_uart(w.returning(value)), value)

    def test_pin_schedule_corruption(self):
        ack = w.timelines(0x96, 0x42, True)
        retry = w.timelines(0x96, 0x42, False)
        for tick, bit in ((180, 4), (230, 1), (440, 8), (453, 2), (454, 2), (484, 4), (500, 1)):
            bad = bytearray(retry)
            bad[tick] ^= bit
            with self.assertRaises(ValueError):
                w.verify_tails(ack, bad)
        with self.assertRaises(ValueError):
            w.verify_tails(retry, ack)
        with self.assertRaises(ValueError):
            w.sample_uart(w.returning(1)[1:])

    def test_one_bit_loss(self):
        for name in ("sample_spi", "sample_uart"):
            original = getattr(w, name)
            with patch.object(w, name, side_effect=lambda xs: original(xs) & 0xfe):
                with self.assertRaises(ValueError):
                    w.certify()

    def test_strict_and_loose_counts(self):
        info = w.certify()
        self.assertEqual(info["prefixes"], 1 << 16)
        self.assertEqual(info["required_signatures"], 1 << 16)
        self.assertEqual(info["controls"]["only_ack"], 256)
        self.assertEqual(info["controls"]["only_retry"], 256)
        self.assertEqual(info["loose"]["keys"], 65280)
        self.assertEqual(info["two_drives_distinct"]["keys"], 64768)
        self.assertEqual(w.count(256, directed=False), 65536)
        self.assertLess(w.count(257), 65536)
        self.assertEqual(w.count(258), 65536)
        for word_count in (True, -1, 0, 1, 3.5):
            with self.assertRaises(ValueError):
                w.count(word_count)


class LocalControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = controls.vectors()

    def test_actual_collisions(self):
        data = self.data
        self.assertEqual(data["release_pcs"], [43, 47, 88, 92])
        cases = {r["name"]: r for r in data["cases"]}
        self.assertEqual(len(cases), 10)
        self.assertEqual(sum(r["first_mismatch"] is None for r in cases.values()), 8)
        for key, ref, time in (("94-a5-retry", "96-a5-retry", 376), ("96-a7-ack", "96-a5-ack", 537)):
            self.assertEqual(cases[key]["first_mismatch"], time)
            self.assertEqual(cases[key]["suffix_sha256"], cases[ref]["suffix_sha256"])
            self.assertEqual(cases[key]["pc"], cases[ref]["pc"])
        self.assertEqual(cases["96-a7-ack"]["done_rx"], 0xa7)
        self.assertEqual(cases["96-a7-ack"]["uart"], 0xa5)
        self.assertEqual(cases["94-a5-retry"]["spi"], 0x96)
        self.assertEqual(data["raw_controls"]["guard"]["states"], [0, 3, 3])
        self.assertEqual(data["raw_controls"]["unused_guard"]["states"], [0, 2, 2])
        self.assertEqual(data["raw_controls"]["reserved_take"]["states"], [3, 3, 3])

    def test_selected_state_components(self):
        cases = self.data["probes"]
        rx, pc = cases["COUNT_RX"], cases["DROP_PC"]
        self.assertEqual({k for k in rx[0][1] if rx[0][1][k] != rx[1][1][k]}, {"r"})
        self.assertEqual(pc[0][1]["s"] & ((1 << 42)-1), pc[1][1]["s"] & ((1 << 42)-1))
        self.assertNotEqual(pc[0][1]["s"] >> 42, pc[1][1]["s"] >> 42)
        for name, label, delta in (("DROP_LEFT", "s", 3 << 24), ("DROP_SCRATCH", "s", 1),
                                   ("DROP_TX", "f", 1 << 57)):
            (a, _), (b, _) = cases[name]
            self.assertEqual({k for k in a if a[k] != b[k]}, {label})
            self.assertEqual(a[label] ^ b[label], delta)
            x, y = self.data["differences"][name]
            self.assertNotEqual(x, y)

    def test_all_take_low_bit_encodings_rejected(self):
        state = model.State(value=0x50, oe=0x78, scratch=0x63)
        for a in range(8):
            for operand in range(1, 256, 2):
                word = (a << 13) | 0x1b00 | operand
                self.assertFalse(assembler.valid(word))
                nxt, rx = model.transition(state, word, 0x80, (0x96, 0xa5))
                self.assertEqual((nxt.mode, nxt.oe, rx), (3, 0, None))

    def test_staging_and_counterexamples(self):
        original = rtl.sources()
        cases = self.data["probes"]
        task = proof.task("projection", cases)
        self.assertEqual(task.mode, "prove")
        self.assertNotIn(b"assume (", task.files["pair.sv"])
        for k in ("m1_engine.v", "m1_data_store.v"):
            self.assertEqual(task.files[k], original[k])
        self.assertIn(b".F_ADDR(pc)", task.files["m1_program_store.v"])
        for key in proof.NEGATIVE:
            bad = proof.task(key, cases)
            self.assertEqual((bad.mode, bad.expected), ("bmc", "FAIL"))
            fields = proof.where(cases[key])
            self.assertTrue(all(expr in bad.files["pair.sv"] for expr in fields))
        self.assertEqual(rtl.sources(), original)
        with self.assertRaises(ValueError):
            proof.task("bad", cases)
        with self.assertRaises(ValueError):
            results.run({})


class Receipt(unittest.TestCase):
    def test_replay_and_tamper(self):
        record = run.replay_audit(run.EVIDENCE)
        self.assertEqual(record["status"], "PASS_B1_PAYLOAD_EXCLUSION")
        self.assertEqual(record["verdict"], "NO_FIXED_B1_IMAGE")
        self.assertEqual(record["production"], verify())
        self.assertEqual(record["simulation"]["build"]["sources"], rtl.identities())
        self.assertEqual(record["simulation"]["backends"], {"icarus": {"pairs": 20018},
                                                             "verilator": {"pairs": 20018}})
        tasks = record["formal"]["tasks"]
        self.assertEqual(tasks["projection"]["induction"], "PASS")
        self.assertEqual({k for k, v in tasks.items() if v["status"] == "FAIL"}, set(proof.NEGATIVE))
        self.assertTrue(all(tasks[k]["failed_step"] == 2 for k in proof.NEGATIVE))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            changed = deepcopy(record)
            changed["formal"]["tasks"]["COUNT_RX"]["status"] = "PASS"
            (path / "result.json").write_bytes(json_bytes(changed))
            with self.assertRaises(ValueError):
                run.replay_audit(path)


if __name__ == "__main__":
    unittest.main()
