# SPDX-License-Identifier: Apache-2.0
"""Check the finite steps of E0117. This is not an exhaustive ROM search."""
from __future__ import annotations

from collections import Counter
from itertools import combinations, product
import json

from experiments.resident_io.traces import check
from experiments.spi_aperture import run as aperture
from experiments.spi_aperture.search import decide
from experiments.spi_deadline import run as deadline
from experiments.spi_deadline.firmware import compile_tight
from .firmware import P

CAPACITY = 128
BODY = 31


def required(n):
    """Independent bit coordinates. Integers 0..15 name live payload bits."""
    stream = ["H"]
    for b in range(n+2):
        data = list("HL"*4) if b < n else list(range(8*(b-n), 8*(b-n)+8))
        stream += ["L", *data, "H"]
    return stream


def address_cost(n):
    """At least this many addresses when WAIT or LOOP is absent.

    A full header invocation with zero inputs either exits once on a
    jump or traverses the same body on every iteration. The E0117 proof
    also rules out sharing with a later unlooped visit. Thus a window
    longer than the store must contain a pending timer or a repetition.
    Keep only windows wholly preceding the first payload.
    """
    stream = required(n)
    first = stream.index(0)
    check(first == 10*n+2 and all(a != b for a, b in zip(stream, stream[1:])), "missing change")
    # At the end three extra SETs are required. The two high stops
    # could share a word only in a repeating loop spanning the second
    # start. At most one pending SAMPLE can be placed in the two
    # constant cells. It cannot straddle the SET separating the cells.
    remaining = [i for i in range(first, len(stream)) if isinstance(stream[i], str)]
    check([stream[i] for i in remaining] == ["H", "L", "H"] and
          remaining[0]+2 == stream.index(8), "missing compulsory suffix")
    lo = []
    for delayed in (None, 0, 1):
        # Grant the delayed cell for free including its own SET.
        lo.append(sum(P for i in range(2) if i != delayed))
    check(min(lo) > BODY, "a repeated stop might fit")
    # Charge one timing witness per disjoint middle window. By this
    # point a repeating body can no longer change a constant output.
    windows = [(i*P+BODY+1, (i+1)*P) for i in range(first)]
    check(all(b-a > CAPACITY for a, b in windows)
          and all(b < c for (_, b), (c, _) in zip(windows, windows[1:])), "overlapping time charges")
    cost = dict(fixed_sets=first+len(remaining), time_addresses=len(windows), live_tx=1, halt=1)
    # Even granting reuse of the high stop word, at least one entire
    # stop/start cell lacks a delayed sample. Charge its timing window.
    relaxed = dict(cost, fixed_sets=first+2, time_addresses=len(windows)+1)
    check(sum(cost.values()) == sum(relaxed.values()), "suffix charge")
    return dict(total=sum(cost.values()), costs=cost, minimum_stop_gap_steps=min(lo),
                with_shared_stop=relaxed, witness_window=P-BODY-1)


def fixed_positions(n, capacity):
    """Finite part of the sharper per-cell count proved in E0117.

    Count the starts and stops as well. One pending SAMPLE may be
    spent in each fixed region after live data. If two regions use
    the same sample, the enclosing loop header pays for the duplicate.
    The executable count is conditional on the control lemma in E0117.
    """
    check(type(n) is int and n >= 0 and 0 < capacity <= 255, "invalid size")
    stream = required(n)
    fixed = [i for i, bit in enumerate(stream) if isinstance(bit, str)]
    live = [stream.index(b) for b in (0, 8)]
    first, second = live
    check(fixed == [*range(first), first+8, second-1, second+8]
          and first+10 == second and len(fixed) == 10*n+5, "wrong fixed boundaries")
    for t in fixed:
        check((t == 0 or stream[t-1] != stream[t]) and
              (t+1 == len(stream) or stream[t+1] != stream[t]), "cell can merge")
    # One interval per fixed cell. In a timer-free interval all cycles
    # are fresh issues, so pigeonhole forces a repeated RUN address.
    width = P-BODY-1
    check(width > capacity, "no compulsory timer or loop")
    receipts = set()
    counts, repaired = [], 0
    for before, after in product((None, first+8, second-1), (None, second+8)):
        samples = [v for v in (before, after) if v is not None]
        undelayed = [v for v in (first+8, second-1) if v not in samples]
        check(undelayed and P > BODY, "repeated serial body may connect the bytes")
        for alias in range(1+int(len(samples) == 2)):
            # The duplicate's loop emits. A loop paid for by two RUN
            # visits wholly inside a fixed window cannot emit.
            charges = {t: ("other", t) for t in fixed if t not in samples}
            charges.update({t: ("sample", 0 if alias else t) for t in samples})
            if len(set(charges.values())) < len(fixed):
                check(alias and before is not None and after is not None, "unexpected sharing")
                charges[after] = ("emitting loop", before)
                repaired += 1
            check(set(charges) == set(fixed), "lost time window")
            counts.append(len(set(charges.values())))
            receipts.add((before, after, alias))
    check(len(receipts) == 8 and repaired == 2, "missing delayed-sample case")
    timing = min(counts)
    cost = dict(sets=len(fixed), timing=timing, launches=len(live), halt=1)
    check(sum(cost.values()) == 20*n+13, "bad count")
    return dict(required=sum(cost.values()), terms=cost, width=width,
                delayed_sample_cases=len(receipts), shared_sample_cases=repaired, address_limit=capacity)


