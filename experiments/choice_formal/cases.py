# SPDX-License-Identifier: Apache-2.0
"""Fixed drives and independent pre-edge expectations for the A3 witnesses."""
from __future__ import annotations

from dataclasses import dataclass, field

from experiments.protocol_pack.run import require

SET = 0x00303010
DRIVE, SAMPLE = 0xb6480000, 0xb6500000  # MSB, TX0 on 3, RX on 1
LONG = 0xff1516ff   # pin 7 high, different -> 21, equal -> 22, C=512
SHORT = 0xf3ff1500  # pin 6 low, different -> 255, equal -> 21, C=2
EQUAL = 0xc7010100  # both targets 1, C=2
HALT = 0x80000000
PROGRAM = [SET, 0x62000008, DRIVE, SAMPLE, 0x70000002,
           *([DRIVE, SAMPLE]*7), DRIVE, LONG, HALT, SHORT]

CORE = dict(pc=8, state=2, wait_left=16, prefetch_pc=8, gpio_value=8, gpio_oe=8,
            instruction_valid=1, shift_result_write=1)
ENGINE = dict(CORE, wait_failure_pc=8, loop_start=8, phase_prepared=1, phase_active=1)
PUBLIC = dict(CORE, instruction=32, sampled_inputs=8, program_ready=1, initialized_count=8,
              program_length=8, load_error=1, engine_rst_n=1, uio_out=8, uio_oe=8, uo_out=8,
              tx_payload=8, tx_payload_alt=8, rx_result=8, rx_valid=1,
              loop_active_status=1, loop_start_status=8, loop_remaining_status=8, loop_end_status=8,
              shift_active_status=1, shift_bits_done_status=3, f_phase=2)


