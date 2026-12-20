# SPDX-License-Identifier: Apache-2.0
"""Cocotb entry point. Ordinary host discovery does not need a simulator."""
import os
from pathlib import Path
import sys

if os.getenv("SEVEN_I2C_BUS") == "1":
    import cocotb
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from experiments.seven_i2c import bench

    @cocotb.test()
    async def seven_public(dut):
        await bench.seven_public(dut)