def verify_short(programs):
    """Direct word construction independent of labels and assembler annotations."""
    counts = []
    for n in range(7):
        totals = fixed_positions(n, CAPACITY)
        counts.append(totals["required"])
        if n == 6:
            check(counts[-1] > CAPACITY, "six may fit")
            continue
        image = programs["pin" if n == 5 else "pin"+str(n)].image
        raw = []
        for bit in required(n):
            if isinstance(bit, str):
                raw.append(0x00010100 | int(bit == "H"))
                raw.append(0xfd000000 | ((len(raw)+1) << 16) | (P-2))
            elif bit % 8 == 0:
                raw.append(0xa0600000 | (P << 5))
        raw.append(0x80000000)
        check([int(w, 16) for w in image["words"]] == raw and len(raw) == counts[-1]
              and len(raw) <= CAPACITY, "short construction")
    return dict(through_six=counts, six=fixed_positions(6, CAPACITY),
                sixteen=fixed_positions(16, CAPACITY))


def sensitivity():
    # An uninterrupted TX group must touch a payload interior. Compare
    # two pairs whose four endpoint bits coincide. Without burst or
    # step, DRIVE needs a completed SAMPLE to advance to that coordinate.
    pairs = [(0, 0), (2, 0)]
    endpoints = {tuple(v >> k & 1 for v in pair for k in (0, 7)) for pair in pairs}
    check(len(endpoints) == 1 and pairs[0][0] != pairs[1][0], "uninformative endpoint control")
    # A constant-output framing step cannot be a serial issue, even
    # on an unused output, for both all-zero and all-one payloads.
    modes = []
    for tx, drain in product(range(8), (False, True)):
        def pin(bit):
            return int(bit and not drain) << tx, int(not bit or not drain) << tx

        check(pin(0) != pin(1), "hidden output")
        modes.append((tx, drain))
    sizes = [address_cost(n)["total"] for n in range(7)]
    check(sizes == [9, 29, 49, 69, 89, 109, 129] and sizes[-1] > CAPACITY, "six-frame threshold")
    # At six, discounting one address from the conservative tally
    # would lose the strict inequality.
    check(sizes[-1]-1 == CAPACITY, "lost sensitivity")
    return dict(costs_through_six=sizes, six=address_cost(6), sixteen=address_cost(16),
                serial_pin_modes=len(modes), equal_endpoints=[list(p) for p in pairs])


def operations(program):
    return frozenset(i["opcode"] for i in program.image["instructions"])


def census(programs):
    """Intersect the exact UART and K=29 SPI decisions on all 512 masks."""
    spi = decide()
    record = json.loads(aperture.EVIDENCE.read_bytes())
    check(spi == record["minimum"] and record["status"] == "PASS_SPI_APERTURE_DIGITAL",
          "changed G27 result")
    tight = compile_tight()
    prior = json.loads(deadline.EVIDENCE.read_bytes())
    check(prior["status"] == "PASS_SPI_DEADLINE_DIGITAL" and prior["programs"]["tight"] == tight.summary()
          and prior["digital"]["witnesses"]["tight"]["stream"]["status"] == "PASS",
          "changed G31 witness")
    bits = spi["mask_bits_lsb_first"]
    fixed = {"SET", "WAIT", "LOOP", "HALT"}
    extra = ({"SHIFT_BURST"}, {"SHIFT_STEP"}, {"DRIVE", "SAMPLE"})
    witness = {k: operations(programs[k]) for k in ("burst", "step", "split")}
    check(len(bits) == len(set(bits)) == 9 and
          all(witness[k] == fixed | add for k, add in zip(witness, extra, strict=True)),
          "wrong operation families")
    feasible = []
    for mask in range(512):
        ops = {op for i, op in enumerate(bits) if mask >> i & 1}
        possible = fixed <= ops and any(add <= ops for add in extra)
        check(possible == any(v <= ops for v in witness.values()), "witness mismatch")
        check((mask in spi["late_masks"]) == (operations(tight) <= ops), "wrong SPI census")
        if possible:
            feasible.append(mask)
    joint = sorted(set(spi["late_masks"]).intersection(feasible))

    def results(rows):
        minima = [v for v in rows if all(u == v or u & v != u for u in rows)]
        classes = [[op for i, op in enumerate(bits) if v >> i & 1] for v in minima]
        by_size = Counter(len(d) for n in range(10) for d in combinations(bits, n)
                          if sum(1 << bits.index(op) for op in d) in rows)
        check(sum(by_size.values()) == len(rows), "lost masks")
        return dict(masks=rows, minimum=min(by_size), minimal_sets=classes,
                    by_size={str(k): v for k, v in sorted(by_size.items())})

    uart, both = results(feasible), results(joint)
    check(len(feasible) == 26 and len(joint) == 4 and both["minimum"] == 7 and
          both["minimal_sets"] == [sorted(witness["split"] | operations(tight))], "wrong joint masks")
    return dict(order=bits, uart=uart, combined=both, capacity=sensitivity(),
                sharp=verify_short(programs))
