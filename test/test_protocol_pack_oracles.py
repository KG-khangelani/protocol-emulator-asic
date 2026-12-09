# SPDX-License-Identifier: Apache-2.0
"""Offline unit tests for Path 1 protocol-pack programs and independent oracles."""
from __future__ import annotations

from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assembler import assemble
from experiments.protocol_pack import run as protocol_run
from experiments.protocol_pack.oracles import (
    JtagTapTarget,
    WS_RESET_MIN,
    assess_jtag,
    assess_ps2,
    build_ps2_waveform,
    decode_ws2812b,
    odd_parity_bit,
)

PACK = ROOT / 'experiments/protocol_pack'


def _synth_ws2812b_trace(b0: int, b1: int, *, t0h: int = 20, t1h: int = 40,
                         period: int = 62, reset_low: int = 2600) -> list[dict]:
    rows = []
    edge = 1
    rows.append({'edge': edge, 'out': 0, 'oe': 1, 'status': 0x20})
    edge += 1
    for byte in (b0, b1):
        for bit_idx in range(7, -1, -1):
            bit = (byte >> bit_idx) & 1
            hi = t1h if bit else t0h
            for _ in range(hi):
                rows.append({'edge': edge, 'out': 1, 'oe': 1, 'status': 0x20})
                edge += 1
            for _ in range(period - hi):
                rows.append({'edge': edge, 'out': 0, 'oe': 1, 'status': 0x20})
                edge += 1
    for _ in range(reset_low):
        rows.append({'edge': edge, 'out': 0, 'oe': 1, 'status': 0x20})
        edge += 1
    rows.append({'edge': edge, 'out': 0, 'oe': 0, 'status': 0xA0})
    return rows


