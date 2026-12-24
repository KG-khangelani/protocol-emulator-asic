# SPDX-License-Identifier: Apache-2.0
"""Recover every STOP window and carry path from od128 instruction words."""
from __future__ import annotations

from hashlib import sha256
import struct
from typing import NamedTuple

from experiments.resident_io.traces import check
from tools.assembler import json_bytes, program_bytes

HALT = 0x80000000


class Schedule(NamedTuple):
    bits: int
    widths: tuple[int, ...]
    padding: tuple[int, ...]
    gaps: tuple[int, ...]  # Cost after each block, zero at a finite terminal.
    period: int
    overflow: tuple[int, int] | None
    bins: tuple[tuple[int, int, int, int, int], ...]


def _skip(words, pc):
    word = words[pc]
    n = (word >> 24) & 31
    target = pc+1+n
    check(n > 0 and word == (0x60000000 | n << 24) and target < len(words),
          "expected forward zero-count LOOP")
    return target


def _counter(words):
    """Walk every possible output count, including the all-ones branch."""
    if words[0] == 0xC500FFFF:
        return 0, 0, (), (0,), None
    init = _skip(words, 0)
    mask = words[init] >> 16
    bits = (mask >> 2).bit_length()
    check(1 <= bits <= 6 and bits+1 < len(words) and mask == ((1 << bits)-1) << 2
          and words[init] == (mask << 16 | mask << 8), "bad counter initialization")
    terminal = bits+1
    overflow = (terminal, mask >> 2) if words[terminal] == HALT else None
    check(init == 2+3*bits+int(overflow is None), "unexpected carry section size")
    padding = tuple(word & 65535 for word in words[1:terminal])
    seen, costs = set(), []
    for count in range(1 << bits):
        gpio, elapsed, pc = count << 2, 0, 1
        while pc < terminal:
            word = words[pc]
            pin = pc+1
            check(word >> 24 == (0xC5 | pin << 3), "wrong carry pin, polarity or branch")
            elapsed += 1
            if gpio & (1 << pin):
                pc += 1
            else:
                elapsed += word & 65535
                pc = (word >> 16) & 255
                break
        if overflow is not None and pc == terminal:
            check(count == (1 << bits)-1 and elapsed == bits, "early overflow")
            costs.append(0)
            continue
        check(terminal <= pc < init-1, "carry destination")
        update = words[pc]
        changed, oe, value = update >> 16, (update >> 8) & 255, update & 255
        check(0 < changed <= 255 and changed == oe and not (changed & ~mask)
              and not (value & ~changed), "bad SET or output ownership")
        after = (gpio & ~changed) | value
        check(after == ((gpio+4) & mask), "incorrect carry result")
        check(_skip(words, pc+1) == init+2, "carry does not return to first STOP")
        seen.update((pc, pc+1))
        costs.append(elapsed+2)
    check(seen == set(range(terminal+int(overflow is not None), init)), "unused carry words")
    return init+1, bits, padding, tuple(costs), overflow


def read(image):
    """Parse raw bytes and reject structural deviations, even after rehashing."""
    data = program_bytes(image)
    words = struct.unpack(f"<{len(data)//4}I", data)
    check(3 <= len(words) <= 128 and image.get("idle_inputs") == 0, "unexpected program or idle")
    arm, bits, padding, gaps, overflow = _counter(words)
    check(arm < len(words) and words[arm] == (0xC500FFFF | arm << 16), "bad START wait")
    first = arm+1
    pc, slots = first, []
    while True:
        check(pc+1 < len(words) and words[pc] >> 24 == 0xCD and words[pc+1] == HALT,
              "expected STOP wait followed by HALT")
        slots.append((pc+1, (words[pc] & 65535)+1))
        miss = (words[pc] >> 16) & 255
        pc += 2
        if pc >= len(words)-1:
            break
        check(miss == pc, "miss skips a STOP window")
    if bits:
        check(pc == len(words) and miss == 1, "bad transition to carry scan")
    elif pc == len(words):
        check(miss == first, "bad direct wrap")
    else:
        check(miss == pc and words[pc] == HALT, "missing terminal overflow")
        overflow = (pc, 0)

    # A held STOP beginning in a gap belongs to the following window.
    # For a cyclic counter the last gap thus precedes tick 0 modulo period.
    bins, t = [], 0
    for count, gap in enumerate(gaps):
        for slot, (halt, width) in enumerate(slots):
            lo = t if slot else t-gaps[count-1]
            bins.append((halt, count, lo, t+width-1, t))
            t += width
        t += gap
    codes = {row[:2] for row in bins}
    check(len(codes) == len(bins) and overflow not in codes, "ambiguous result")
    check(bins[-1][3]+1 == t+bins[0][2] and
          all(a[3]+1 == b[2] for a, b in zip(bins, bins[1:])), "coverage gap")
    return Schedule(bits, tuple(w for _, w in slots), padding, gaps, t, overflow, tuple(bins))


def certify(program):
    """Compare the measured schedule to a separate binary-carry timing formula."""
    raw = read(program.image)
    p = program.params
    n = 1 << raw.bits
    check((p["bits"], p["slots"], tuple(p["widths"]), tuple(p["padding"]), p["wrap"]) ==
          (raw.bits, len(raw.widths), raw.widths, raw.padding, raw.overflow is None),
          "compiler parameters disagree with raw program")
    # Transition to count c clears one bit for every trailing zero of c.
    by_bit = [(c & -c).bit_length()-1 for c in range(1, n)]
    expected = [3+i+raw.padding[i] for i in by_bit]
    expected.append(raw.bits+2 if p["wrap"] and raw.bits else 0)
    check(tuple(expected) == raw.gaps, "carry timing")
    sampled = sum(raw.widths)
    check(raw.period == n*sampled+sum(expected), "wrong period")
    widths = [hi-lo+1 for _, _, lo, hi, _ in raw.bins]
    return dict(bits=raw.bits, slots=len(raw.widths), bins=len(raw.bins),
                wrap=p["wrap"], period=raw.period, observed_ticks=n*sampled,
                blind_ticks=sum(raw.gaps), max_blind_ticks=max(raw.gaps),
                hold=1+max(raw.gaps), min_width=min(widths), max_width=max(widths),
                carries_by_bit=[by_bit.count(i) for i in range(raw.bits)],
                max_extra_feedback_ticks=sampled-1 if raw.bits else None,
                overflow=list(raw.overflow) if raw.overflow else None,
                binary_sha256=program.image["binary_sha256"],
                intervals_sha256=sha256(json_bytes(raw.bins)).hexdigest())


def mutations(program):
    """Change each bit once, re-hash the bytes, retain the original specification."""
    certify(program)
    data = bytearray(program_bytes(program.image))
    words = list(program.image["words"])
    image = dict(program.image, words=words)
    mutant = program._replace(image=image)
    rejected = 0
    for digit in range(len(data)*8):
        pc, bit = divmod(digit, 32)
        byte, offset = divmod(digit, 8)
        original = words[pc]
        words[pc] = f"{int(original, 16) ^ (1 << bit):08x}"
        data[byte] ^= 1 << offset
        image["binary_sha256"] = sha256(data).hexdigest()
        try:
            certify(mutant)
        except ValueError:
            rejected += 1
        else:
            raise ValueError(f"mutation survived at word {pc} bit {bit}")
        words[pc] = original
        data[byte] ^= 1 << offset
    return dict(tested=len(data)*8, rejected=rejected)
