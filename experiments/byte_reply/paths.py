# SPDX-License-Identifier: Apache-2.0
"""Read actual instruction fields without consulting labels, operands or compiler state."""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from hashlib import sha256

from experiments.resident_io.traces import check
from experiments.serial_spi.firmware import compile_bridge
from tools.assembler import json_bytes


def words(program):
    return tuple(int(w, 16) for w in program.image["words"])


def target(w):
    check(w >> 30 == 3 and (w >> 24) & 3 == 1, "expected a jumping pin test")
    return w >> 16 & 255


@lru_cache(maxsize=32)
def reference(period):
    # Both 40-word service routines were already in the G32 parity program.
    p = compile_bridge(period=period)
    check(p.params["slots"] == [1, 0] and len(p.image["words"]) == 126, "changed G32 service")
    return words(p)


def handlers(rom, period):
    """The only legal change inside each service is relocation of its own jump destinations."""
    old = reference(period)
    seen = [pc for pc, w in enumerate(rom) if w == 0x00781010]
    check(len(seen) == 2, "missing READY paths")
    records = []
    for base, replacement in zip((24, 82), seen, strict=True):
        before = old[base-1:base+39]
        after = rom[replacement-1:replacement+39]
        for w, actual in zip(before, after, strict=True):
            if w >> 30 == 3:
                dest = target(w)
                if dest:
                    check(base <= dest < base+39, "service jumps outside own arm")
                    w = (w & 0xff00ffff) | (dest-base+replacement) << 16
            check(w == actual, ("changed service word", replacement, hex(w), hex(actual)))
        records.append(sha256(b"".join(v.to_bytes(4, "little") for v in after)).hexdigest())
    bad = seen[1]+39
    check(tuple(rom[bad:bad+5]) == (0x00704040, 0x00700000, 0xfd00ffff | ((bad+2) << 16),
                                    0xf9000000, 0x80000000), "bad stop path changed")
    check(all(rom[q-2] == 0xfd000000 | bad << 16 for q in seen), "missing stop checks")
    return dict(ready=seen, service_sha256=records, bad=bad)


def walk(rom, value, period, ready, decision, *, stop=True, flip=None):
    """Exact dispatch intervals from synchronized start through the stop decision.

    Split only where the pin level actually changes. A miss consumes
    timeout+1 steps. A match completes on its own sample including the
    last possible sample. The chip-select input is held high.
    """
    check(0 <= value < 256, "non-byte")
    p = period
    expect = 9*p+p//2
    cells = [0]+[value >> i & 1 for i in range(8)]+[int(stop)]
    changes = {j*p for j in range(1, 10) if cells[j-1] != cells[j]}
    if flip is not None:
        check(p <= flip < 9*p, "bad perturbation")
        changes.update((flip, flip+1))

    def high(tick):
        return cells[min(tick//p, 9)] ^ int(flip == tick)

    now, pc, visits = 0, 0, []
    while len(visits) <= len(rom):
        check(0 <= pc < len(rom), "path escaped program")
        w = rom[pc]
        start = now
        nxt = pc+1
        if w >> 16 == 0x4000:
            now += (w & 65535)+1
        elif w >> 30 == 3:
            pin = (w >> 27) & 7
            check(pin in (2, 7), "unexpected classifier pin")
            wanted, last, fail = (w >> 26) & 1, now+(w & 65535), target(w)
            if pin == 2:
                match = now if wanted else None
            elif high(now) == wanted:
                match = now
            else:
                match = min((j for j in changes if now < j <= last and high(j) == wanted), default=None)
            if match is None:
                nxt, now = fail, last+1
            else:
                now = match+1
        else:
            check(w in (0x00781010, 0x00704040), "unexpected early output")
            break
        visits.append((pc, start, now))
        pc = nxt
    check(len(visits) <= len(rom), "nonterminating decision")
    if flip is None:
        arm = ready[decision]
        check((arm-2, expect, expect+1) in visits, ("wrong stop center", value, decision))
        check((pc, now) == ((arm, expect+2) if stop else (ready[1]+39, expect+1)),
              ("wrong offer or rejection", value, pc, now))
    return (pc, now), visits


def evaluate(program):
    """Check both stop levels at every input and reconstruct the evidence PC sets."""
    rom, period = words(program), program.period
    info = handlers(rom, period)
    check(rom[:4] == (0xf900ffff, 0x40000000 | (period//2-2), 0xf9000000, 0x40000000 | (period//2-2)),
          "changed listen or false-start timing")
    rows = []
    for v, decision in enumerate(program.table):
        _, visited = walk(rom, v, period, info["ready"], decision)
        _, rejected = walk(rom, v, period, info["ready"], decision, stop=False)
        check(rejected == visited[:-1], "stop changed decision prefix")
        rows.append(visited)
    addresses = {pc for visits in rows for pc, _, _ in visits}
    return dict(**info, words=len(rom), valid=len(rows), rejected=len(rows), period=period,
                halves=list(Counter(program.table)[v] for v in range(2)),
                rom_sha256=sha256(b"".join(w.to_bytes(4, "little") for w in rom)).hexdigest(),
                max_pc_before_ready=max(addresses), paths_sha256=sha256(json_bytes(rows)).hexdigest(),
                stop_center=9*period+period//2, ready_step=9*period+period//2+2)
