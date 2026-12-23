# SPDX-License-Identifier: Apache-2.0
import unittest

from experiments.event_program.host_restart_gap import measure


class HostRestartGapTest(unittest.TestCase):
    def test_exact_window_and_no_second_event_control(self):
        for name, delays, good in (("detector", (0, 1, 2), 7), ("feed_fixture", (1, 2), 3)):
            for delay in delays:
                with self.subTest(workload=name, delay=delay):
                    result = measure(name, delay)
                    self.assertFalse(any(result["no_second_event_expected_output_runs_after_first"].values()))
                    for offsets in result["scenarios"].values():
                        self.assertEqual([case[0] for case in offsets.values()],
                                         ["exact"] * good + ["missed"] * (10 - good))

    def test_early_feed_restart_counts_unassociated_marker(self):
        result = measure("feed_fixture")
        self.assertEqual(result["service_edge"], 7)
        self.assertEqual(result["no_second_event_expected_output_runs_after_first"], {4: [(9, 1)]})
        for offsets in result["scenarios"].values():
            self.assertTrue(all(outcome == "changed" and runs[4][1:] == [(9, 1)]
                                for outcome, runs in offsets.values()))
