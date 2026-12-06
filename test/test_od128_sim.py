# SPDX-License-Identifier: Apache-2.0
"""Host-Python unit tests for tools/od128_sim.py across real protocol suites and VCD export."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import assemble
from tools.od128_sim import FAULTED, HALTED, Od128Chip, write_vcd
from experiments.protocol_pack.oracles import JtagTapTarget, assess_jtag, assess_ps2, build_ps2_waveform, decode_ws2812b
from experiments.manchester.oracles import assess_manchester_rx, build_manchester_waveform, decode_manchester_tx


class Od128SimTests(unittest.TestCase):
    def test_ws2812b_jtag_ps2_manchester_pass_independent_oracles_on_host(self):
        # 1. WS2812B TX
        ws_img = assemble((ROOT / 'experiments/protocol_pack/ws2812b_tx.asm').read_text(encoding='utf-8'))
        chip = Od128Chip()
        chip.load_program(ws_img, payloads={'TX0': 0xA5, 'TX1': 0x3C}, idle_inputs=0)
        rows = []
        for n in range(1, ws_img['schedule']['halt_edge'] + 5):
            o = chip.tick(rst_n=1, ena=1, ui_in=0, uio_in=0)
            rows.append({'edge': n, 'out': o['uio_out'], 'oe': o['uio_oe'], 'status': o['uo_out']})
        self.assertTrue(decode_ws2812b(rows, (0xA5, 0x3C))['accepted'])

        # 2. IEEE 1149.1 JTAG TAP
        jtag_img = assemble((ROOT / 'experiments/protocol_pack/jtag_tap_scan.asm').read_text(encoding='utf-8'))
        target = JtagTapTarget(idcode=0x5A, scratch=0xC3)
        chip = Od128Chip()
        chip.load_program(jtag_img, payloads={'TX0': 0x01, 'TX1': 0x00}, idle_inputs=0)
        rows, tdo = [], 0
        for n in range(1, jtag_img['schedule']['halt_edge'] + 5):
            o = chip.tick(rst_n=1, ena=1, ui_in=0, uio_in=(tdo << 1))
            tdi = (o['uio_out'] & 1) if (o['uio_oe'] & 1) else 0
            tck = ((o['uio_out'] >> 2) & 1) if (o['uio_oe'] & 4) else 0
            tms = ((o['uio_out'] >> 3) & 1) if (o['uio_oe'] & 8) else 0
            tdo = target.step(n, tck, tms, tdi)
            rows.append({'edge': n, 'out': o['uio_out'], 'oe': o['uio_oe'], 'tdo': tdo, 'status': o['uo_out']})
        rx_b, rx_v = chip.read_runtime_register(2), chip.read_runtime_register(3)
        self.assertTrue(assess_jtag(rows, target, expected_ir=0x01, expected_dr_in=0x00,
                                    expected_dr_out=0x5A, rx_byte=rx_b, rx_valid=rx_v)['accepted'])

        # 3. PS/2 RX
        ps2_img = assemble((ROOT / 'experiments/protocol_pack/ps2_rx.asm').read_text(encoding='utf-8'))
        chip = Od128Chip()
        chip.load_program(ps2_img, idle_inputs=0x03)
        wf = build_ps2_waveform(0x5A, half_clocks=80, setup_clocks=20, idle_lead=40)
        rows, halted = [], 0
        for n in range(1, len(wf) + 200):
            c, d = wf[n - 1] if n <= len(wf) else (1, 1)
            o = chip.tick(rst_n=1, ena=1, ui_in=0, uio_in=(c | (d << 1)))
            rows.append({'edge': n, 'in': c | (d << 1), 'out': o['uio_out'], 'oe': o['uio_oe'], 'status': o['uo_out']})
            if chip.state == HALTED:
                halted += 1
                if halted >= 4:
                    break
        self.assertTrue(assess_ps2(rows, expected_byte=0x5A, expect_chip_ok=True, expect_host_valid=True,
                                   rx_byte=chip.read_runtime_register(2), rx_valid=chip.read_runtime_register(3))['accepted'])

        # 4. Manchester TX -> RX loopback + CDR fast drift
        tx_img = assemble((ROOT / 'experiments/manchester/manchester_tx.asm').read_text(encoding='utf-8'))
        rx_img = assemble((ROOT / 'experiments/manchester/manchester_rx.asm').read_text(encoding='utf-8'))
        chip = Od128Chip()
        chip.load_program(tx_img, payloads={'TX0': 0xA5, 'TX1': 0x00}, idle_inputs=0)
        tx_rows, pad, halted = [], 0, 0
        for n in range(1, 700):
            o = chip.tick(rst_n=1, ena=1, ui_in=0, uio_in=pad)
            tx_rows.append({'edge': n, 'in': pad, 'out': o['uio_out'], 'oe': o['uio_oe'], 'status': o['uo_out']})
            pad = (o['uio_out'] & 1) if (o['uio_oe'] & 1) else 0
            if chip.state == HALTED:
                halted += 1
                if halted >= 4:
                    break
        tx_res = decode_manchester_tx(tx_rows, 0xA5)
        self.assertTrue(tx_res['accepted'])
        chip_rx = Od128Chip()
        chip_rx.load_program(rx_img, payloads={'TX0': 0xFF, 'TX1': 0xFF}, idle_inputs=0)
        wire = [0] * 16 + tx_res['wire_levels'] + [0] * 24
        rx_rows, halted = [], 0
        for n in range(1, len(wire) + 200):
            b = wire[n - 1] if n <= len(wire) else 0
            o = chip_rx.tick(rst_n=1, ena=1, ui_in=0, uio_in=(b << 1))
            rx_rows.append({'edge': n, 'in': b << 1, 'out': o['uio_out'], 'oe': o['uio_oe'], 'status': o['uo_out']})
            if chip_rx.state == HALTED:
                halted += 1
                if halted >= 4:
                    break
        self.assertTrue(assess_manchester_rx(rx_rows, expected_byte=0xA5, expect_ok=True,
                                             rx_byte=chip_rx.read_runtime_register(2),
                                             rx_valid=chip_rx.read_runtime_register(3))['accepted'])

        # 5. CDR RX at +19% fast (H=21)
        chip_fast = Od128Chip()
        chip_fast.load_program(rx_img, payloads={'TX0': 0xFF, 'TX1': 0xFF}, idle_inputs=0)
        wf_fast = build_manchester_waveform(0xA5, half_clocks=21)
        rx_rows, halted = [], 0
        for n in range(1, len(wf_fast) + 200):
            b = wf_fast[n - 1] if n <= len(wf_fast) else 0
            o = chip_fast.tick(rst_n=1, ena=1, ui_in=0, uio_in=(b << 1))
            rx_rows.append({'edge': n, 'in': b << 1, 'out': o['uio_out'], 'oe': o['uio_oe'], 'status': o['uo_out']})
            if chip_fast.state == HALTED:
                halted += 1
                if halted >= 4:
                    break
        self.assertTrue(assess_manchester_rx(rx_rows, expected_byte=0xA5, expect_ok=True,
                                             rx_byte=chip_fast.read_runtime_register(2),
                                             rx_valid=chip_fast.read_runtime_register(3))['accepted'])

    def test_vcd_export_and_illegal_fault_handling(self):
        chip = Od128Chip()
        # Load an invalid word (reserved HALT bits) directly via public pins -> FAULT
        chip.tick(rst_n=0, ena=0, ui_in=0, uio_in=0)
        chip.tick(rst_n=1, ena=1, ui_in=0xE5, uio_in=0)
        for i, byte in enumerate((0x01, 0x00, 0x00, 0x80)):
            chip.tick(rst_n=1, ena=1, ui_in=0xC0 | i, uio_in=byte)
        chip.tick(rst_n=1, ena=1, ui_in=0xE0, uio_in=1)
        chip.tick(rst_n=1, ena=0, ui_in=0x00, uio_in=0)
        out = chip.tick(rst_n=1, ena=1, ui_in=0x00, uio_in=0)
        self.assertEqual(chip.state, FAULTED)
        with tempfile.TemporaryDirectory() as tmp:
            vcd = Path(tmp) / 'trace.vcd'
            write_vcd(vcd, [{'in': 0, 'out': out['uio_out'], 'oe': out['uio_oe'],
                             'status': out['uo_out'], 'pc': chip.pc, 'state': chip.state}])
            text = vcd.read_text(encoding='utf-8')
            self.assertIn('$scope module od128_sram_v1 $end', text)
            self.assertIn('#10', text)


if __name__ == '__main__':
    unittest.main()
