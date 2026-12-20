# SPDX-License-Identifier: Apache-2.0
"""A logical byte-array loader with the independent v1 behavioral engine.

No valid bits, prefix register, word-zero bypass, read-address tag or
prefetch machinery. The executable contract reads the addressed bytes.
"""
from __future__ import annotations

from collections import namedtuple
from hashlib import sha256
from pathlib import Path

from experiments.resident_io.traces import check
from tools.od128_sim import Od128Chip
from .assembler import IDS, LIMIT, load_plan

Observation = namedtuple("Observation", "status value oe pc count error rx valid")


class Device(Od128Chip):
    def __init__(self, kind):
        super().__init__()
        check(kind in IDS, "unknown dense model")
        self.kind = kind
        self.program = bytearray()
        self.error = self.read_byte = 0

    def _current_fetch(self):
        if not self.program_ready or self.pc >= self.program_length:
            return 0, 0
        index = 4*self.pc
        check(index+4 <= len(self.program), "fetch in a hole")
        value = int.from_bytes(self.program[index:index+4], "little")
        # Mask removed raw groups to an invalid instruction. E0117
        # proves this reference relation for every possible word.
        if self.kind == "seven" and value >> 29 == 5 and (value >> 21 & 1 or (value >> 19 & 3) == 0):
            value = 0x80000001 | (value & 0x11c00000)
        return value, 1

    def _register(self, n):
        return {1: self.tx_payload, 2: self.rx_result, 3: self.rx_valid, 4: self.tx_payload_alt,
                5: self.program_bank, 6: self.pc, 7: IDS[self.kind],
                8: len(self.program)//4, 9: self.error}.get(n, 0)

    def outputs(self, ui_in):
        index = ui_in & 31
        state = (self.state << 6) | (self.program_ready << 5) | (self.pc & 31)
        data, enable = self.gpio_value, self.gpio_oe
        if ui_in >= 128:
            data = self._register(index) if index else self.program_length
            if not ui_in & 32:
                data = self.read_byte
            enable = 0 if ui_in & 64 else 255
        elif ui_in >= 96:
            state = self._register(index)
        return dict(uo_out=state, uio_out=data, uio_oe=enable)

    def _reject(self):
        self.error = 1
        self.program_length = self.program_ready = self.program_bank = 0

    def _write(self, ui, value):
        if ui in (0xe1, 0xe4):
            if ui == 0xe1:
                self.tx_payload = value
            else:
                self.tx_payload_alt = value
            self.rx_valid = 0
        elif not self.error:
            if ui == 0xe5:
                if value >= 32:
                    self._reject()
                else:
                    self.program_bank = value
                    self.program_ready = self.program_length = 0
            elif ui == 0xe0:
                if not 1 <= value <= len(self.program)//4:
                    self._reject()
                else:
                    self.program_ready, self.program_bank, self.program_length = 1, 0, value
            elif ui < 0xe0:
                offset = 32*self.program_bank+(ui & 31)
                first = offset & ~3
                if first > len(self.program) or first >= 4*LIMIT:
                    self._reject()
                else:
                    if first == len(self.program):
                        self.program.extend(bytes(4))
                    self.program[offset] = value
                    self.program_ready = 0

    def tick(self, *, rst_n=1, ena=1, ui_in=0, uio_in=0):
        check(rst_n in (0, 1) and ena in (0, 1) and 0 <= ui_in < 256 and 0 <= uio_in < 256,
              "invalid input byte or control")
        active = int(rst_n and self.program_ready and ui_in < 128)
        nxt, write, data = self._engine_comb(active, ena)
        if not rst_n:
            self.program.clear()
            self.error = self.read_byte = self.program_ready = self.program_length = self.program_bank = 0
            self.tx_payload = self.tx_payload_alt = self.rx_result = self.rx_valid = 0
            self.metastability_stage = self.sampled_inputs = 0
        else:
            self.sampled_inputs, self.metastability_stage = self.metastability_stage, uio_in
            if write:
                self.rx_result, self.rx_valid = data, 1
            if 0x80 <= ui_in < 0xa0:
                idx = self.program_bank*32 + ui_in-128
                self.read_byte = self.program[idx] if idx < len(self.program) else 0
            if ui_in >= 0xc0 and ena:
                self._write(ui_in, uio_in)
        for field, value in nxt.items():
            setattr(self, field, value)
        return self.outputs(ui_in)

    def load_program(self, image, *, compact=True):
        return execute(self.tick, load_plan(image, compact=compact))


def execute(tick, plan):
    """Check each step before issuing the next one, including identification."""
    for index, step in enumerate(plan["steps"]):
        actual = tick(**{k: step[k] for k in ("rst_n", "ena", "ui_in", "uio_in")})
        check(not (step["host_drives_uio"] and actual["uio_oe"]), "loader contention")
        expected = step["expected"]
        check(all(actual[name] == value for name, value in expected.items()),
              ("public load", index, step["action"], actual, expected))
    return len(plan["steps"])


class Trace:
    """Three stimulus bytes, then eight post-edge observations per clock."""
    def __init__(self, kind):
        self.chip = Device(kind)
        self.records = bytearray()
        self.offsets = {}

    def mark(self, name):
        check(name not in self.offsets, "duplicate trace name")
        self.offsets[name] = len(self.records)//11

    def _tick(self, *, rst_n, ena, ui_in, uio_in):
        out = self.chip.tick(rst_n=rst_n, ena=ena, ui_in=ui_in, uio_in=uio_in)
        # UIO output data during writes is never driven or compared.
        if ui_in >= 0xc0:
            out["uio_out"] = 0
        dev = self.chip
        self.records.extend((rst_n*2+ena, ui_in, uio_in, out["uo_out"], out["uio_out"], out["uio_oe"],
                             dev.pc, len(dev.program)//4, dev.error, dev.rx_result, dev.rx_valid))
        return out

    def edge(self, pins=0, *, ui=0, reset=False, enable=True):
        self._tick(rst_n=int(not reset), ena=int(enable), ui_in=ui, uio_in=pins)
        return Observation._make(self.records[-8:])

    def load(self, name, image, *, compact=True):
        self.mark(name)
        return execute(self._tick, load_plan(image, compact=compact))

    def run(self, inputs):
        rows = [self.edge(pins) for pins in inputs]
        check(all(r.status & 32 and r.status >> 6 != 3 and not r.error for r in rows),
              "unexpected fault or invalid image")
        return rows

    def summary(self):
        check(len(self.records) % 11 == 0, "trace alignment")
        return dict(edges=len(self.records)//11, vectors_sha256=sha256(self.records).hexdigest(),
                    offsets=self.offsets)

    def save(self, path: Path):
        raw = self.records
        path.write_bytes(b"".join(raw[i:i+11].hex().encode("ascii")+b"\n" for i in range(0, len(raw), 11)))
        return self.summary()