class ProtocolPackOracleTests(unittest.TestCase):
    def test_netlist_reader_accepts_bounded_member_without_reinterpretation(self):
        expected = b'module tt_um_khangelani_protocol_emulator; endmodule\n'
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'netlist.zip'
            for compression in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                with self.subTest(compression=compression):
                    with zipfile.ZipFile(archive, 'w', compression=compression) as zf:
                        zf.writestr(protocol_run.NETLIST_MEMBER, expected)
                    self.assertEqual(protocol_run.read_bounded_netlist(archive), expected)

    def test_netlist_reader_rejects_other_codecs_before_opening_member(self):
        with tempfile.TemporaryDirectory() as directory:
            archive = Path(directory) / 'netlist.zip'
            for compression in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA, 99):
                for understated_size in (False, True):
                    with self.subTest(compression=compression, understated_size=understated_size):
                        codec = zipfile.ZIP_STORED if compression == 99 else compression
                        with zipfile.ZipFile(archive, 'w', compression=codec) as zf:
                            zf.writestr(protocol_run.NETLIST_MEMBER, b'netlist bytes')
                        raw = bytearray(archive.read_bytes())
                        central = raw.index(b'PK\x01\x02')
                        struct.pack_into('<H', raw, 8, compression)
                        struct.pack_into('<H', raw, central + 10, compression)
                        if understated_size:
                            struct.pack_into('<I', raw, 22, 1)
                            struct.pack_into('<I', raw, central + 24, 1)
                        archive.write_bytes(raw)
                        with mock.patch.object(zipfile.ZipFile, 'open') as open_member:
                            with self.assertRaisesRegex(ValueError, 'unsupported netlist compression method'):
                                protocol_run.read_bounded_netlist(archive)
                            open_member.assert_not_called()

    def test_netlist_reader_rejects_unsafe_metadata_before_decompression(self):
        cases = (
            ('compressed netlist size', protocol_run.MAX_NETLIST_BYTES,
             protocol_run.MAX_NETLIST_COMPRESSED_BYTES + 1),
            ('netlist size', protocol_run.MAX_NETLIST_BYTES + 1,
             protocol_run.MAX_NETLIST_COMPRESSED_BYTES),
            ('compression ratio', protocol_run.MAX_NETLIST_COMPRESSION_RATIO + 1, 1),
        )
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / 'netlist.zip'
            archive_path.write_bytes(b'placeholder')
            for message, file_size, compress_size in cases:
                with self.subTest(message=message):
                    info = mock.Mock(file_size=file_size, compress_size=compress_size,
                                     compress_type=zipfile.ZIP_DEFLATED)
                    info.is_dir.return_value = False
                    archive = mock.MagicMock()
                    archive.__enter__.return_value = archive
                    archive.getinfo.return_value = info
                    with mock.patch.object(protocol_run.zipfile, 'ZipFile', return_value=archive):
                        with self.assertRaisesRegex(ValueError, message):
                            protocol_run.read_bounded_netlist(archive_path)
                    archive.open.assert_not_called()

    def test_netlist_reader_caps_output_even_when_metadata_understates_it(self):
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / 'netlist.zip'
            archive_path.write_bytes(b'placeholder')
            info = mock.Mock(file_size=1, compress_size=1, compress_type=zipfile.ZIP_DEFLATED)
            info.is_dir.return_value = False
            stream = mock.MagicMock()
            stream.__enter__.return_value = stream
            stream.read.return_value = b'x' * (protocol_run.MAX_NETLIST_BYTES + 1)
            archive = mock.MagicMock()
            archive.__enter__.return_value = archive
            archive.getinfo.return_value = info
            archive.open.return_value = stream
            with mock.patch.object(protocol_run.zipfile, 'ZipFile', return_value=archive):
                with self.assertRaisesRegex(ValueError, 'does not match ZIP metadata'):
                    protocol_run.read_bounded_netlist(archive_path)
            stream.read.assert_called_once_with(protocol_run.MAX_NETLIST_BYTES + 1)

    def test_all_three_programs_assemble_cleanly_within_128_words(self):
        expected = {
            'ws2812b_tx': (18, 'FIXED_DISPATCH'),
            'jtag_tap_scan': (60, 'FIXED_DISPATCH'),
            'ps2_rx': (24, 'INPUT_DEPENDENT'),
        }
        for name, (words, sched) in expected.items():
            img = assemble((PACK / f'{name}.asm').read_text(encoding='utf-8'))
            self.assertEqual(len(img['words']), words, name)
            self.assertEqual(img['schedule']['status'], sched, name)
            self.assertEqual(img['warnings'], [], name)

    def test_ws2812b_oracle_accepts_valid_and_rejects_timing_faults(self):
        good = decode_ws2812b(_synth_ws2812b_trace(0xA5, 0x3C), (0xA5, 0x3C))
        self.assertTrue(good['accepted'], good)
        self.assertEqual(good['decoded_bytes'], [0xA5, 0x3C])

        short_t0h = decode_ws2812b(_synth_ws2812b_trace(0xA5, 0x3C, t0h=8), (0xA5, 0x3C))
        self.assertFalse(short_t0h['accepted'])
        self.assertTrue(any(e['kind'] == 'high_width_out_of_spec' for e in short_t0h['errors']))

        short_reset = decode_ws2812b(_synth_ws2812b_trace(0xA5, 0x3C, reset_low=WS_RESET_MIN - 100), (0xA5, 0x3C))
        self.assertFalse(short_reset['accepted'])
        self.assertTrue(any(e['kind'] == 'reset_latch_too_short' for e in short_reset['errors']))

    def test_jtag_tap_model_walks_ir_and_dr_and_flags_bad_setup(self):
        target = JtagTapTarget(idcode=0x5A, scratch=0xC3)
        # Drive 5x TMS=1 -> TLR, 0 -> RTI, 1,1,0,0 -> Shift-IR
        def clk(edge, tms, tdi=0):
            target.step(edge, 0, tms, tdi)
            target.step(edge + 1, 0, tms, tdi)
            return target.step(edge + 2, 1, tms, tdi)

        e = 1
        for tms in (1, 1, 1, 1, 1, 0, 1, 1, 0, 0):
            clk(e, tms)
            e += 3
        self.assertEqual(target.state, 'SHIFT_IR')
        # Shift IR = 0x02 (SCRATCH), LSB-first, TMS=1 on bit 7
        for i in range(8):
            clk(e, 1 if i == 7 else 0, (0x02 >> i) & 1)
            e += 3
        self.assertEqual(target.state, 'EXIT1_IR')
        for tms in (1, 1, 0, 0):
            clk(e, tms)
            e += 3
        self.assertEqual(target.state, 'SHIFT_DR')
        captured = 0
        for i in range(8):
            tdo = target.step(e, 0, 1 if i == 7 else 0, (0x9E >> i) & 1)
            target.step(e + 1, 0, 1 if i == 7 else 0, (0x9E >> i) & 1)
            target.step(e + 2, 1, 1 if i == 7 else 0, (0x9E >> i) & 1)
            captured |= (tdo << i)
            e += 3
        for tms in (1, 0):
            clk(e, tms)
            e += 3
        target.step(e, 0, 0, 0)
        res = assess_jtag(
            [{'edge': 1, 'oe': 0x0D, 'status': 0x20}, {'edge': e, 'oe': 0x00, 'status': 0xA0}],
            target,
            expected_ir=0x02,
            expected_dr_in=0x9E,
            expected_dr_out=0xC3,
            rx_byte=captured,
            rx_valid=1,
        )
        self.assertTrue(res['accepted'], res)
        self.assertEqual(target.scratch, 0x9E)

        # Negative control: TDI changing simultaneously on rising TCK must flag setup error
        bad_target = JtagTapTarget()
        bad_target.step(1, 0, 0, 0)
        bad_target.step(2, 1, 0, 1)
        self.assertTrue(bad_target.setup_errors)

    def test_ps2_oracle_checks_parity_and_bus_ownership(self):
        self.assertEqual(odd_parity_bit(0x1C), 0)  # 3 ones -> parity 0
        self.assertEqual(odd_parity_bit(0xF0), 1)  # 4 ones -> parity 1
        self.assertEqual(odd_parity_bit(0x00), 1)
        self.assertEqual(odd_parity_bit(0xFF), 1)
        wf = build_ps2_waveform(0x1C, half_clocks=20, setup_clocks=5, idle_lead=10)
        self.assertGreater(len(wf), 200)
        ok = assess_ps2(
            [{'edge': 1, 'out': 0x08, 'oe': 0x38, 'status': 0xA0}],
            expected_byte=0x1C, expect_chip_ok=True, expect_host_valid=True,
            rx_byte=0x1C, rx_valid=1,
        )
        self.assertTrue(ok['accepted'], ok)
        # Wrong parity bit (1 instead of 0 for 0x1C) must be rejected by host validator
        bad_par = assess_ps2(
            [{'edge': 1, 'out': 0x18, 'oe': 0x38, 'status': 0xA0}],
            expected_byte=0x1C, expect_chip_ok=True, expect_host_valid=False,
            rx_byte=0x1C, rx_valid=1,
        )
        self.assertTrue(bad_par['accepted'], bad_par)
        # Driving CLK/DATA (oe bit 0) must fail bus ownership check
        bus_err = assess_ps2(
            [{'edge': 1, 'out': 0x08, 'oe': 0x39, 'status': 0xA0}],
            expected_byte=0x1C, expect_chip_ok=True, expect_host_valid=True,
            rx_byte=0x1C, rx_valid=1,
        )
        self.assertFalse(bus_err['accepted'])


if __name__ == '__main__':
    unittest.main()
