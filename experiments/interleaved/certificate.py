# SPDX-License-Identifier: Apache-2.0
"""Walk raw STOP, GPIO and carry instructions and certify the resulting intervals."""
from __future__ import annotations

from copy import copy
from hashlib import sha256
import struct
from typing import NamedTuple

from experiments.arrival import certificate as prior
from experiments.arrival import exact as prior_exact
from experiments.resident_io.traces import check
from tools.assembler import json_bytes, program_bytes
from tools.od128_sim import Od128Chip
from . import decode, firmware

HALT = 0x80000000


class Schedule(NamedTuple):
    bits: int
    widths: tuple[int, ...]
    padding: tuple[int, ...]
    period: int
    overflow: tuple[int, int] | None
    bins: tuple[tuple[int, int, int, int, int], ...]
    observations: tuple[tuple[int, int], ...]


def read(image):
    """Follow the no-STOP path. Check every possible first high test on the way."""
    binary = program_bytes(image)
    words = struct.unpack(f"<{len(binary)//4}I", binary)
    check(3 <= len(words) <= 128 and image.get("idle_inputs") == 0, "bad length or idle")
    if words[0] == 0xC500FFFF:
        phase = prior.read(image)
        check(not phase.bits, "expected a direct phase program")
        return Schedule(0, phase.widths, (), phase.period, phase.overflow, phase.bins,
                        tuple((row[4], row[3]) for row in phase.bins))

    skip = (words[0] >> 24) & 31
    init, arm, first = skip+1, skip+2, skip+3
    check(skip and first < len(words) and words[0] == (0x60000000 | skip << 24),
          "expected initial zero-count skip")
    mask = words[init] >> 16
    bits = (mask >> 2).bit_length()
    check(1 <= bits <= 6 and mask == ((1 << bits)-1) << 2 and
          words[init] == (mask << 16 | mask << 8), "bad initial output count")
    check(words[arm] == (0xC500FFFF | arm << 16), "incorrect START test")

    touched = {0, init, arm}
    pc, slots = first, []
    while pc < len(words) and words[pc] >> 24 == 0xCD:
        check(pc+1 < len(words) and words[pc+1] == HALT and
              (words[pc] >> 16 & 255) == pc+2, "incorrect ordinary STOP window")
        slots.append((pc+1, (words[pc] & 65535)+1))
        touched.update((pc, pc+1))
        pc += 2
    check(slots and pc < len(words), "missing ladder or carry")
    scan = pc
    bins, spans, codes = [], [], set()
    gaps, tick = 0, 0

    def observe(halt, count, width):
        # With a two-sample pulse the preceding blind tick belongs to
        # this decision. Group adjacent decisions yielding the same code.
        nonlocal tick, gaps
        check(halt < len(words) and words[halt] == HALT, "STOP does not lead to HALT")
        touched.add(halt)
        lo = bins[-1][3]+1 if bins else 0
        check(0 <= tick-lo <= 1, "consecutive blind ticks")
        gaps += tick-lo
        hi = tick+width-1
        spans.append((tick, hi))
        code = halt, count
        if bins and bins[-1][:2] == code:
            bins[-1] = (*code, bins[-1][2], hi, bins[-1][4])
        else:
            check(code not in codes, "terminal code would mean two intervals")
            bins.append((*code, lo, hi, tick))
            codes.add(code)
        tick += width

    padding = [None]*bits
    overflow = None
    for count in range(1 << bits):
        for halt, width in slots:
            observe(halt, count, width)
        pc, updated, seen = scan, False, set()
        gpio = count << 2
        while True:
            check(0 < pc < len(words) and pc not in seen, "invalid carry path")
            word = words[pc]
            seen.add(pc)
            touched.add(pc)
            if word == HALT:
                # The final count test is one edge beyond the last STOP check.
                check(gpio == mask and not updated and tick == spans[-1][1]+2,
                      "early or mistimed overflow")
                overflow = (pc, count)
                break
            if word >> 24 == 0:
                changed, enabled, value = word >> 16, (word >> 8) & 255, word & 255
                check(not updated and enabled == changed and not (changed & ~mask)
                      and not (value & ~changed), "bad counter SET")
                gpio = (gpio & ~changed) | value
                check(gpio == ((count+1) << 2 & mask), "wrong next count")
                updated = True
                tick += 1
                pc += 1
                continue
            check((word & 0xC3000000) == 0xC1000000, "expected branching WAIT_PIN")
            pin, level = word >> 27 & 7, word >> 26 & 1
            dest, timeout = word >> 16 & 255, word & 65535
            if pin == 1 and level:
                check(updated and dest == first, "missing post-update return")
                if gpio:
                    bit = (gpio & -gpio).bit_length()-3
                    check(padding[bit] in (None, timeout), "inconsistent extra observation")
                    padding[bit] = timeout
                else:
                    check(timeout == 0, "unexpected wrap padding")
                observe(pc+1, gpio >> 2, timeout+1)
                break
            check(not updated and timeout == 0, "bad single-tick comparison")
            if pin == 1:
                # Inverted test. A high STOP takes the failure branch.
                observe(dest, count, 1)
                pc += 1
            else:
                check(level and 2 <= pin < 2+bits, "wrong feedback pin or level")
                pc = pc+1 if gpio & (1 << pin) else dest
                tick += 1
    check(None not in padding and overflow not in codes and touched == set(range(len(words))),
          "unreachable word, missing update or ambiguous overflow")
    period = spans[-1][1]+1
    check(period == tick-int(overflow is not None) and
          period == gaps+sum(b-a+1 for a, b in spans), "period mismatch")
    return Schedule(bits, tuple(w for _, w in slots), tuple(padding), period,
                    overflow, tuple(bins), tuple(spans))


