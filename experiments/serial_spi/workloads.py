# SPDX-License-Identifier: Apache-2.0
"""Independent serial source and SPI requester. Score only the external pins."""
from __future__ import annotations

from collections import Counter
from itertools import accumulate

from experiments.resident_io.spi import frame
from experiments.resident_io.traces import Trace, check
from experiments.spi_aperture.workloads import perturb
from .firmware import compile_bridge

IDLE = 132
P = (16,)*16
PRINTABLE = tuple(int(32 <= x < 127) for x in range(256))


def serial(value, bits=9, period=16, stop=1):
    cells = [0, *((value >> i) & 1 for i in range(bits)), stop]
    return [4 + 128*b for b in cells for _ in range(period)]


def offer(t, value, bits=9, period=16, *, extra=6):
    ready = (bits+1)*period + period//2 + 4
    rows = t.run(serial(value, bits, period) + [IDLE]*extra)
    check(len(rows) > ready and all(r.value == r.oe == (16 if i >= ready else 0) and not r.halted
                                    for i, r in enumerate(rows)), ("missing or shifted offer", value))


def expect(rows, reply, widths, *, partial=False, halt=False):
    edges = list(accumulate(widths))[1::2]
    done = edges[-1] + 19
    check(partial or len(rows) == edges[-1]+26, "incomplete requester")
    for i, row in enumerate(rows):
        bit = sum(i >= j+4 for j in edges)
        drive = 4 <= i < edges[-1]+4
        marker = 16 if i < done else 32 if i == done else 0
        value = (reply >> (7-bit) & 1)*8 if drive else 0
        check((row.value, row.oe, row.halted) ==
              (marker | value, marker | (8 if drive else 0), halt and i >= done+3),
              ("wrong bridge response", i, row, reply))


def exchange(t, reply, request, widths=P):
    # Arbitrary data before the proved G16 observation. Check the final
    # value on the runtime data selector without stopping the sequencer.
    signal = [128 | x for x in perturb(request, widths, 17)]
    rows = t.run(signal)
    expect(rows, reply, widths)
    for reg, wanted in ((0x63, 1), (0x62, request)):
        row = t.edge(IDLE, ui=reg)
        check(row.status == wanted and row.oe == 0, "missing SPI data")
    check(all(r.oe == 0 and not r.halted for r in t.run([IDLE]*3)), "did not rearm")


