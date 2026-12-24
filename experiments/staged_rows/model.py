# SPDX-License-Identifier: Apache-2.0
"""STAGE is a TAKE plus a second destination receiving the pre-edge scratch byte."""
from __future__ import annotations

from experiments.dense_store import model as dense
from experiments.resident_io.traces import check
from experiments.timed_rows import model as base
from . import assembler, rtl

State = base.State


def transition(s, word, pins, tx, *, valid=True, enable=True, reset=False):
    stage = word & 0x1f01 == 0x1b01
    value = s.scratch if stage and valid and enable and not reset and s.mode < 2 else None
    state, rx = base.transition(s, word - int(stage), pins, tx, valid=valid, enable=enable, reset=reset)
    return state, rx, value


class Device(base.Device):
    def _register(self, n):
        return rtl.ID if n == 7 else super()._register(n)

    def _engine_comb(self, running, enable):
        state = State(self.pc, self.state, self.wait_left, self.gpio_value, self.gpio_oe, self.scratch)
        word, valid = self._current_fetch()
        future, write, stage = transition(state, word, self.sampled_inputs, (self.tx_payload, self.tx_payload_alt),
                                          valid=valid, enable=enable, reset=not running)
        updates = dict(pc=future.pc, state=future.mode, wait_left=future.left, gpio_value=future.value,
                       gpio_oe=future.oe, scratch=future.scratch)
        if stage is not None:
            updates["tx_payload"] = stage
        return updates, int(write is not None), write or 0

    def load_program(self, image, *, compact=True):
        return dense.execute(self.tick, assembler.load_plan(image, compact=compact))


class Trace(dense.Trace):
    def __init__(self, kind="staged"):
        check(kind == "staged", "expected B2")
        self.chip = Device()
        self.offsets = {}
        self.records = bytearray()

    def load(self, name, image, *, compact=True):
        self.mark(name)
        return dense.execute(self._tick, assembler.load_plan(image, compact=compact))
