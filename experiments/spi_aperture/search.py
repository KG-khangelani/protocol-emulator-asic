# SPDX-License-Identifier: Apache-2.0
"""Search even non-programmable eight-sample schedules for late MOSI."""
from __future__ import annotations

from collections import Counter
from itertools import groupby

from experiments.resident_io.spi import frame
from experiments.resident_io.traces import check
from experiments.subset_frontier.census import SELECT, ON, OFF, HALT, classify, coverage, cuts
from experiments.subset_frontier.program import SPLIT

REQUESTS = (0xab, 0xad)
REPLY = 0xaa
CHANGES = frozenset(range(ON, OFF, 32))


def slow(byte, prefix=3):
    """Each 16+16 bit starts with a low MOSI prefix at the public pins."""
    wire = frame(byte)
    for bit in range(8):
        for i in range(prefix):
            wire[32*bit+i] &= ~2
    return wire


def inputs(byte, prefix):
    """After two idle flushes, supply the engine's actual sampled pin values."""
    return ([4]*(SELECT+2) + slow(byte, prefix))[:HALT+1]


def reverse(byte):
    return int(f"{byte:08b}"[::-1], 2)


def schedules(request, *, prefix=3, mandatory=CHANGES):
    """Overapproximate the final uninterrupted group of eight STEPs.

    At every tick keep all distinct prefixes, the payload they imply for the
    AA reply and whether they crossed a required MISO change. Retain one
    concrete time witness per state. All future options depend only on the
    current tick and this key. Permit both bit orders and every receive pin.
    Outside the driven interval give the transmitter both possible bits.
    """
    pins = inputs(request, prefix)
    examples, origins = {}, set()
    other_pin = False
    for pin in range(8):
        for lsb in (False, True):
            desired = reverse(request) if lsb else request
            empty = (0, 0, False)
            paths = {empty: ()}
            for t, raw in enumerate(pins):
                # A group may always start later. A group in progress must
                # sample now if the two replies have to change in opposition.
                change = t in mandatory
                keep = {empty: ()} if change else paths.copy()
                outputs = ((REPLY >> (7 - (t-ON)//32) & 1,) if ON <= t < OFF else (0, 1))
                for (k, value, crossed), times in paths.items():
                    if raw >> pin & 1 != desired >> (7-k) & 1:
                        continue
                    for bit in outputs:
                        sent = 2*value + bit
                        hit = crossed or change
                        new = (*times, t)
                        if k == 7:
                            if not hit:
                                other_pin = True
                            original = reverse(sent) if lsb else sent
                            examples.setdefault(original, dict(rx=pin, lsb=lsb, ticks=list(new)))
                            origins.add(pin)
                        else:
                            keep.setdefault((k+1, sent, hit), new)
                paths = keep
    return examples, sorted(origins), other_pin


def verify_example(byte, payload, example):
    """Recheck the stored time witness by direct serial simulation."""
    rows = inputs(byte, 3)
    times = example["ticks"]
    check(len(times) == len(set(times)) == 8 and times == sorted(times) and
          ON <= times[0] < times[-1] < OFF, "bad sample group")
    required = {t for t in CHANGES if times[0] <= t <= times[-1]}
    check(required and required <= set(times), "missed a change")
    result = 0
    for t in times:
        sample = rows[t] >> example["rx"] & 1
        if example["lsb"]:
            tx, payload = payload & 1, payload >> 1
            result = (sample << 7) | (result >> 1)
        else:
            tx, payload = payload >> 7, (payload << 1) & 255
            result = 2*result + sample
        check(tx == (1 - ((t-ON)//32) % 2), "wrong reply waveform")
    check(result == byte, "wrong sampled response")


def transitions(byte):
    """Independent bound from the number of one-runs, without time search."""
    wire = inputs(byte, 3)
    for pin in range(8):
        values = [raw >> pin & 1 for raw in wire]
        if pin >= 2:
            check(sum(v for v, _ in groupby(values)) <= 2, "unexpected extra input")
            continue
        check(not any(values[:ON] + values[OFF:]), "high outside response")
        for t in CHANGES:
            check(values[t] == 0 and sum(v for v, _ in groupby(values[t:t+32])) <= 1,
                  "clock cell contains more than one high run")
    candidates = set()
    for little in (False, True):
        target = f"{byte:08b}"[::(-1 if little else 1)]
        check(sum(int(x) for x, _ in groupby(target)) == 4 and target.count("0") == 3,
              "requires exactly three isolated zeros between four one-runs")
        # Each gap must cross a mandatory transition. Each transition
        # consumes a zero sample. Exactly three zero samples are available.
        for initial in (0, 1):
            tx = initial
            data = 0
            for bit in target:
                if bit == "0":
                    tx ^= 1
                data = 2*data + tx
            candidates.add(reverse(data) if little else data)
    return candidates


def decide():
    # G26's late-issue exclusion also holds for any other request. On
    # the last lost clock the engine cannot exit WAIT and raise DONE.
    slots = coverage()
    check(slots["inclusive_ranges"][-2] == [265, 280, "set"], "expected terminal interval")
    sets, cases = [], {}
    for request in REQUESTS:
        # Confirm that every interrupted alternative used for G26 is
        # still legal with this request. Up through the issue step the
        # entire public stimulus and therefore the executions coincide.
        normal = slow(request)
        shared = set()
        for cut, reference in cuts():
            branch = normal[:cut] + [normal[cut-1] | 4]*4 + [4]*4 + frame(request ^ 255)
            check(all(a & 5 == b & 5 for a, b in zip(reference, branch)) and
                  len(reference) == len(branch) and normal[:cut] == branch[:cut],
                  "changed interruption fixture")
            shared.add(SELECT + cut-1)
        check(set(range(ON, OFF-15)) <= shared, "missing abort alternative")
        rows, pins, other = schedules(request)
        possible = set(rows)
        check(possible == transitions(request) and REPLY not in possible and not other,
              "unresolved or inconsistent receive group")
        for payload, example in rows.items():
            verify_example(request, payload, example)
        early, _, _ = schedules(request, prefix=2)
        loose, _, other_loose = schedules(request, mandatory=frozenset())
        check(REPLY in early and REPLY in loose and other_loose, "weak negative control")
        cases[f"{request:02x}"] = dict(
            pins=pins, shared_prefixes=len(shared), payloads=[f"{v:02x}" for v in sorted(possible)],
            representative_groups={f"{k:02x}": row for k, row in sorted(rows.items())},
            early_allows_reply=REPLY in early, no_changes_allows_other_pin=other_loose)
        sets.append(possible)
    check(all(sets) and not set.intersection(*sets), "one alternate payload still suffices")
    old = classify()
    accepted, counts = [], Counter()
    for mask, result in enumerate(old["by_mask"]):
        ops = {op for i, op in enumerate(old["mask_bits_lsb_first"]) if mask >> i & 1}
        if SPLIT <= ops:
            check(result in ("step", "split"), "inconsistent witness")
            accepted.append(mask)
            counts[len(ops)] += 1
    check(len(accepted) == 16, "wrong subset count")
    return dict(requests=cases, intersection=[], mandatory=sorted(CHANGES),
                mask_bits_lsb_first=old["mask_bits_lsb_first"], late_masks=accepted,
                late_by_size={str(n): counts[n] for n in range(10)},
                intervals=[dict(first=0, last=2, count=40, smallest=4),
                           dict(first=3, last=29, count=16, smallest=5),
                           dict(first=30, last=None, count=0, smallest=None)])
