# SPDX-License-Identifier: Apache-2.0
"""Issue every B2 encoding via the real loader, including selector reads on the STAGE edge."""
from __future__ import annotations

from collections import Counter

from experiments.resident_io.traces import check
from experiments.timed_choice.assembler import bind
from experiments.timed_rows import assembler as b1, workloads as base
from . import assembler, model, rtl

image = bind(base.image, rtl=rtl, assembler=assembler)


def all_codes(t):
    # Keep both destinations legal. Patch only the operand and rule bytes.
    program = image("LITERAL value=179", "TAKE rx=0 bit=0 commit=0 yes=2 no=3", "HALT", "HALT")
    check(program["words"][1] == "02031b00", "wrong branch layout")
    t.load("all-codes", program)
    classes, outcomes = Counter(), Counter()
    for low in range(65536):
        stage = low & 0x1f01 == 0x1b01
        valid = assembler.valid(low)
        check(valid == (b1.valid(low) or stage), ("unexpected reserved row", low))
        classes["new" if stage else "prior" if valid else "fault"] += 1
        t.edge(low & 255, ui=0xc4)
        t.edge(low >> 8, ui=0xc5)
        # Observe both outcomes of every newly admitted branch and both sampled levels.
        for raw in ((0, 255) if stage else ((low*71+55) & 255,)):
            t.edge(4, ui=0xe0)
            t.edge(0x96, ui=0xe1)
            t.edge(raw, enable=False)
            t.edge(raw)
            observed = t.edge(raw, ui=0x61)
            after = t.edge(raw, enable=False)
            check(not observed.error and after.count == 4 and (after.status >> 6 != 3) == valid,
                  ("wrong execution", low))
            check(observed.status == (179 if stage else 0x96), ("wrong TX0", low))
            outcomes[("issued", "waiting", "halt", "fault")[after.status >> 6]] += 1
            if low & 0x1f00 == 0x1b00:
                lane, source = low >> 2 & 7, low >> 5 & 7
                expected = (179 & ~(1 << lane)) | (((raw >> source) & 1) << lane)
                check(after.pc == (2 if raw >> (low >> 13) & 1 else 3), "wrong branch")
                check(after.valid == (low >> 1 & 1) and (not after.valid or after.rx == expected),
                      ("simultaneous write", low))
    check(classes == {"new": 1024, "prior": 50632, "fault": 13880}, classes)
    check(sum(outcomes.values()) == 66560, outcomes)
    return dict(encodings=dict(classes), trials=dict(outcomes), words=len(program["words"]))


def pipeline(t):
    program = image("STAGE rx=0 bit=0 commit=1 pin=1 yes=1 no=1",
                    "SEND out=3 bit=0 slot=0 od=0",
                    "STAGE rx=0 bit=0 commit=0",
                    "SEND out=3 bit=0 slot=0 od=0 to=0")
    t.load("pipeline", program)
    count, scratch = 0, 0
    for i in range(256):
        raw = (i*53+1) % 256
        for j in range(2):
            # The input synchronizer keeps advancing with enable low.
            waiting = t.edge(raw, ui=0x61, enable=False)
            pending = t.edge(raw, ui=0x61, enable=False)
            check(waiting == pending and pending.pc == j*2, "incorrect pause")
            stage = t.edge(raw ^ 1, ui=0x61)
            check(stage.status == scratch and stage.pc == j*2+1, "wrong old bit")
            sent = t.edge(raw, ui=0x64)
            check(sent.status == 0x69 and sent.oe == 8 and sent.value == scratch*8, "incorrect next SEND")
            scratch = raw & 1
            check(sent.rx == scratch ^ j and sent.valid, "wrong RX lifetime")
            count += 1
            raw ^= 1
    return dict(stages=count, pauses=count*2, first_slot=0, preserved_slot=1)


def lanes(t):
    # Force the old and new bytes to differ at each sampling coordinate.
    n = 0
    for pin in range(8):
        for lane in range(8):
            for bit in (0, 1):
                other = 1 << lane
                raw = (1 << pin) if bit else 0
                initial = 0xa5 & ~other if bit else 0xa5 | other
                new = initial ^ other
                program = image(f"LITERAL value={initial}", f"STAGE rx={pin} bit={lane} commit=1",
                                f"SEND out=3 bit={lane} slot=0 od=0", "HALT", idle=raw)
                t.load(f"lane-{n}", program)
                t.edge(raw)
                before = t.edge(raw, ui=0x61, enable=False)
                taken = t.edge(raw, ui=0x61)
                sent = t.edge(ui=0x64)
                check(before.status == 0x96 and before.valid == 0 and taken.status == initial and
                      taken.rx == new and taken.valid and sent.status == 0x69 and sent.oe == 8 and
                      sent.value == (1-bit)*8, "old scratch, updated RX or next SEND")
                n += 1
    return n


def precedence(t):
    tally = {}
    for name, ui, raw, enable, reset, expected in (
            ("chip", 0xe1, 42, True, True, (0, 0, 0, 0, 0)),
            ("off", 0x61, 0, False, False, (1, 150, 105, 0, 0)),
            ("override", 0xe1, 42, True, False, (0, 42, 105, 0, 0)),
            ("other", 0xe4, 42, True, False, (0, 150, 42, 0, 0)),
            ("read", 0xa1, 0, True, False, (0, 150, 105, 0, 0)),
            ("disabled-write", 0xe1, 43, False, False, (0, 150, 105, 0, 0)),
            ("run", 0x61, 1, True, False, (2, 84, 105, 85, 1))):
        t.load(name, image("LITERAL value=84", "STAGE rx=0 bit=0 commit=1", "HALT", idle=1))
        t.edge(1)
        r = t.edge(raw, ui=ui, enable=enable, reset=reset)
        states = [t.edge(ui=v, enable=False).status for v in (0x61, 0x64, 0x62, 0x63)]
        check((r.pc, *states) == expected, ("wrong precedence", name, r, states))
        if name == "run":
            # Internal STAGE kept RX valid. A subsequent approved host write invalidates it.
            check(t.edge(0, ui=0xe4).valid == 0, "stale host write")
        tally[name] = list(expected)
    return tally


def vectors(out=None):
    t = model.Trace()
    row = dict(codes=all_codes(t), lanes=lanes(t), pipeline=pipeline(t), precedence=precedence(t))
    row["trace"] = t.save(out / "staged.hex") if out else t.summary()
    return row
