# SPDX-License-Identifier: Apache-2.0
"""Partition G37 into sustained detections, two disjoint miss sets and absence."""
from __future__ import annotations

import json
from itertools import combinations_with_replacement
from math import prod

from experiments.arrival import exact
from experiments.arrival.exact import require
from experiments.interleaved import certificate as raw
from experiments.interleaved import firmware
from experiments.interleaved.decode import layout
from . import decode


def _gaps(table):
    """Reconstruct skipped clocks from the actual raw-word observation spans."""
    next_tick = 0
    holes = []
    for first, last in table.observations:
        require(next_tick <= first <= next_tick+1 and first <= last, "unexpected sampling gap")
        if first != next_tick:
            holes.append(next_tick)
        next_tick = last+1
    require(next_tick == table.period, "period ends without an observation")
    return holes


def _roundtrip(tick, missed):
    # At a blind onset a second high sample changes exactly one code.
    brief = decode.expected(tick)
    held = decode.expected(tick, 2)
    require(brief[missed] == decode.tables()[missed].overflow and
            [k for k in decode.THREE if brief[k] != held[k]] == [missed] and
            decode.decode_three(brief) == decode.decode_three(held) == tick,
            "duration-dependent decoding failure")


def _misses(fine, medium, slow, primary):
    """Test uniqueness in time order, independently of the decoder's gap lifting."""
    require(not _gaps(fine), "phase can miss STOP")
    gaps, finite = _gaps(medium), _gaps(slow)
    slow_seen = set()
    for tick in finite:
        require(medium.sample(tick) == tick, "both counters miss")
        # Overflow conveys no slow interval. The two remaining codes alone
        # must distinguish each skipped STOP tick throughout the horizon.
        key = fine.lookup(tick), medium.lookup(tick)
        require(key not in slow_seen, "ambiguous slow miss")
        slow_seen.add(key)
        if primary:
            _roundtrip(tick, "slow")

    previous, phases = None, set()
    count = peak = 0
    last = None
    for start in range(0, decode.HORIZON, medium.period):
        for gap in gaps:
            tick = start+gap
            if tick >= decode.HORIZON:
                break
            code = slow.lookup(tick)
            # _check_layout established one contiguous bin for each slow code.
            # Clear the phase set only at a change to a different slow bin.
            if code != previous:
                previous = code
                phases.clear()
            phase = fine.lookup(tick)
            require(phase not in phases, "ambiguous medium miss")
            phases.add(phase)
            peak = max(peak, len(phases))
            count += 1
            last = tick
            if primary:
                _roundtrip(tick, "medium")

    total = len(slow_seen)+count
    return dict(both_counters_observed=decode.HORIZON-total, both_missed=0,
                medium_missed=count, medium_gaps_per_period=len(gaps),
                first_medium_miss=gaps[0], last_medium_miss=last,
                peak_medium_misses_per_slow_bin=peak,
                slow_missed=len(slow_seen), first_slow_miss=finite[0], last_slow_miss=finite[-1],
                distinct_nonempty_codes_any_duration=decode.HORIZON+total)


def _profile(programs, *, primary=False):
    tables = [layout(programs[n]) for n in decode.THREE]
    fine, medium, slow = tables
    for name, table in zip(decode.THREE, tables):
        raw.certify(programs[name])
        exact._check_layout(table)
    require(slow.period == decode.HORIZON and slow.halt(None) == decode.READ_TICK and
            fine.halt(None) is None and medium.halt(None) is None and
            fine.hold == 1 and medium.hold == slow.hold == 2,
            "wrong period, pulse length or deadline")
    # For every two-or-more-tick pulse both counters encode their complete
    # onset intervals. This includes onsets one tick before a probe. All
    # one-tick detections outside the miss sets produce the same codes.
    coverage = exact._cover(fine, medium, slow)
    misses = _misses(fine, medium, slow, primary)
    summaries = {name: programs[name].summary() for name in decode.THREE}
    cost = dict(engines=3, feedback_pins=sum(t.bits for t in tables),
                event_pins_per_engine=2, max_full_pc_reads=3, allocated_words=3*128,
                words=sum(p["words"] for p in summaries.values()),
                load_edges=sum(p["load_edges"] for p in summaries.values()))
    return dict(**cost, **coverage, **misses,
                images=summaries if primary else dict(medium=summaries["medium"]))


