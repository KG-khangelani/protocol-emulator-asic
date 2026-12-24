# SPDX-License-Identifier: Apache-2.0
"""Directed G58 peers: interrupted and repeated requests, malformed traffic and broken programs."""
from __future__ import annotations

from random import Random

from experiments.resident_io.traces import check
from experiments.staged_rows import assembler, model
from . import firmware, peer

READY, ERROR, QUIET = (80, 112), (112, 112), (64, 112)
IDLE = peer.IDLE


def service(t, a, b, period, *, offset=None, widths=peer.FIXED, dirty=True):
    peer.offer(t, a, period, offset, dirty=dirty)
    peer.attempt(t, a, b, period, accept=True, widths=widths, dirty=dirty)


def fresh(t, name, period, program=None):
    t.load(name, (program or firmware.assemble(period)).image)
    peer.idle(t)


def windows(t, period):
    """Both ends of the selection and retry windows, then independent legal half widths."""
    fresh(t, f"windows-{period}", period)
    _, lo, hi, w = peer.limits(period)
    rng = Random(period)
    for offset in (lo, lo+1, hi-1, hi):
        service(t, rng.randrange(256), rng.randrange(256), period, offset=offset)
    a = rng.randrange(256)
    peer.offer(t, a, period)
    gaps = (8, 9, w-1, w)
    for gap in gaps:
        peer.attempt(t, a, rng.randrange(256), period, accept=False, retry=gap)
    peer.attempt(t, a, rng.randrange(256), period, accept=True)
    seen = [set() for _ in range(18)]
    for i in range(80):
        widths = tuple(7+(i*(1, 3, 7, 9)[j % 4]+j*j) % 10 for j in range(18))
        for s, n in zip(seen, widths):
            s.add(n)
        service(t, rng.randrange(256), rng.randrange(256), period, widths=widths)
    check(all(s == set(range(7, 17)) for s in seen), "half width coverage")
    return dict(selection=[lo, hi], retry=list(gaps), widths=[7, 16], services=85)


def cuts(t, period):
    """Cut one offered byte at every permitted tick. The same A must survive all of them."""
    fresh(t, f"cuts-{period}", period)
    count, latest = 0, 0
    w = peer.limits(period)[3]
    for a, widths in ((0x96, peer.FIXED), (0x69, peer.SHORT)):
        peer.offer(t, a, period)
        for tick in range(5, sum(widths[:16])+1):
            latest = max(latest, peer.cut(t, a, tick*73 & 255, tick, widths, 8 if tick % 2 else w))
            count += 1
        peer.attempt(t, a, a ^ 0x5a, period, accept=True, widths=widths)
    check(count == 252+108, "missing cut")
    return dict(cuts=count, latest_release=latest)


def retries(t, period, n=64):
    """Reject n different bytes and return only the last one."""
    fresh(t, f"retries-{period}", period)
    rng = Random(0x58)
    peer.offer(t, 0xa7, period)
    for i in range(n):
        peer.attempt(t, 0xa7, i*37+11 & 255, period, accept=False, retry=8+rng.randrange(8))
    peer.attempt(t, 0xa7, 0x3e, period, accept=True)
    service(t, 0x18, 0xc1, period)
    return dict(rejected=n)


def first(rows, wanted, limit, label):
    at = next((i for i, r in enumerate(rows) if (r.value, r.oe) == wanted), None)
    check(at is not None and at <= limit, (label, at, limit))
    return at


def recover(t, period, seed):
    """An idle requester restores service without a reload."""
    rows = t.run([IDLE]*8)
    check((rows[-1].value, rows[-1].oe) == QUIET, "idle not restored")
    peer.idle(t, 8)
    service(t, seed & 255, seed*91+7 & 255, period)


