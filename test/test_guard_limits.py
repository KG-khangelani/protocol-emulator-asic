# SPDX-License-Identifier: Apache-2.0
"""Raw-time sensitivity and sticky-halt controls for the alternating checks."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.checked_reply import limits
from experiments.checked_reply.firmware import compile_endpoint
from experiments.resident_io.traces import Trace
from experiments.token_crosscheck import check_nak
from experiments.token_reply.boundaries import raw
from experiments.token_reply.firmware import compile_endpoint as original


class GuardLimitsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = Trace()
        cls.cases = limits.paired(cls.trace, dict(G20=original(63, 10).image,
                                                 G30=compile_endpoint(63, 10).image))

    def test_fixture_and_replay_budget(self):
        self.assertEqual(limits.REQUEST, raw(1343)+[2]*100)
        check_nak(limits.NAK)
        self.assertEqual((limits.DRIVE, limits.RELEASE, limits.STOP), (1333, 1966, 2226))
        self.assertEqual(self.trace.summary()["cases"], 34)
        self.assertEqual(self.trace.summary()["edges"], 129532)
        self.assertEqual(len(self.trace.records), 129532*6)
        for version in ("G20", "G30"):
            for name in ("clean", "conflicting_readback", "SE1_between_windows"):
                self.assertEqual(self.cases[name][version], dict(drive_ticks=633, halt_tick=None))

    def test_silence_can_be_sticky(self):
        for name in ("sparse_SE0", "sparse_K"):
            self.assertEqual(self.cases[name]["G20"], dict(drive_ticks=633, halt_tick=None, retry_ticks=633))
            self.assertEqual(self.cases[name]["G30"], dict(drive_ticks=0, halt_tick=1188, retry_ticks=0))
        self.assertEqual(self.cases["SE1_before_drive"]["G30"],
                         dict(drive_ticks=0, halt_tick=None, retry_ticks=633))
        self.assertEqual(self.cases["SE1_before_drive"]["G20"]["drive_ticks"], 633)

    def test_unobserved_wire_and_phase_control(self):
        wave = dict(limits.selected())["neither"]
        self.assertEqual(set(wave[1133:1200]), {1, 2})
        self.assertEqual(set(wave[1200:]), {0, 3})
        for name in ("no_SE0", "no_J", "neither"):
            self.assertEqual(self.cases[name]["G30"]["drive_ticks"], 633)
        for name in ("shift_no_SE0", "shift_no_J"):
            self.assertEqual(self.cases[name]["G30"]["drive_ticks"], 0)
        self.assertEqual(self.cases["neither"]["G30"]["retry_ticks"], 633)
        self.assertEqual(self.cases["neither"]["G20"]["halt_tick"], 1224)

    def test_single_tick_tradeoff_and_late_contention(self):
        for name, before, after in (("SE0_minus_5", 0, 633), ("SE1_minus_5", 633, 0),
                                    ("K_minus_4", 0, 0), ("K_minus_3", 633, 633), ("K_minus_1", 633, 633)):
            self.assertEqual(self.cases[name]["G20"]["drive_ticks"], before)
            self.assertEqual(self.cases[name]["G30"]["drive_ticks"], after)

    def test_crossed_oracles_fail(self):
        # Score the revised chip against a G20 prediction and vice versa.
        wave = dict(limits.selected())["SE0_minus_5"]
        for compiler, wrong in ((original, True), (compile_endpoint, False)):
            trace = Trace()
            trace.load("wrong", compiler(63, 10).image)
            trace.run([2]*6)
            with self.assertRaisesRegex(ValueError, "wrong reply|unexpected drive"):
                limits.transaction(trace, wave, wrong)

    def test_release_readback_and_clean_retry(self):
        # Extra model-only controls. The input at tick 1966 still sees the
        # preceding driven J. The output sampled after that edge is released.
        cases = (({1965}, 1968, None), ({1966}, None, 1970), ({1967}, 1971, 1971),
                 ({1966, 1967}, None, None), (range(1334, 1967), 1968, None))
        for forced_k, old_halt, new_halt in cases:
            for compiler, halt in ((original, old_halt), (compile_endpoint, new_halt)):
                with self.subTest(pulses=forced_k, program=compiler.__module__):
                    trace = Trace()
                    trace.load("case", compiler(63, 10).image)
                    trace.run([2]*6)
                    rows = trace.run(limits.REQUEST)
                    for tick in range(limits.DRIVE, limits.STOP):
                        line = rows[-1].value if rows[-1].oe else 2
                        rows.append(trace.edge(1 if tick in forced_k else line))
                    self.assertEqual([r.oe for r in rows], [0]*1333 + [3]*633 + [0]*260)
                    self.assertEqual([r.value for r in rows if r.oe], limits.NAK)
                    self.assertEqual(next((i for i, r in enumerate(rows) if r.halted), None), halt)
                    if halt is None:
                        retry = limits.transaction(trace, limits.REQUEST, compiler is compile_endpoint)
                        self.assertEqual(retry["drive_ticks"], 633)
                    else:
                        retry = trace.run(limits.REQUEST + [2]*893)
                        self.assertTrue(all(r.halted and not r.oe for r in retry))

    def test_disturbance_starts_against_independent_observation_sets(self):
        old = [{1149, 1183, 1216}, {1150, 1184, *range(1217, 1330)}]
        new = [set(range(1149+p, 1185, 2)) | set(range(1216+p, 1330, 2)) for p in (0, 1)]
        for kind, totals in (("one", (282, 250, 88, 56)), ("two", (276, 100, 176, 0)),
                             ("persistent", (119, 7, 112, 0))):
            before, after = set(), set()
            for pin in (0, 1):
                for onset in range(1133, 1333):
                    wave = limits.disturbance(onset, pin, kind)
                    stop = {"one": onset+1, "two": onset+2, "persistent": 1333}[kind]
                    changed = range(onset, stop)
                    for revised, schedule, escapes in ((False, old, before), (True, new, after)):
                        permit = limits.permits(wave, revised)
                        self.assertEqual(permit, schedule[pin].isdisjoint(changed))
                        if permit:
                            escapes.add((pin, onset))
                for escapes in (before, after):
                    starts = sorted(i for p, i in escapes if p == pin)
                    encoded = limits.ranges(starts)
                    self.assertEqual(starts, [x for a, b, step in encoded for x in range(a, b+1, step)])
            self.assertEqual((len(before), len(after), len(before-after), len(after-before)), totals)
            if kind == "one":
                self.assertEqual(after-before, {(1, tick) for tick in range(1218, 1330, 2)})


if __name__ == "__main__":
    unittest.main()
