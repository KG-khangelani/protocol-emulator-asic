# SPDX-License-Identifier: Apache-2.0
"""Offline unit tests for Manchester TX/CDR RX assembly and independent wire oracles."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import assemble
from experiments.manchester.oracles import (
    NOMINAL_HALF,
    assess_manchester_rx,
    build_manchester_waveform,
    decode_manchester_tx,
)

DIR = ROOT / 'experiments/manchester'


class ManchesterOracleTests(unittest.TestCase):
    def test_programs_assemble_cleanly_within_128_words(self):
        tx_img = assemble((DIR / 'manchester_tx.asm').read_text(encoding='utf-8'))
        rx_img = assemble((DIR / 'manchester_rx.asm').read_text(encoding='utf-8'))
        self.assertEqual(len(tx_img['words']), 92)
        self.assertEqual(len(rx_img['words']), 65)
        self.assertEqual(tx_img['warnings'], [])
        self.assertEqual(rx_img['warnings'], [])
        self.assertEqual(tx_img['schedule']['status'], 'INPUT_DEPENDENT')
        self.assertEqual(rx_img['schedule']['status'], 'INPUT_DEPENDENT')

    def test_tx_oracle_decodes_valid_zero_skew_frame_and_rejects_faults(self):
        for payload in (0x00, 0xFF, 0xA5, 0x5A, 0x81, 0x3C):
            wf = build_manchester_waveform(payload, half_clocks=NOMINAL_HALF, idle_lead=12, idle_tail=NOMINAL_HALF)
            rows = [
                {'edge': i + 1, 'out': bit, 'oe': 1, 'status': 0x20}
                for i, bit in enumerate(wf)
            ]
            rows.append({'edge': len(wf) + 1, 'out': 0, 'oe': 0, 'status': 0xA0})
            res = decode_manchester_tx(rows, payload)
            self.assertTrue(res['accepted'], (hex(payload), res))
            self.assertEqual(res['decoded_byte'], payload)
            self.assertEqual(res['sync_widths'], [25, 50, 25])
            self.assertEqual(res['half_bit_widths'], [(25, 25)] * 8)

        # Inject a 1-clock half-bit skew on bit 0: strict zero-skew oracle must reject.
        bad_wf = build_manchester_waveform(0xA5, half_clocks=NOMINAL_HALF, idle_lead=12, idle_tail=NOMINAL_HALF)
        bad_rows = [{'edge': i + 1, 'out': bit, 'oe': 1, 'status': 0x20} for i, bit in enumerate(bad_wf)]
        bad_rows.append({'edge': len(bad_wf) + 1, 'out': 0, 'oe': 0, 'status': 0xA0})
        # Flip one clock right before bit 0's mid-bit edge (12 + 100 + 24)
        bad_rows[12 + 100 + 24]['out'] ^= 1
        skewed = decode_manchester_tx(bad_rows, 0xA5)
        self.assertFalse(skewed['accepted'])
        self.assertTrue(any(e['kind'] == 'non_uniform_first_half' for e in skewed['errors']))

        # Inject a Manchester coding violation on bit 3.
        viol_wf = build_manchester_waveform(0xA5, half_clocks=NOMINAL_HALF, idle_lead=12,
                                            idle_tail=NOMINAL_HALF, violate_bit=3)
        viol_rows = [{'edge': i + 1, 'out': bit, 'oe': 1, 'status': 0x20} for i, bit in enumerate(viol_wf)]
        viol_rows.append({'edge': len(viol_wf) + 1, 'out': 0, 'oe': 0, 'status': 0xA0})
        viol = decode_manchester_tx(viol_rows, 0xA5)
        self.assertFalse(viol['accepted'])
        self.assertTrue(any(e['kind'] == 'manchester_coding_violation' for e in viol['errors']))

        # Pin left driven at HALT must be rejected.
        not_rel = list(rows)
        not_rel[-1] = {'edge': len(wf) + 1, 'out': 0, 'oe': 1, 'status': 0xA0}
        self.assertFalse(decode_manchester_tx(not_rel, 0x3C)['accepted'])

    def test_rx_oracle_checks_bus_ownership_and_status_gating(self):
        ok_rows = [
            {'edge': 1, 'out': 0x00, 'oe': 0x18, 'status': 0x20},
            {'edge': 2, 'out': 0x08, 'oe': 0x18, 'status': 0xA0},
        ]
        good = assess_manchester_rx(ok_rows, expected_byte=0xA5, expect_ok=True, rx_byte=0xA5, rx_valid=1)
        self.assertTrue(good['accepted'])
        self.assertTrue(good['host_accepted'])

        # Driving uio[1] (MAN_RX) or uio[0] (dummy TX) violates open-drain RX safety.
        driven = [
            {'edge': 1, 'out': 0x00, 'oe': 0x19, 'status': 0x20},
            {'edge': 2, 'out': 0x08, 'oe': 0x18, 'status': 0xA0},
        ]
        bad_drive = assess_manchester_rx(driven, expected_byte=0xA5, expect_ok=True, rx_byte=0xA5, rx_valid=1)
        self.assertFalse(bad_drive['accepted'])
        self.assertTrue(any(e['kind'] == 'bus_pin_driven_during_rx' for e in bad_drive['errors']))

        # Late-bit coding violation: raw rx_valid=1, but FRAME_ERR=1 prevents host acceptance.
        err_rows = [
            {'edge': 1, 'out': 0x00, 'oe': 0x18, 'status': 0x20},
            {'edge': 2, 'out': 0x10, 'oe': 0x18, 'status': 0xA0},
        ]
        rejected = assess_manchester_rx(err_rows, expected_byte=0xA5, expect_ok=False, rx_byte=0xA5, rx_valid=1)
        self.assertTrue(rejected['accepted'])
        self.assertFalse(rejected['host_accepted'])


if __name__ == '__main__':
    unittest.main()