def _controls():
    predict, recover = decode.expected, decode.decode_three
    absent = predict(None)
    require(absent == dict(phase63=None, medium=None, slow=(127, 63)) and
            recover(absent) is None, "bad absence code")
    try:
        recover(absent, elapsed=decode.READ_TICK-1)
    except ValueError:
        pass
    else:
        raise ValueError("premature read accepted")

    skew = dict(predict(17), phase63=predict(18)["phase63"])
    require(recover(skew) == 18, "missing phase skew control")

    # The earlier pulse is invisible to medium. A second pulse 63 clocks
    # later replaces that omission by the same codes as the later pulse alone.
    early, late = 2223, 2286
    first, second = predict(early), predict(late)
    contaminated = dict(first, medium=second["medium"])
    premature = dict(second, medium=None)
    require(contaminated == second and recover(contaminated) == late and
            premature == first and recover(premature) == early and
            decode.halts(late)["medium"] == late+3, "missing read-time controls")

    # Knowing that a specific engine missed is essential. Removing any
    # readout altogether aliases ordinary captures even with a full pulse.
    omissions = dict(phase63=1, medium=63, slow=17_829)
    for name, other in omissions.items():
        require([n for n in decode.THREE if predict(0)[n] != predict(other)[n]] == [name],
                "wrong omitted-copy example")

    # A valid G35 medium program is inadequate for this decoder. Its first
    # two count changes both hide STOPs 28 phase periods apart.
    original = layout(firmware.programs()["medium"])
    slow = decode.tables()["slow"]
    a, b = 1760, 3524
    require(original.sample(a) > a and original.sample(b) > b and a % 63 == b % 63 and
            slow.sample(a) == a and slow.sample(b) == b and slow.lookup(a) == slow.lookup(b),
            "missing gap collision")
    return dict(skew=dict(onset=17, phase63=18, decoded=18),
                two_pulses=dict(first=early, second=late, decoded=late),
                mixed_status_times=dict(onset=late, medium_read=late+2, decoded=early),
                rejected_elapsed=decode.READ_TICK-1, aliases_with_zero_if_omitted=omissions,
                g35_medium_with_six_bit_slow_alias=[a, b])


def _bound():
    """Arithmetic conditional on the restricted control-flow and readout grammar."""
    # With H halted and I other reachable words, H+I-1 <= 2I and H+I <= 128.
    halts = max(h for h in range(129) for i in range(129-h) if h+i-1 <= 2*i)
    codes = halts*64+1
    require(halts == 64 and codes**2 < decode.HORIZON+1, "two-copy bound failed")
    return dict(reachable_halts_at_most=halts, binary_feedback_bits=6, running_codes=1,
                codes_per_copy_at_most=codes, two_copies_at_most=codes**2,
                required=decode.HORIZON+1, minimum_engines=3)


def _compiler_bound():
    """Maximum alphabet in the G35 ladder family at one common status deadline.

    All misses follow the same no-detection path. A finite image either
    overflows by the deadline or is still running. The two outcomes cannot
    both supply distinct miss symbols for the same image and read time.
    Cyclic images run indefinitely on that path. A successful observation
    always reaches HALT before a finite no-detection path reaches overflow.
    """
    sizes = []
    for bits in range(7):
        # Each ordinary slot costs two words. With a counter there are
        # at most two additional STOP codes per count. The all-ones
        # finite tail drops its post-SET code, and for one bit drops the
        # old-count probe as well. Add one no-detection result.
        if bits:
            finite = (128-6*bits-4)//2
            cyclic = (128-6*bits-7)//2
            cap = (1 << bits)*(finite+2)-int(bits == 1)
            wrap_cap = (1 << bits)*(cyclic+2)+1
        else:
            finite = cyclic = 63
            cap = wrap_cap = 64
        for wrap, slots, count in ((False, finite, cap), (True, cyclic, wrap_cap)):
            image = firmware.ladder(slots, 1, bits, wrap=wrap)
            require(len(layout(image).bins)+1 == count, "wrong maximum ladder alphabet")
        sizes.append(dict(bits=bits, finite=cap, cyclic=wrap_cap))

    maximum, split = max(
        (prod(max(sizes[b]["finite"], sizes[b]["cyclic"]) for b in group), group)
        for group in combinations_with_replacement(range(7), 3) if sum(group) <= 8)
    require(maximum < decode.HORIZON+1, "compiler-family pin bound failed")
    return dict(engines=3, alphabet_sizes=sizes, max_codes_with_eight_pins=maximum,
                maximizing_split=list(split), required=decode.HORIZON+1,
                minimum_feedback_pins=9)


def certify():
    programs = decode.programs()
    main = _profile(programs, primary=True)
    comparisons = {}
    for bits, slots in ((4, 18), (5, 14)):
        alternative = firmware.ladder(slots, 63, bits, wrap=True)
        comparisons[f"{bits}_bit_medium"] = _profile(dict(programs, medium=alternative))
    return dict(status="PASS_SINGLE_TICK", ticks=[0, decode.HORIZON-1],
                earliest_status_tick=decode.READ_TICK, stop_high_ticks=1,
                no_event=decode.expected(None), no_event_halts=decode.halts(None),
                max_success_tick=decode.HORIZON+2, primary=main, alternatives=comparisons,
                controls=_controls(), restricted_bound=_bound(), compiler_bound=_compiler_bound())


if __name__ == "__main__":
    print(json.dumps(certify(), indent=2, sort_keys=True))