def certify(program):
    """Compare actual decisions with the independent closed-form carry costs."""
    raw = read(program.image)
    if not raw.bits:
        return prior.certify(program)
    p = program.params
    check((p["bits"], p["slots"], tuple(p["widths"]), tuple(p["padding"]), p["wrap"]) ==
          (raw.bits, len(raw.widths), raw.widths, raw.padding, raw.overflow is None),
          "declared profile disagrees with binary")
    counts = 1 << raw.bits
    # Before each increment with k trailing ones there are k+1 bit
    # tests, k+1 STOP probes, one SET, then one or more STOP probes.
    by_bit = [counts >> (i+1) for i in range(raw.bits)]
    carry = sum((2*i+4+extra)*n for i, (extra, n) in enumerate(zip(raw.padding, by_bit)))
    tail = 2*raw.bits + (2 if p["wrap"] else -2)
    block = sum(raw.widths)
    check(raw.period == counts*block + carry + tail, "wrong carry duration")
    observed = sum(last-first+1 for first, last in raw.observations)
    blind = raw.period-observed
    check(blind == 3*counts-4+2*int(p["wrap"]), "wrong count of unobserved ticks")
    expected = counts*len(raw.widths)+2*counts-int(not p["wrap"])*(1+int(raw.bits == 1))
    check(len(raw.bins) == expected, "wrong number of codes")
    widths = [hi-lo+1 for _, _, lo, hi, _ in raw.bins]
    return dict(bits=raw.bits, slots=len(raw.widths), bins=len(raw.bins),
                wrap=p["wrap"], period=raw.period, observed_ticks=observed,
                blind_ticks=blind, max_blind_ticks=1, hold=2,
                min_width=min(widths), max_width=max(widths), carries_by_bit=by_bit,
                carry_ticks=carry, terminal_ticks=tail, max_extra_feedback_ticks=block-1,
                overflow=list(raw.overflow) if raw.overflow else None,
                binary_sha256=program.image["binary_sha256"],
                intervals_sha256=sha256(json_bytes(raw.bins)).hexdigest(),
                observations_sha256=sha256(json_bytes(raw.observations)).hexdigest())


