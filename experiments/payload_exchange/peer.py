# SPDX-License-Identifier: Apache-2.0
"""Raw digital peer. Absolute pin deadlines depend on the stimulus alone."""
from __future__ import annotations

from itertools import accumulate

from experiments.resident_io.traces import check

IDLE = 0x84
FIXED = (16,)*18
SHORT = (7,)*18


def limits(period):
    center = 9*period+period//2
    w = 1+max(80, period//2+16)
    return center, max(10*period, center+12), center+2+w, w


def cells(data):
    return [0, *((data >> j) & 1 for j in range(8)), 1]


def serial(data, period, *, dirty=False):
    levels = cells(data)
    return [4+128*(v ^ int(dirty and i*period+j != 0 and j != period//2))
            for i, v in enumerate(levels) for j in range(period)]


def wave(t, pins, expected, name):
    check(len(pins) == len(expected), "bad peer size")
    obs = t.run(pins)
    for j, (seen, wanted) in enumerate(zip(obs, expected)):
        check((seen.value, seen.oe) == wanted and not (seen.status & 128),
              (name, j, seen, wanted))
    return obs


def idle(t, n=16):
    wave(t, [IDLE]*n, [(64, 112)]*n, "idle")


def offer(t, a, period, offset=None, *, dirty=True):
    center, lo, hi, _ = limits(period)
    offset = lo if offset is None else offset
    check(lo <= offset <= hi, "selection outside interval")
    pins = serial(a, period, dirty=dirty)
    want = [(64 if j < center+4 else 80, 112) for j in range(offset)]
    wave(t, pins+[IDLE]*(offset-len(pins)), want, ("UART", a, period, offset))


def spi(a, b, accept, widths=FIXED, *, dirty=True):
    check(len(widths) == 18 and all(7 <= n <= 16 for n in widths), "SPI half widths")
    # Compute launches from absolute L, all subsequent rises and falls.
    time = [0, *accumulate(widths)]
    release = time[16]+4
    pins, want = [], []
    for j in range(9):
        start, rise, end = time[2*j:2*j+3]
        raw = (b >> (7-j)) & 1 if j < 8 else int(accept)
        for now in range(start, end):
            bit = raw if now == rise+2 else 1-raw if dirty else 0
            pins.append(128 | bit << 1 | int(now >= rise))
            if now < 4 or now >= release:
                want.append((80, 112))
            else:
                pos = j if now >= start+4 else j-1
                want.append((80+8*(a >> (7-pos) & 1), 120))
    return pins, want


def attempt(t, a, b, period, *, accept, widths=FIXED, retry=8, dirty=True):
    pins, want = spi(a, b, accept, widths, dirty=dirty)
    wave(t, pins, want, ("SPI", a, b, accept, widths))
    if not accept:
        check(8 <= retry <= limits(period)[3], "retry gap")
        wave(t, [128]*16+[IDLE]*retry, [(80, 112)]*(16+retry), "NACK")
        return
    expected = [(80, 112)]*20+[(96, 112)]+[(64, 112)]*period
    obs = wave(t, [128]*16+[IDLE]*(5+period), expected, "turnaround")
    check((obs[20].rx, obs[20].valid) == (b, 1), ("new byte at DONE", a, b, obs[20]))
    uart = [(64*level, 112) for level in cells(b) for _ in range(period)]
    wave(t, [IDLE]*len(uart), uart, ("return", a, b))
    idle(t, 8)


def cut(t, a, b, tick, widths=FIXED, gap=8):
    pins, want = spi(a, b, False, widths)
    check(5 <= tick <= sum(widths[:16]) and gap >= 8, "bad cut")
    wave(t, pins[:tick], want[:tick], ("cut", tick))
    obs = t.run([pins[tick-1] | 4]*4+[IDLE]*(gap-4))
    off = max([i+2 for i, r in enumerate(obs) if r.oe & 8] or [1])
    check(off <= 6 and all((r.value & 0xf7, r.oe & 0xf7) == (80, 112) and not (r.status & 128) for r in obs),
          ("misplaced release", tick, off))
    return off
