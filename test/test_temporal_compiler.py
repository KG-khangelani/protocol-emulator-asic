# SPDX-License-Identifier: Apache-2.0
"""Host unit tests for tools/temporal_compiler.py (Z3 SMT synthesis + od128_sim oracle checks)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.assembler import assemble
from tools.od128_sim import HALTED, Od128Chip
from tools.temporal_compiler import (
    prove_manchester_bounds,
    synthesize_manchester_tx,
    synthesize_uart_tx,
    synthesize_ws2812b,
)
from experiments.z3_compiler.run import verify_uart_wire, verify_ws2812b_wire
from experiments.manchester.oracles import decode_manchester_tx


def _run_sim(asm_src: str, tx0: int, tx1: int):
    img = assemble(asm_src)
    chip = Od128Chip()
    chip.load_program(img, payloads={"TX0": tx0, "TX1": tx1})
    trace = []
    for cyc in range(20000):
        uio_in = (chip.gpio_value & chip.gpio_oe) & 0xFF
        out = chip.tick(rst_n=1, ena=1, ui_in=0, uio_in=uio_in)
        trace.append({
            "cycle": cyc, "uio_out": out["uio_out"], "uio_oe": out["uio_oe"],
            "uo_out": out["uo_out"], "state": chip.state,
        })
        if chip.state == HALTED:
            return trace, img
    raise AssertionError("did not halt")


class TemporalCompilerTests(unittest.TestCase):
    def test_ws2812b_fabricfox_and_fmax_synthesis(self):
        # 4.75 MHz must be UNSAT; 5.0 MHz and 12.5 MHz and 69.42 MHz must be SAT and pass wire oracle
        unsat = synthesize_ws2812b(4.75)
        self.assertFalse(unsat["feasible"])
        self.assertEqual(unsat["status"], "UNSAT")

        for mhz, tx0, tx1 in [(12.5, 0xA5, 0x3C), (69.42, 0xF0, 0x0F)]:
            res = synthesize_ws2812b(mhz, tx0=tx0, tx1=tx1)
            self.assertTrue(res["feasible"])
            self.assertEqual(res["total_words"], 18)
            trace, _ = _run_sim(res["asm"], tx0, tx1)
            obs = verify_ws2812b_wire(trace, mhz, [tx0, tx1])
            self.assertEqual(obs["decoded_bytes"], [tx0, tx1])

    def test_manchester_5mbps_limit_and_10baset_unsat(self):
        bounds = prove_manchester_bounds(50.0)
        self.assertEqual(bounds["z3_proved_h_min_clks"], 5)
        self.assertEqual(bounds["10baset_10mbps_status"], "UNSAT")
        self.assertAlmostEqual(bounds["max_0skew_manchester_mbps"], 5.0, places=3)

        res = synthesize_manchester_tx(50.0, 5.0, tx0=0xC3)
        self.assertTrue(res["feasible"])
        self.assertEqual(res["half_bit_clks"], 5)
        trace, _ = _run_sim(res["asm"], 0xC3, 0x00)
        obs = decode_manchester_tx(
            [{"edge": r["cycle"], "out": r["uio_out"], "oe": r["uio_oe"], "status": r["uo_out"]} for r in trace],
            expected_byte=0xC3, nominal_half=5, half_tol=0,
        )
        self.assertTrue(obs["accepted"])
        self.assertEqual(obs["decoded_byte"], 0xC3)

    def test_uart_retarget_9op_and_7op(self):
        for isa, words in [("od128-sram-v1", 8), ("od128-min", 16)]:
            res = synthesize_uart_tx(69.42, 1000000, isa=isa, tx0=0x42, tx1=0xBD)
            self.assertTrue(res["feasible"])
            self.assertEqual(res["total_words"], words)
            self.assertLess(res["baud_error_pct"], 2.0)
            trace, _ = _run_sim(res["asm"], 0x42, 0xBD)
            self.assertEqual(verify_uart_wire(trace, res["bit_clks"], [0x42, 0xBD]), [0x42, 0xBD])


if __name__ == "__main__":
    unittest.main()
