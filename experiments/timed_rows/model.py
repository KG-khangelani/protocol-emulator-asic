# SPDX-License-Identifier: Apache-2.0
"""Executable edge semantics for B1 over the logical byte-array loader."""
from __future__ import annotations

from typing import NamedTuple

from experiments.dense_store import model as dense
from experiments.resident_io.traces import check
from . import assembler, rtl


class State(NamedTuple):
    pc: int = 0
    mode: int = 0
    left: int = 0
    value: int = 0
    oe: int = 0
    scratch: int = 0


def transition(s, word, pins, tx, *, valid=True, enable=True, reset=False):
    """Return next state and the byte written to the public store, if any."""
    if reset:
        return State(), None
    if not enable or s.mode in (2, 3):
        return s, None
    yes, no, first, top = word >> 24, word >> 16 & 255, word >> 13 & 7, word >> 11 & 3
    choose = bool(pins >> first & 1)
    value, oe, temp = s.value, s.oe, s.scratch
    write = None
    if not valid:
        return State(s.pc, 3, scratch=temp), None
    if top != 3:
        if top == 0 and word & 1024:
            return State(s.pc, 3, scratch=temp), None
        if top == 2:
            duration = (1+(word & 15))*(8 if word & 16 else 1)
        else:
            duration = (1+(word & 511))*(128 if word & 512 else 1)
        now = s.left if s.mode == 1 else duration
        finish = now <= 1
        if top == 1:
            choose = choose == bool(word & 1024)
            finish = finish or choose
        elif top == 2:
            second = word >> 7 & 7
            vetoed = (pins >> second & 1) == (word >> 5 & 1)
            hit = choose == bool(word & 64)
            if vetoed:
                finish, choose = True, False
            elif word & 1024:
                finish, choose = finish or not hit, hit and finish
            else:
                finish, choose = finish or hit, hit
        if not finish:
            return State(s.pc, 1, now-1, value, oe, temp), None
    else:
        action, data = word >> 8 & 7, word & 255
        mask, lane = 1 << (data >> 5), 1 << (data >> 2 & 7)
        if action == 0:
            oe = value = data
        elif action == 1 and data % 32 in (0, 1, 2):
            oe = (oe & ~mask) | (mask if data % 32 else 0)
            value = (value & ~mask) | (mask if data % 32 == 2 else 0)
        elif action == 2:
            high = bool(tx[data >> 1 & 1] & lane)
            release = high and (data & 1)
            oe = (oe & ~mask) | (0 if release else mask)
            value = (value & ~mask) | (mask if high and not release else 0)
        elif action == 3 and data % 2 == 0:
            temp = (temp & ~lane) | (lane if pins & mask else 0)
            if data & 2:
                write = temp
        elif action == 4:
            choose = temp == data
            temp = 0 if choose else (temp+1) % 256
        elif action == 5:
            temp = data
        elif action == 6 and data == 0:
            return State(s.pc, 2, 0, value, oe, temp), None
        elif action == 7 and first == 0:
            oe, value, choose = no, no & data, True
        else:
            return State(s.pc, 3, scratch=temp), None
    return State(yes if choose else no, 0, 0, value, oe, temp), write


class Device(dense.Device):
    def __init__(self):
        super().__init__("full")
        self.scratch = 0

    def _register(self, n):
        return rtl.ID if n == 7 else super()._register(n)

    def _engine_comb(self, running, enable):
        state = State(self.pc, self.state, self.wait_left, self.gpio_value, self.gpio_oe, self.scratch)
        word, valid = self._current_fetch()
        future, write = transition(state, word, self.sampled_inputs, (self.tx_payload, self.tx_payload_alt),
                                   valid=valid, enable=enable, reset=not running)
        return (dict(pc=future.pc, state=future.mode, wait_left=future.left, gpio_value=future.value,
                     gpio_oe=future.oe, scratch=future.scratch), int(write is not None), write or 0)

    def load_program(self, image, *, compact=True):
        return dense.execute(self.tick, assembler.load_plan(image, compact=compact))


class Trace(dense.Trace):
    def __init__(self, kind="rows"):
        check(kind == "rows", "expected B1")
        self.chip = Device()
        self.offsets = {}
        self.records = bytearray()

    def load(self, name, image, *, compact=True):
        self.mark(name)
        return dense.execute(self._tick, assembler.load_plan(image, compact=compact))