@dataclass
class Trial:
    public: bool
    drives: list[int] = field(default_factory=list)
    checks: dict[int, dict] = field(default_factory=dict)
    labels: dict[str, int] = field(default_factory=dict)

    @property
    def widths(self):
        return PUBLIC if self.public else ENGINE

    def edge(self, *, ui=0, pins=0, ena=1, rst=1, word=0, valid=1, label="", **values):
        n = len(self.drives)
        packed = ((rst << 1) | ena)
        if self.public:
            packed = (packed << 16) | (ui << 8) | pins
        else:
            packed = (packed << 41) | (valid << 40) | (word << 8) | pins
        self.drives.append(packed)
        if values:
            self.checks[n] = values
        if label:
            require(label not in self.labels and values, "unobserved or repeated checkpoint")
            self.labels[label] = n

    def upload(self, program):
        self.edge(rst=0, ena=0)
        self.edge(ui=0xa7, uio_out=0xa3, uio_oe=255, initialized_count=0, program_ready=0)
        for q, word in enumerate(program):
            if q and q % 8 == 0:
                self.edge(ui=0xe5, pins=q//8)
            for j, byte in enumerate(word.to_bytes(4, "little")):
                self.edge(ui=0xc0 + 4*(q % 8) + j, pins=byte)
        self.edge(ui=0xe0, pins=len(program))
        self.edge(ui=0xe1, pins=0xa5)
        self.edge(ui=0xe4, pins=0x3c)
        for _ in range(2):
            self.edge(ui=0x67, pins=2, ena=0, uo_out=0xa3, program_ready=1,
                      initialized_count=len(program), program_length=len(program), load_error=0)


def independent():
    """Input validity and opcode need not be stable during the wait."""
    t = Trial(False)
    t.edge(rst=0, valid=0)
    t.edge(word=SET, label="ordinary", pc=0, state=0, prefetch_pc=1)
    t.edge(word=0xc702ff00, pins=0, label="issue", pc=1, state=0, prefetch_pc=1,
           shift_result_write=0)
    t.edge(word=0, valid=0, pins=0, ena=0, label="pause", pc=1, state=1,
           wait_left=1, prefetch_pc=1, loop_start=255, wait_failure_pc=2)
    t.edge(word=0x12340000, valid=0, pins=1, label="replaced", pc=1, state=1,
           wait_left=1, prefetch_pc=255, gpio_value=0x10, gpio_oe=0x30,
           loop_start=255, wait_failure_pc=2, shift_result_write=0)
    t.edge(valid=0, label="jump", pc=255, state=0, prefetch_pc=255,
           wait_left=0, loop_start=0, wait_failure_pc=0)
    t.edge(valid=0, label="invalid", pc=255, state=3, shift_result_write=0)
    return t


def public():
    """First commit a nonzero RX, then abandon a prepared eighth bit inside a loop."""
    t = Trial(True)
    t.upload(PROGRAM)
    t.edge(pins=2, pc=0, state=0)
    t.edge(pins=2, pc=1)
    for n in range(8):
        t.edge(pins=2, pc=2, state=0)
        t.edge(pins=2, pc=3, shift_result_write=int(n == 7))
    t.edge(pc=4, label="received", rx_valid=1, rx_result=255)
    for pc in range(5, 20):
        t.edge(pc=pc, state=0, shift_result_write=0)

    held = dict(gpio_value=0x18, gpio_oe=0x38, tx_payload=0xa5, tx_payload_alt=0x3c,
                rx_result=255, rx_valid=1, shift_result_write=0)
    cleared = dict(loop_active_status=0, loop_remaining_status=0, loop_end_status=0,
                   shift_active_status=0, shift_bits_done_status=0, f_phase=0)
    t.edge(pc=20, state=0, label="live", instruction=LONG, instruction_valid=1, prefetch_pc=20,
           loop_active_status=1, loop_remaining_status=2, loop_start_status=5, loop_end_status=21,
           shift_active_status=1, shift_bits_done_status=7, f_phase=3, sampled_inputs=0, **held)
    # Issue is offset 0. A transient arrives at 8. Offsets 511 and 512 are
    # paused. The raw input at 511 reaches the engine at the resumed edge.
    labels = {1: "clean", 8: "transient", 510: "penultimate", 511: "paused",
              512: "paused-again", 513: "expiry"}
    for offset in range(1, 514):
        pins = 128 if offset in (6, 511) else 64 if offset == 513 else 0
        t.edge(pins=pins, ena=int(offset not in (511, 512)), label=labels.get(offset, ""),
               pc=20, state=1, prefetch_pc=22 if offset == 513 else 20,
               wait_left=max(1, 512-offset), loop_start_status=22,
               sampled_inputs=128 if offset in (8, 513) else 0, **held, **cleared)
    t.edge(pc=22, state=0, label="short", prefetch_pc=22, instruction=SHORT, sampled_inputs=0,
           loop_start_status=0, **held, **cleared)
    t.edge(pc=22, state=1, label="different", prefetch_pc=255, sampled_inputs=64,
           wait_left=1, loop_start_status=21, **held, **cleared)
    t.edge(ui=0x66, pc=255, state=0, label="guard", prefetch_pc=255, instruction_valid=0,
           loop_start_status=0, uo_out=255, **held, **cleared)
    t.edge(ui=0x63, pc=255, state=3, label="fault", uo_out=1, **held)
    t.edge(ui=0x62, pc=255, state=3, label="read-rx", uo_out=255, **held)

    t.upload([EQUAL, HALT])
    t.edge(pc=0, state=0, instruction=EQUAL)
    t.edge(ui=0xa7, ena=0, label="loader", pc=0, state=1, wait_left=1,
           uio_out=0xa3, engine_rst_n=0, prefetch_pc=0)
    t.edge(pc=0, state=0, label="restart", instruction=EQUAL, program_ready=1)
    t.edge(pc=0, state=1, label="same-target", prefetch_pc=1, wait_left=1)
    t.edge(pc=1, state=0, instruction=HALT)
    t.edge(ui=0xa7, pc=1, label="halt", state=2, prefetch_pc=0)
    t.edge(pc=0, state=0, instruction=EQUAL)
    t.edge(rst=0, ena=0, pc=0, state=1, label="reset", wait_left=1, prefetch_pc=0)
    t.edge(pc=0, state=0, label="reset-cleared", wait_left=0, program_ready=0,
           tx_payload=0, tx_payload_alt=0, rx_valid=0, initialized_count=0)
    return t