def faults(t, period):
    fresh(t, f"faults-{period}", period)
    center, lo, _, w = peer.limits(period)
    result = {}
    for n in (1, 2, period//2-1, period//2):
        peer.wave(t, [4]*n+[IDLE]*(2*period), [QUIET]*(n+2*period), ("short start", n))
        service(t, n*29 & 255, n*53 & 255, period)
    result["short_starts"] = 4

    line = 5*period+center
    rows = t.run([4]*line)
    bad = [i for i, r in enumerate(rows) if (r.value, r.oe) == ERROR]
    check(len(bad) == 1 and center < bad[0] <= center+4 and
          all((r.value, r.oe) == QUIET for i, r in enumerate(rows) if i != bad[0]), ("stop", bad[:3]))
    recover(t, period, 0x21)
    result["bad_stop"] = bad[0]-center

    pins = peer.serial(0x55, period)+[IDLE]*20
    pins[center+1] &= ~4
    rows = t.run(pins)
    result["early_select"] = first(rows, ERROR, center+8, "select at C+1")-(center+1)
    check(all(not r.oe & 8 for r in rows), "drove on an early select")
    recover(t, period, 0x22)

    pins = peer.serial(0xaa, period)
    rows = t.run(pins+[IDLE]*(center+2+w+8-len(pins)))
    result["no_request"] = first(rows, ERROR, center+2+w+4, "no request")-center
    recover(t, period, 0x23)

    late = []
    for kind in ("cut", "retry"):
        peer.offer(t, 0xc5, period)
        if kind == "cut":
            wire, want = peer.spi(0xc5, 0x3a, False)
            peer.wave(t, wire[:100], want[:100], "before a final cut")
            rows = t.run([wire[99] | 4]*4+[IDLE]*(w+8))
        else:
            wire, want = peer.spi(0xc5, 0x3a, False)
            peer.wave(t, wire, want, "before a final retry")
            peer.wave(t, [128]*16, [READY]*16, "trailer")
            rows = t.run([IDLE]*(w+12))
        late.append(first(rows, ERROR, w+8, kind))
        recover(t, period, 0x24)
    result["no_reselection"] = late

    ages = []
    for half in range(18):
        wire, want = peer.spi(0x5c, 0xb3, True)
        begin = 16*half
        level = wire[begin]
        peer.offer(t, 0x5c, period)
        peer.wave(t, wire[:begin+1], want[:begin+1], ("stuck prefix", half))
        rows = t.run([level]*40)
        age = 1+first(rows, ERROR, 19, ("stuck half", half))
        check(all(r.oe == 112 for r in rows[age-1:]), "MISO still driven")
        ages.append(age)
        recover(t, period, half+40)
    result["stuck_halves"] = [min(ages), max(ages)]

    held = []
    for accept in (True, False):
        wire, want = peer.spi(0x3d, 0x81, accept)
        peer.offer(t, 0x3d, period)
        peer.wave(t, wire, want, "held trailer")
        rows = t.run([128]*40)
        held.append(first(rows, ERROR, 20, "held trailer"))
        check(all((r.value, r.oe) != (96, 112) and r.oe == 112 for r in rows), "completed a held trailer")
        recover(t, period, 60+accept)
    result["held_trailer"] = held
    return result


def edit(period, *changes):
    text = firmware.assemble(period).text
    for before, after in changes:
        check(text.count(before) == 1, ("ambiguous control", before))
        text = text.replace(before, after)
    return firmware.Program(text, assembler.assemble(text), period)


def observe(t, a, b, period, reject):
    """Return bytes seen on MISO, twice after a retry, and on UART. No expectation is applied."""
    replies = []
    t.run(peer.serial(a, period)+[IDLE]*(peer.limits(period)[1]-10*period))
    for accept in ((False, True) if reject else (True,)):
        rows = t.run(peer.spi(a, b, accept)[0])
        replies.append(sum(bool(rows[32*j+20].value & 8) << (7-j) for j in range(8)))
        if not accept:
            t.run([128]*16+[IDLE]*8)
    t.run([128]*16+[IDLE]*(5+period))
    rows = t.run([IDLE]*(10*period))
    returned = sum(bool(rows[(j+1)*period+period//2].value & 64) << j for j in range(8))
    t.run([IDLE]*8)
    return replies, returned


def controls(t, period=16):
    """Remove or move one STAGE. Each broken program must return a specific wrong byte."""
    a, b = 0x96, 0xa5
    late = ("store_a: STAGE rx=0 bit=0 commit=0 pin=2", "store_a: TAKE rx=0 bit=0 commit=0 pin=2")
    lost = ("store_b: STAGE rx=0", "store_b: TAKE rx=0")
    # Copy the received byte on the first tick after the last data bit. The retry then sends B,
    # and the final copy sees lane zero already overwritten by the low CS level.
    eager = ("turn: AT pin=2 clocks=1 yes=ready", "turn: STAGE rx=0 bit=0 commit=0 pin=2 yes=ready")
    cases = dict(right=((), ([a, a], b)), template=((late,), ([0x37, 0x37], b)),
                 echo=((lost,), ([a, a], a)), eager=((eager,), ([a, b], b & 0xfe)))
    results = {}
    for name, (changes, (replies, returned)) in cases.items():
        fresh(t, "control-"+name, period, edit(period, *changes))
        seen = observe(t, a, b, period, True)
        check(seen[0] == replies and (seen[1] == returned), (name, seen))
        results[name] = dict(replies=seen[0], returned=seen[1])
    return results


def vectors(out=None):
    t = model.Trace()
    record = {}
    for period in (16, 434):
        record[f"p{period}"] = dict(windows=windows(t, period), cuts=cuts(t, period),
                                    retries=retries(t, period), faults=faults(t, period))
    record["controls"] = controls(t)
    record["trace"] = t.save(out / "exchange.hex") if out else t.summary()
    return record