def repeated(t, parity, printable):
    t.load("parity", parity.image)
    check(all(r.oe == 0 and not r.halted for r in t.run([IDLE]*65545)), "idle overflow")
    words, pairs, usage = set(), set(), Counter()
    first = len(t.records)
    # Consecutive services alternate both decisions, even at the 256-byte wrap.
    for i in range(1024):
        x = (i//2) & 255
        slot = i & 1
        data = x | ((slot ^ (x.bit_count() & 1)) << 8)
        byte = ((i//2)*149 + i//512) & 255
        offer(t, data)
        widths = tuple(15+(i >> (j % 10) & 1) for j in range(16))
        exchange(t, (0xa5, 0x3c)[slot], byte, widths)
        words.add(data)
        pairs.add((slot, byte))
        usage[str(slot)] += 1
    count = (len(t.records)-first)//6
    check(len(words) == len(pairs) == 512 and
          all(v == 3 for v in t.records[first::6]) and
          set(t.records[first+1::6]) == {0, 0x62, 0x63}, "host intervention or missing symbol")
    t.load("printable", printable.image)
    for x in range(256):
        offer(t, x, 8)
        exchange(t, 0x96 if 32 <= x <= 126 else 0x69, x, (15, 16)*8)
    return dict(services=1024, distinct_symbols=len(words), slot_request_pairs=len(pairs), slot_use=dict(usage),
                service_edges=count, idle_before=65545, printable_services=256)


def interrupted(t, program):
    t.load("retry", program.image)
    worst, n = 0, 0
    for value, tx in ((1, 0x3c), (3, 0xa5)):
        offer(t, value)
        for cut in range(5, 257):
            wire = [128 | x for x in frame(cut & 255)]
            expect(t.run(wire[:cut]), tx, P, partial=True)
            rows = t.run([wire[cut-1] | 4]*4 + [IDLE]*4)
            off = max([i+2 for i, r in enumerate(rows) if r.oe & 8] or [1])
            check(off <= 6 and all(r.oe == r.value == 16 and not r.halted for r in rows[off-1:]),
                  ("lost decision", cut, off))
            worst = max(worst, off)
            n += 1
        exchange(t, tx, 0x69)
    check(n == 504 and worst == 6, "missing abort positions")
    return dict(cuts=n, fresh=2, worst_release=worst)


def failures(t, examples):
    t.load("stalls", examples["parity"].image)
    halts = []
    for half in range(16):
        offer(t, half)
        wire = [128 | x for x in frame(0x69)]
        pos = 16*half
        t.run(wire[:pos])
        rows = t.run([wire[pos]]*105)
        error = next(i for i, r in enumerate(rows) if r.value == 64)
        check(error < 99 and all(r.value == r.oe == 64 and not r.halted for r in rows[error:]),
              ("bad stall", half))
        halts.append(error+1)
        t.run([IDLE]*10)
    # The prior result can remain readable after a later invalid command.
    offer(t, 3)
    exchange(t, 0xa5, 0x69)
    rows = t.run(serial(2, stop=0)+[IDLE]*12)
    check(all(r.oe == r.value == (64 if i == 171 else 0) and not r.halted
              for i, r in enumerate(rows)), "bad stop policy")
    stale = [t.edge(IDLE, ui=sel).status for sel in (0x63, 0x62)]
    check(stale == [1, 0x69], "unexpected stale result rule")
    missing = t.run(serial(2)+[IDLE]*100)
    check([i for i, r in enumerate(missing) if r.value == 64] == [254, 255], "missing request")
    starts = {}
    for at in (169, 170, 171, 173, 251, 252):
        t.load(f"start-{at}", examples["parity"].image)
        t.run((serial(0)+[IDLE]*100)[:at])
        rows = t.run([128 | x for x in frame(0x69)])
        offset = next((i for i, r in enumerate(rows) if r.oe & 8), None)
        if at in (169, 252):
            check(offset is None and any(r.value == 64 for r in rows), "failed preselect/timeout")
        elif at in (170, 171):
            check(offset == (5 if at == 170 else 4) and not rows[0].oe, "expected pre-READY selection")
        else:
            expect(rows, 0xa5, P)
        starts[str(at)] = offset
    for pos in (18, 19, 20):
        t.load(f"early-{pos}", examples["parity"].image)
        offer(t, 1)
        wire = [128 | x for x in frame(0x69)]
        wire[256+pos] &= 127
        expect(t.run(wire), 0x3c, P, halt=pos == 19)
    for name in ("slow", "expired"):
        t.load(name, examples[name].image)
        if name == "slow":
            offer(t, 0, period=434)
            exchange(t, 0xa5, 0x9a)
        else:
            rows = t.run(serial(0, period=434))
            check(any(r.oe == 64 for r in rows) and not rows[-1].oe, "old timeout was sufficient")
    t.load("swapped", examples["swapped"].image)
    offer(t, 0)
    rows = t.run([128 | x for x in frame(0x69)])
    expect(rows, 0x3c, P)
    try:
        expect(rows, 0xa5, P)
    except ValueError:
        pass
    else:
        raise ValueError("swapped TX0 escaped")
    return dict(stalls=len(halts), worst_to_error=max(halts), stale_after_bad_stop=stale,
                missing_error=[254, 255], select_to_drive=starts, early_halt_after_done=3,
                period434_expired_before_stop_end=True, swapped_detected=True)


def programs():
    return dict(parity=compile_bridge(), printable=compile_bridge(PRINTABLE, yes=0x96, no=0x69),
                slow=compile_bridge(period=434), expired=compile_bridge(period=434, original=True),
                swapped=compile_bridge(yes=0x3c, no=0xa5))


def model(out, images):
    cases = {"continuous": lambda t: repeated(t, images["parity"], images["printable"]),
             "retry": lambda t: interrupted(t, images["parity"]),
             "negative": lambda t: failures(t, images)}
    traces, results = {}, {}
    for name, execute in cases.items():
        t = Trace()
        results[name] = execute(t)
        t.write(out / (name+".hex"))
        traces[name] = t.summary()
        print(name, results[name], traces[name], flush=True)
    return dict(tests=results, traces=traces)
