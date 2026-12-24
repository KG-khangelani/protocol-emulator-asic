# SPDX-License-Identifier: Apache-2.0
"""Challenge the independent compact-I2C schedule and public trace audit."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from experiments.compact_i2c import cases, certificate, replay, run, selectors
from experiments.rows_i2c.replay import judged
from tools.i2c_oracle import assess


class Program(unittest.TestCase):
    def test_raw_schedules(self):
        image = dict(cases.image(), instructions=[])
        proof = certificate.certify(image)
        self.assertEqual((proof["verified_rows"], len(proof["entry_scratch"])), (128, 34))
        self.assertEqual(proof["symbolic_live_combinations"], 112*256*256)
        self.assertEqual(proof["nominal_halt"], 19869)
        self.assertEqual(proof["nack_halts"], [5683, 10192, 15400])
        self.assertEqual((proof["precommit_timeouts"], proof["postcommit_timeouts"]), (9274, 512))
        first, other = proof["positive_paths"]
        self.assertEqual([i for i, (x, y) in enumerate(zip(first["dispatch"], other["dispatch"]))
                          if x != y], [29])
        self.assertEqual((first["dispatch"][29], other["dispatch"][29]), (29, 157))
        for mutation in cases.MUTATIONS:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                certificate.certify(cases.image(mutation))

    def test_payload_coverage(self):
        matrix = {c.name: c for c in cases.cases()}
        for value in range(256):
            c = matrix[f"write_read-{value:02x}"]
            expected = {"TX0": 2*(8+value % 112), "TX1": value}
            self.assertEqual(cases.prior.payloads(c), expected)
            self.assertEqual(c.intent.rx, (37*value+83) % 256)
            self.assertEqual(cases.key(c), ("",))
        old = replay.first_schedule()
        self.assertEqual({r["max_period"] for r in old["model"]}, {564})

    def test_scl_feedback(self):
        for response in (1, 3, 4, 690):
            for value in (0x55, 0xaa):
                c = cases.Case("nominal", cases.Transaction(address=0x55, tx=0xaa, rx=value), response)
                trace = judged(cases.simulate(c))
                report = assess(trace, c.intent)
                self.assertFalse(report["errors"])
                self.assertEqual(set(report["periods"]), {2004})
                edges = [r["t"]//4 for p, r in zip(trace, trace[1:]) if (p["bus"] ^ r["bus"]) & 1]
                self.assertEqual(len(edges), 76)
                low = [b-a for a, b in zip(edges[::2], edges[1::2])]
                self.assertEqual(low, [250]*18+[252]+[250]*18+[254])
                self.assertEqual([e["t"]//4 for e in report["events"] if e["kind"] != "BIT"],
                                 [235, 9952, 19633])

    def test_status_projection(self):
        c = cases.Case("normal", cases.Transaction())
        raw = cases.simulate(c)
        seen, dropped = replay.visible(raw)
        self.assertEqual(dropped, {str(k): 1 for k in replay.ALIASES})
        self.assertEqual(len(raw)-len(seen), 8)
        i = next(i for i, (p, r) in enumerate(zip(raw, raw[1:]), 1) if p["pc"]+32 == r["pc"])
        for field in ("oe", "out", "target_oe", "bus", "rx", "rx_valid"):
            altered = raw.copy()
            altered[i] = dict(altered[i], **{field: altered[i][field] ^ 1})
            with self.subTest(field=field), self.assertRaises(ValueError):
                replay.visible(altered)
        altered = raw.copy()
        altered[i] = dict(altered[i], state="WAIT")
        self.assertIn(altered[i], replay.visible(altered)[0])

    def test_hidden_short_stretch(self):
        for kind, cycle in (("", 2004), ("-short", 2000)):
            for delay in range(4):
                name = "first"+kind+"-"+str(delay)
                case = cases.Case(name, cases.Transaction(), stretches={1: delay} if delay else {})
                report = assess(judged(cases.simulate(case)), case.intent)
                self.assertEqual(min(report["periods"]), cycle-delay)
                self.assertEqual({e["kind"] for e in report["errors"]},
                                 {"clock_frequency"} if kind and delay else set())

    def test_stretched_setup_boundary(self):
        for delay in (1, 2, 3, 20, 1000, 199991):
            for margin in (50, 49):
                c = cases.Case("setup", cases.Transaction(address=0x55, rx=0xaa),
                               response=1000+delay-margin, stretches=dict.fromkeys(range(1, 39), delay))
                report = assess(judged(cases.simulate(c)), c.intent)
                self.assertEqual({e["kind"] for e in report["errors"]},
                                 set() if margin == 50 else {"data_setup"})

    def test_nack_with_stretch_at_every_release(self):
        words = [int(w, 16) for w in cases.image()["words"]]
        for rejected, total in (("address", 10), ("data", 19), ("read_address", 29)):
            for n in range(1, total+1):
                for delay in (199987, 199991, 199992, None):
                    expiry = n if delay in (199992, None) else None
                    stretches = dict.fromkeys(range(1, total+1), 199991)
                    stretches[n] = delay
                    t = cases.Transaction(nack=rejected, timeout_release=expiry)
                    c = cases.Case("mixed", t, stretches=stretches, warm=True)
                    trace = judged(cases.simulate(c))
                    self.assertFalse(assess(trace, t)["errors"])
                    self.assertEqual((trace[-1]["rx"], trace[-1]["rx_valid"]), (0x5a, 0))
                    self.assertEqual(list(replay.decisions(c, trace, words)),
                                     list(stretches.items())[:expiry or total])

    def test_latest_halt_on_all_four_paths(self):
        timing = certificate.timing()
        self.assertEqual(timing["min_sampling_interval_ticks"], 2001)
        for rejected, n in ((None, 38), ("address", 10), ("data", 19), ("read_address", 29)):
            for expiry in (False, True):
                stretches = dict.fromkeys(range(1, n+1), 199991)
                if expiry:
                    stretches[n] = 199992
                t = cases.Transaction(nack=rejected, timeout_release=n if expiry else None)
                c = cases.Case("latest", t, response=690, stretches=stretches)
                report = assess(judged(cases.simulate(c)), t)
                self.assertFalse(report["errors"])
                key = "latest_expiry_halt_clocks" if expiry else "latest_completion_clocks"
                self.assertEqual(report["halt"], 4*timing[key][rejected or "ok"])


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = json.loads((run.EVIDENCE/run.RECEIPT).read_bytes())
        cls.raw = run.rows.seven.unpack(run.EVIDENCE)

    def test_complete_measurements(self):
        result = run.replay_audit()
        obs = result["observations"]
        self.assertEqual(obs["accepted_outcomes"], {"OK": 506, "TIMEOUT": 85, "NACK": 4})
        self.assertEqual(obs["g55_matches"], 572)
        self.assertEqual(obs["halt_delta_clocks"], {"0": 493, "40": 3, "-10": 72, "-8": 2, "-6": 2})
        warm = obs["warm_take_rx_valid"]
        for bits in range(8):
            self.assertEqual(warm[f"partial-{bits}"], [bits, 0x5a, 0])
        self.assertEqual(warm["partial-8"], [8, 0xa5, 1])
        self.assertEqual(set(result["selectors"]["trace"]["offsets"]), set(selectors.NAMES))
        self.assertEqual(result["selectors"]["trace"]["edges"], 310527)

    def test_stale_data_and_receipts(self):
        for key in ("versions", "simulation_inputs", "netlist_sha256"):
            changed = dict(self.receipt, **{key: "wrong"})
            with self.subTest(key=key), self.assertRaises(ValueError):
                run.validate(changed, self.raw)
        for k in self.receipt["backends"]:
            changed = deepcopy(self.receipt)
            changed["backends"][k]["cases"] -= 1
            with self.subTest(backend=k), self.assertRaises(ValueError):
                run.validate(changed, self.raw)
        case = next(cases.cases())
        record = json.loads(self.raw.split(b"\n", 1)[0])
        for column in ("rx", "rx_valid", "pc", "bus", "oe"):
            changed = deepcopy(record)
            changed[-1][-1][cases.FIELDS.index(column)] ^= 1
            with self.subTest(column=column), self.assertRaises(ValueError):
                replay.measured(case, json.dumps(changed, separators=(",", ":")).encode())


if __name__ == "__main__":
    unittest.main()
