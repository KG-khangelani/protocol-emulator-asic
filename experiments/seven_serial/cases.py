# SPDX-License-Identifier: Apache-2.0
"""Independent public inputs. One 5 ns quarter per pin field, 20 ns per record."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from itertools import chain

from experiments.protocol_pack.run import require
from experiments.spi_phase.timed_gpio_programs import MIXED, public_cases
from tools.assembler import load_plan
from tools.spi_four_mode_oracle import raw_at, timing
from tools.uart_rx_oracle import Frame, expected_schedule, line_level
from .firmware import catalog


@dataclass(frozen=True)
class Trial:
    name: str
    role: str
    image: str
    payloads: tuple[int, int]
    wave: bytes
    params: dict

    def load(self):
        data = dict(zip(("TX0", "TX1"), self.payloads))
        return load_plan(catalog()[self.image], payloads=data)["steps"]


def constant(pins, count=1, *, ui=0, rst=1, ena=1):
    return bytes((4 + 2*rst + ena, ui, pins, pins, pins, pins)) * count


def loading(steps):
    return b"".join(bytes((s["rst_n"]*2+s["ena"], s["ui_in"])) + bytes([s["uio_in"]])*4
                    for s in steps)


def spi_cases():
    def held():
        for mode in (0, 2):
            for order in (0, 1):
                for label, tx, rx, delays in (("early", 0x96, 0x69, [1]*8),
                                              ("late", 0, 255, [96]*8),
                                              ("mixed", 255, 0, MIXED)):
                    yield f"held-m{mode}-o{order}-{label}", mode, order, tx, rx, delays

    def edges(modes):
        for mode in modes:
            for order in (0, 1):
                yield f"m{mode}-o{order}-edge-only", mode, order, 0x96, 0x69, MIXED

    original = chain(public_cases(), edges((1, 3)), held())
    extra = chain(edges((0, 2)), ((n, 0, 1, 0x96, 0x69, [96]*8) for n in ("early", "late")))
    for role, cases in (("spi", original), ("stress", extra)):
        for name, mode, order, tx, rx, delays in cases:
            profile = "edge_only" if name.endswith("edge-only") else "held"
            image = f"spi_mode{mode}_" + ("msb" if order else "lsb")
            if name in ("early", "late"):
                image = name
            plan = timing(mode, 2 if mode & 1 else 3)
            wave = bytearray()
            # Insert each response on its quarter, including the 5 ns case.
            # The original public test observes these levels at integer edges.
            next_bit = 0
            level = 1
            for n in range(1, plan["halt"]+1):
                wave.extend((7, 0))
                for q in range(4*n-3, 4*n+1):
                    if profile == "edge_only":
                        level = raw_at(n, plan, rx, order, profile, delays)
                    elif next_bit < 8 and q == 4*plan["launch"][next_bit]+delays[next_bit]:
                        level = (rx >> (7-next_bit if order else next_bit)) & 1
                        next_bit += 1
                    wave.append(2*level)
                require(level == raw_at(n, plan, rx, order, profile, delays), "SPI response transport")
            yield Trial(name, role, image, (tx, 0), bytes(wave),
                        dict(mode=mode, order=order, tx=tx, rx=rx, profile=profile))


def tx_cases():
    for n in range(256):
        yield Trial(f"tx-{n:02x}", "tx", "tx2", (n, 255-n), constant(0, 43), dict(period=2))
    for first, second in ((0, 255), (85, 170), (170, 85), (255, 0), (0xa5, 0x3c), (0x7f, 0x80)):
        yield Trial(f"tx-434-{first:02x}", "tx", "tx434", (first, second), constant(0, 8683),
                    dict(period=434))
    yield Trial("old-16", "tx", "legacy", (0xa5, 0x3c), constant(0, 8684), dict(period=434))
    # Distinguish the two writes despite sticky valid. Dummy input rises only
    # during frame two, and the eighth bit of each byte forces a TX change.
    yield Trial("tx-rx-overwrite", "tx", "tx434", (0x80, 0x7f),
                constant(0, 4342)+constant(2, 4341), dict(period=434, sentinel=True))


def receive(name, period, pair, *, phase=17, kind="pin", event="good", pulse=None, fast=False):
    s = expected_schedule(start_quarter=phase, period=period)
    gap, latency = (1, 1) if fast or event != "good" else (period*10-2, 2)
    stop = s["halt"] + gap + latency - 1
    frames = [Frame(data, int(event != f"stop{i}")) for i, data in enumerate(pair)]
    if event == "missing0":
        frames = []
        stop = 2+period*2
    elif event == "missing1":
        frames.pop()
        stop = s["checked_stop"][0]+1+period*2
    elif event == "false":
        stop = s["checked_start"][0]
    elif event.startswith("stop"):
        stop = s["checked_stop"][int(event[-1])]
    elif event == "disable":
        stop = s["first_data"][1] + period * 2
    elif event == "stress":
        stop = s["halt"]
    wave = bytearray()
    change = None
    if pulse:
        bit, offset = pulse
        change = s["first_data"][bit//8] + (bit % 8)*period + offset - 2
    for n in range(1, stop+1):
        wave.extend((7, 0x64))  # Hold the TX1 selector across every receive edge.
        for q in range(4*n-3, 4*n+1):
            if event == "false":
                level = int(not (phase <= q < phase+period))
            else:
                level = line_level(q, frames, start_quarter=phase, period=period)
            wave.append((level ^ int(n == change)) << 1)
    if event == "disable":
        wave += constant(0, ui=0x64, ena=0) + constant(2, ui=0x64, ena=0)
        wave += constant(0, ui=0x64, ena=0) + constant(2, ui=0x64, ena=0, rst=0)
    return Trial(name, "rx", kind+str(period), (255, 255), bytes(wave),
                 dict(event=event, period=period, phase=phase, pair=pair,
                      pulse=pulse, gap=gap, latency=latency))


def rx_cases():
    for i in range(256):
        yield receive(f"rx-{i:02x}", 4, (i, 255-i))
    for kind in ("pin", "center"):
        for period in (4, 434):
            for q, pair in enumerate(((0, 255), (255, 0), (85, 170), (170, 85))):
                yield receive(f"{kind}-{period}-{q}", period, pair, phase=16+q, kind=kind)
        # One flipped raw sample around each ideal center. Stress cases
        # intentionally break the framing source's within-cell stability.
        for bit in range(16):
            for offset in (-1, 0, 1):
                yield receive(f"{kind}-probe-{bit}-{offset}", 4, (0x96, 0xa5),
                              kind=kind, event="stress", pulse=(bit, offset))
        for offset in (-1, 0, 1):
            yield receive(f"{kind}-long-probe-{offset}", 434, (0x96, 0xa5),
                          kind=kind, event="stress", pulse=(0, offset))
    for q, pair in enumerate(((0x5a, 0xa5), (0x96, 0x69), (0, 255), (0x55, 0xaa))):
        yield receive(f"host-434-{q}", 434, pair, phase=16+q)
    for p in (4, 434):
        for event in ("missing0", "missing1", "false", "stop0", "stop1"):
            yield receive(f"{event}-{p}", p, (0x5a, 0xa5), event=event)
    for n in (0x5a, 0x96):
        yield receive(f"late-copy-{n:02x}", 4, (n, 0xa5), fast=True)
    yield receive("interrupted", 434, (0x5a, 0xa5), event="disable")
    yield receive("fresh", 4, (0x96, 0x69), fast=True)


@cache
def trials():
    tests = [*spi_cases(), *tx_cases(), *rx_cases()]
    for name in ("step", "burst", "orphan", "overlap", "drive_trap", "sample_trap", "plain"):
        tests.append(Trial(name, "encoding", name, (0xa5, 0), constant(2, 18), {}))
    require(len({t.name for t in tests}) == len(tests), "duplicate public case")
    return tests


def vector(case):
    return loading(case.load()) + case.wave
