# SPDX-License-Identifier: Apache-2.0
"""Specialize and compress a complete digital Ethernet test frame."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby, product
import zlib

from experiments.resident_io.build import Program
from tools.assembler import CAPACITY, TARGET, assemble
from .pipeline import level

BROADCAST = b"\xff"*6
LOCAL = bytes.fromhex("feffffffffff")
EXPERIMENTAL = bytes.fromhex("88b5")
PREFIX = b"\x55"*7 + b"\xd5"
HALF = 2  # 40 MHz core, 10 Mbit/s digital waveform.


def frame_bytes(data, source=LOCAL):
    if type(data) is not bytes or len(data) != 46:
        raise ValueError("supply exactly 46 payload bytes")
    if type(source) is not bytes or len(source) != 6 or source[0] & 3 != 2:
        raise ValueError("use a six-byte locally administered unicast source")
    body = BROADCAST + source + EXPERIMENTAL + data
    return PREFIX + body + zlib.crc32(body).to_bytes(4, "little")


def manchester(frame):
    return "".join("01" if octet & (1 << i) else "10" for octet in frame for i in range(8))


def runs(symbols, *, donate=False):
    """Donate a final delay tick to setting up a following LOOP."""
    out = []
    for symbol, items in groupby(symbols):
        duration = HALF*len(list(items))
        out += [level(int(symbol)), f"WAIT cycles={duration-2}"]
    if donate:
        delay = int(out.pop().split("=")[1])
        if delay:
            out.append(f"WAIT cycles={delay-1}")
    return out


def repeats(wave):
    """Candidates at every half-cell offset. Only maximal repetitions are offered."""
    choices = [[] for _ in wave]
    for i in range(len(wave)):
        for width in range(2, 31):
            # Every Manchester run is at most two halves. 15 runs fill
            # 30 of 31 loop words. No longer literal period can fit.
            piece = wave[i:i+width]
            if len(piece) != width or not wave.startswith(piece, i+width):
                continue
            cost = len(runs(piece))
            if cost > 31:
                continue
            n = 2
            while n < 255 and wave.startswith(piece, i+n*width):
                n += 1
            choices[i].append((1+cost, i+n*width, n, width))
            # The shorter period already spans the long periodic region.
            # This pruning deliberately makes the compiler heuristic.
            if n*width > 30 and n < 255:
                break
    return choices


@dataclass(frozen=True)
class Plan:
    words: int
    slots: tuple[str, str]
    actions: tuple[tuple, ...]


def solve(wave, choices, slots, *, record=False):
    """Shortest path over offset, next TX slot and available LOOP setup tick.

    A burst uses exactly eight consecutive half-cells. An even number
    restores the initial slot selection for the next trigger. Direct runs
    can give up one wait tick to a following LOOP. Bursts and loops cannot.
    """
    n = len(wave)
    inf = 1 << 24
    fixed = [[inf]*(n+1) for _ in slots]
    loop = [[inf]*(n+1) for _ in slots]
    fixed[0][n] = 0
    path = {} if record else None
    for i in range(n-1, -1, -1):
        can_pair = i+1 < n and wave[i] == wave[i+1]
        for phase, pattern in enumerate(slots):
            plain, repeat = fixed[phase], loop[phase]
            for cost, end, count, width in choices[i]:
                if cost + plain[end] < repeat[i]:
                    repeat[i] = cost + plain[end]
                    if record:
                        path[phase, i, True] = ("loop", end, False, count, width)
            # Two pre-encoded nibbles can also fill one repeated octet.
            if pattern and wave.startswith(pattern+slots[1-phase], i):
                period = pattern + slots[1-phase]
                many = 1
                while many < 255 and wave.startswith(period, i+16*many):
                    many += 1
                end = i+16*many
                if many > 1 and 3+plain[end] < repeat[i]:
                    repeat[i] = 3+plain[end]
                    if record:
                        path[phase, i, True] = ("pair", end, False, many, 16)
            for end in range(i+1, i+2+can_pair):
                for donate, candidate in ((False, 2+plain[end]),
                                          (True, 2+repeat[end]-int(end == i+1))):
                    if candidate < plain[i]:
                        plain[i] = candidate
                        if record:
                            path[phase, i, False] = ("literal", end, donate)
            if pattern and wave.startswith(pattern, i) and 1+fixed[1-phase][i+8] < plain[i]:
                plain[i] = 1+fixed[1-phase][i+8]
                if record:
                    path[phase, i, False] = ("burst", i+8, False)
    first_loop = loop[0][0] <= 1+fixed[0][0]
    # Fixed latency after the trigger, including the setup tick.
    cost = min(loop[0][0], 1+fixed[0][0])
    if not record:
        return cost
    actions = []
    phase, i, branch = 0, 0, first_loop
    while i < n:
        action = path[phase, i, branch]
        actions.append(action)
        phase ^= int(action[0] == "burst")
        i, branch = action[1:3]
    if phase != 0 or branch:
        raise ValueError("unbalanced schedule")
    return Plan(cost, slots, tuple(actions))


def layout(wave, *, bursts=False, search=False):
    choices = repeats(wave)
    slots = ("", "")
    if bursts:
        if search:
            vocabulary = sorted({wave[i:i+8] for i in range(len(wave)-7)})
            pairs = product(vocabulary, repeat=2)
        else:
            # Consider every half-bit rotation of the first payload byte.
            # This keeps the repeated-octet experiment cheap to reproduce.
            offset = 16*(len(PREFIX) + 14)
            tile = wave[offset:offset+16]*2
            pairs = sorted({(tile[i:i+8], tile[i+8:i+16]) for i in range(16)})
        slots = min(pairs, key=lambda pair: solve(wave, choices, pair))
    return solve(wave, choices, slots, record=True)


def render(wave, plan):
    burst = f"SHIFT_BURST tx=0 rx=2 order=msb period={HALF}"
    lines = []
    if plan.actions[0][0] not in ("loop", "pair"):
        lines.append("WAIT cycles=0")
    start = 0
    for i, (kind, end, donate, *args) in enumerate(plan.actions):
        if kind == "literal":
            lines += runs(wave[start:end], donate=donate)
        elif kind == "burst":
            lines.append(burst)
        elif kind in ("loop", "pair"):
            count, width = args
            lines.append(f"LOOP count={count} end=tail{i}")
            lines += [burst, burst] if kind == "pair" else runs(wave[start:start+width])
            lines.append(f"tail{i}:")
        else:
            raise ValueError("unrecognized schedule")
        start = end
    return lines


def compile_frame(data, *, source=LOCAL, bursts=False, search=False):
    packet = frame_bytes(data, source)
    wave = manchester(packet)
    plan = layout(wave, bursts=bursts or search, search=search)
    if plan.words + 6 > CAPACITY:
        raise ValueError(f"frame needs {plan.words+6} words in this layout, capacity is {CAPACITY}")
    slots = [f".data TX{i} {int(s, 2)}" for i, s in enumerate(plan.slots) if s]
    lines = [f".target {TARGET}", ".idle 0", *slots, "armed:",
             "WAIT_PIN pin=3 level=1 timeout=65535 on_timeout=armed", *render(wave, plan),
             "SET mask=1 value=0 oe=0", f"WAIT cycles={96*2*HALF-6}",
             "drain:", "WAIT_PIN pin=3 level=0 timeout=65535 on_timeout=drain",
             "WAIT_PIN pin=3 level=1 timeout=0 on_timeout=armed", "HALT"]
    source_text = "\n".join([*lines, ""])
    image = assemble(source_text)
    if len(image["words"]) != plan.words + 6:
        raise ValueError("inconsistent program cost")
    return Program(source_text, image, dict(wire_bytes=packet.hex(), half_ticks=HALF,
                                           trigger=3, line=0, slots=plan.slots,
                                           loops=sum(a[0] in ("loop", "pair") for a in plan.actions),
                                           bursts=sum(2*a[3] if a[0] == "pair" else int(a[0] == "burst")
                                                      for a in plan.actions)))