def mutations(program):
    """Rehash every single-bit change and check it against the original profile."""
    certify(program)
    data = bytearray(program_bytes(program.image))
    image = dict(program.image, words=list(program.image["words"]))
    mutant = program._replace(image=image)
    rejected = 0
    for digit in range(len(data)*8):
        pc, bit = divmod(digit, 32)
        byte, shift = divmod(digit, 8)
        original = image["words"][pc]
        image["words"][pc] = f"{int(original, 16) ^ (1 << bit):08x}"
        data[byte] ^= 1 << shift
        image["binary_sha256"] = sha256(data).hexdigest()
        try:
            certify(mutant)
        except ValueError:
            rejected += 1
        else:
            raise ValueError(f"mutation survived at word {pc} bit {bit}")
        data[byte] ^= 1 << shift
        image["words"][pc] = original
    return dict(tested=len(data)*8, rejected=rejected)


def exact():
    """Use the G34 interval walk with independently decoded interleaved images."""
    programs = firmware.programs()
    tables = {k: decode.layout(p) for k, p in programs.items()}
    for k, p in programs.items():
        certify(p)
        prior_exact._check_layout(tables[k])
    result = prior_exact._cover(*(tables[k] for k in decode.THREE))
    controls = decode.expected(17)
    controls["phase63"] = decode.expected(18)["phase63"]
    check(decode.decode_three(controls) == 18, "missing silent skew control")
    check(tables["medium"].sample(1760) == 1761, "missing duration control")
    return dict(**result, engines=3, full_pc_reads=3,
                feedback_pins=sum(t.bits for t in tables.values()),
                stop_high_ticks=max(t.hold for t in tables.values()),
                words=sum(len(p.image["words"]) for p in programs.values()),
                load_edges=sum(p.summary()["load_edges"] for p in programs.values()),
                skew=dict(onset=17, phase63=18, decoded=18),
                short_pulse=dict(onset=1760, high_ticks=1, next_medium_sample=1761))


def short_sweep():
    """Fork the idle prefix at every raw onset. Score both durations through HALT."""
    program = firmware.short()
    table = decode.layout(program)
    check(table.period == 3200 and table.hold == 2, "wrong short representative")
    base = Od128Chip()
    load = base.load_program(program.image)
    for _ in range(6):
        base.tick()
    base.tick(uio_in=1)
    rows = []
    misses = 0
    for tick in range(table.period):
        for duration in (1, 2):
            # No loader writes can occur after the fork. Branches share
            # the read-only program array and copy all sequential state.
            trial = copy(base)
            missed = table.sample(tick) >= tick+duration
            when = None if missed else tick
            halt = table.halt(when)
            pc, count = table.lookup(when)
            feedback = trial.outputs(0)["uio_out"]
            for t in range(tick, halt+1):
                pads = feedback | (2 if t < tick+duration else 0)
                out = trial.tick(uio_in=pads)
                feedback = out["uio_out"]
                check(out["uio_oe"] == table.mask and not feedback & ~table.mask,
                      "unexpected direction or undriven value")
                if t < halt:
                    check(out["uo_out"] >> 5 in (1, 3), "early halt or fault")
            check(out["uo_out"] == (0xA0 | (pc & 31)), "wrong halt edge or status")
            readback = trial.tick(ui_in=0x66, uio_in=feedback)
            code = (readback["uo_out"], readback["uio_out"] >> 2)
            check(code == (pc, count) and readback["uio_oe"] == table.mask
                  and feedback == count << 2, "wrong terminal readback")
            bucket = table.decode(code)
            if bucket is None:
                check(duration == 1 and missed, "missed two-sample pulse")
                misses += 1
            else:
                check(bucket.lo <= tick <= bucket.hi, "wrong onset interval")
            rows.append((tick, duration, halt, *code))
        base.tick(uio_in=base.outputs(0)["uio_out"])
    check(misses == 188, "short pulse loss count")
    return dict(onsets=table.period, load_edges=load, cases=len(rows),
                one_tick_overflows=misses, two_tick_overflows=0,
                binary_sha256=program.image["binary_sha256"],
                results_sha256=sha256(json_bytes(rows)).hexdigest())
