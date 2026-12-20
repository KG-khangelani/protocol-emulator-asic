# SPDX-License-Identifier: Apache-2.0
"""Independent A3 timing oracle. Count enabled edges and remember both targets in a tuple."""
from __future__ import annotations

from experiments.dense_store import model as dense
from experiments.resident_io.traces import check
from tools.od128_sim import RUN, WAITING
from . import assembler, rtl


class Device(dense.Device):
    def __init__(self):
        super().__init__("seven")
        self.pending = None

    def _register(self, n):
        return rtl.ID if n == 7 else super()._register(n)

    def _engine_comb(self, running, enable):
        if not running:
            self.pending = None
            return super()._engine_comb(False, enable)
        if self.pending is not None:
            if not enable:
                return {}, 0, 0
            count, mask, level, match, miss = self.pending
            if count > 1:
                self.pending = (count-1, mask, level, match, miss)
                return {}, 0, 0
            self.pending = None
            destination = match if bool(self.sampled_inputs & mask) == level else miss
            return dict(pc=destination, state=RUN), 0, 0
        if enable and self.state == RUN:
            word, valid = self._current_fetch()
            if valid and word & 0xc3000000 == 0xc3000000:
                clocks = 2+2*(word & 255)
                pin, level = (word >> 27) % 8, (word >> 26) % 2
                self.pending = (clocks-1, 1 << pin, level, word >> 8 & 255, word >> 16 & 255)
                # Start fresh sequencer control while retaining the GPIO registers.
                return dict(state=WAITING, wait_left=0, wait_is_input=0, wait_timeout_jump=0, wait_timeout_skip=0,
                            wait_failure_pc=0, loop_active=0, loop_remaining=0, loop_start=0, loop_end=0,
                            phase_active=0, phase_prepared=0, shift_active=0, shift_period=0, shift_bits_done=0), 0, 0
        return super()._engine_comb(running, enable)

    def load_program(self, image, *, compact=True):
        return dense.execute(self.tick, assembler.load_plan(image, compact=compact))


class Trace(dense.Trace):
    def __init__(self, kind="choice"):
        check(kind == "choice", "A3 target required")
        self.chip = Device()
        self.records = bytearray()
        self.offsets = {}

    def load(self, name, image, *, compact=True):
        self.mark(name)
        return dense.execute(self._tick, assembler.load_plan(image, compact=compact))
