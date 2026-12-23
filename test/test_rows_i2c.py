# SPDX-License-Identifier: Apache-2.0
"""B1 I2C controls with Python only."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from experiments.dense_store.model import execute
from experiments.rows_i2c import cases, certificate, firmware, reference, replay, run
from experiments.seven_i2c.cases import Case
from experiments.timed_rows import assembler, model
from tools.i2c_oracle import Transaction, assess


class Programs(unittest.TestCase):
    def test_images(self):
        table = certificate.programs()
        for kind, words, pairs, releases in (("write", 146, 19, [19, 10, 19]),
                                             ("read", 146, 19, [19, 10]),
                                             ("write_read", 221, 29, [38, 10, 19, 29])):
            info = table[kind]
            self.assertEqual((info["words"], info["wait_pairs"]), (words, pairs))
            self.assertEqual(info["releases_by_first_nack"], releases)
            for address, byte in ((8, 0), (119, 255)):
                image = assembler.assemble(firmware.source(kind, address=address, byte=byte))
                self.assertEqual(image["binary_sha256"], info["binary_sha256"])
                self.assertEqual(image["payloads"], {"TX0": 2*address+int(kind == "read"), "TX1": byte})
        for a, b in ((0, 0), (120, 0), (8, True), (8, 256)):
            with self.assertRaises(ValueError):
                firmware.source("write", address=a, byte=b)

    def test_schedule_rejects_mutants(self):
        for mutation in firmware.MUTATIONS[1:]:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                certificate.certify("write_read", firmware.image("write_read", mutation))
        for delay in (1, 2, 3):
            with self.subTest(delay=delay), self.assertRaises(ValueError):
                certificate.certify("read", firmware.image("read", offset=delay))

    def test_first_high_on_each_enabled_clock(self):
        # Visit every no-hit prefix once and fork on the current synchronized input.
        words = [int(w, 16) for w in firmware.image("write")["words"]]
        p = 1+next(i for i, w in enumerate(words) if w & 65535 == 0x1900)
        s = model.State(pc=p, oe=30, scratch=171)
        for clock in range(1, 50001):
            hit, _ = model.transition(s, words[s.pc], 1, (0, 0))
            self.assertEqual(hit, model.State(pc=p+2, oe=30, scratch=171))
            s, _ = model.transition(s, words[s.pc], 0, (0, 0))
            if clock < 50000:
                self.assertEqual((s.pc, s.mode), (p+int(clock >= 49920), int(clock != 49920)))
        self.assertEqual(s, model.State(pc=len(words)-2, oe=30, scratch=171))

    def test_every_release_at_deadline(self):
        timing = certificate.timing()
        self.assertEqual((timing["min_nominal_pair_clocks"], timing["min_sampling_interval_ticks"]),
                         (501, 2001))
        for kind, n in (("write", 19), ("read", 19), ("write_read", 38)):
            for delay in (199991, 199992, None):
                case = Transaction(kind, timeout_release=n if delay != 199991 else None)
                stretches = {k: 199991 for k in range(1, n)}
                stretches[n] = delay
                challenge = Case("all", case, response=690, stretches=stretches)
                report = assess(replay.judged(reference.simulate(challenge)), case)
                self.assertEqual(report["errors"], [])
                self.assertEqual(report["releases"], n)
                if delay == 199991:
                    self.assertEqual(report["halt"]//4, timing["latest_success_halt_clocks"][kind])

    def test_clock_by_clock_device(self):
        # Independent check of skipped waits, loader, warm patch and public selectors.
        chip = model.Device()
        selected = {"write-00", "read-edge-1", "write_read-seam-38-199672",
                    "write-deadline-late-19", "old", "warm"}
        for case in cases.cases():
            if case.name not in selected:
                continue
            selected.remove(case.name)
            execute(chip.tick, {"steps": list(cases.loader(case))})
            rows = reference.simulate(case)
            j = 0
            for t in range(4, rows[-1]["t"]+1, 4):
                while rows[j+1]["t"] < t:
                    j += 1
                out = chip.tick(uio_in=rows[j]["bus"])
                if rows[j+1]["t"] == t:
                    j += 1
                expected = rows[j]
                state = ("RUN", "WAIT", "HALT", "FAULT")[out["uo_out"] >> 6]
                self.assertEqual((state, out["uio_out"], out["uio_oe"], chip.outputs(0x66)["uo_out"],
                                  chip.outputs(0x62)["uo_out"], chip.outputs(0x63)["uo_out"],
                                  chip.outputs(0x69)["uo_out"]),
                                 (expected["state"], expected["out"], expected["oe"], expected["pc"],
                                  expected["rx"], expected["rx_valid"], 0))
        self.assertFalse(selected)


class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = json.loads((run.EVIDENCE/run.RECEIPT).read_bytes())
        cls.raw = run.seven.unpack(run.EVIDENCE)

    def test_receipt(self):
        info = run.replay_audit()
        obs = info["observations"]
        self.assertEqual(obs["accepted_matrix_outcomes"], {"OK": 996, "NACK": 6, "TIMEOUT": 152})
        self.assertEqual(obs["public_events"], 356150)
        self.assertEqual(obs["stretch_ticks"]["199671"], dict(cases=76, decision_clocks=49920))
        self.assertEqual(obs["phase_period_ticks"]["short"], {str(i): 2000-i for i in range(4)})
        for kind in ("read", "write_read"):
            for phase in (1, 3, 4):
                self.assertEqual(obs["extra_reads"][f"{kind}-delay-2-{phase}"]["rx"],
                                 0xaa if phase == 4 else 0x55)

    def test_corrupt_receipts(self):
        for field in ("simulation_inputs", "versions", "netlist_sha256"):
            broken = dict(self.receipt, **{field: "changed"})
            with self.subTest(field=field), self.assertRaises(ValueError):
                run.validate(broken, self.raw)
        for name in self.receipt["backends"]:
            broken = deepcopy(self.receipt)
            broken["backends"][name]["cases"] -= 1
            with self.subTest(name=name), self.assertRaises(ValueError):
                run.validate(broken, self.raw)

    def test_altered_events(self):
        case = next(cases.cases())
        line = self.raw.split(b"\n", 1)[0]
        for mutation in ("payload", "valid", "target", "terminal"):
            record = json.loads(line)
            if mutation == "payload":
                record[2] ^= 1
            elif mutation == "valid":
                record[4][0][cases.FIELDS.index("rx_valid")] = 1
            elif mutation == "target":
                record[4].pop(next(i for i, row in enumerate(record[4])
                                   if row[cases.FIELDS.index("target_oe")]))
            else:
                record[4][-1][0] -= 4
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                replay.measured(case, json.dumps(record, separators=(",", ":")).encode())


if __name__ == "__main__":
    unittest.main()
