# SPDX-License-Identifier: Apache-2.0
"""Derive G38 intervals from loaded words and count all detections and misses."""
from __future__ import annotations

from hashlib import sha256
from itertools import combinations_with_replacement
import json
from math import prod
import struct

from experiments.arrival import certificate as previous
from experiments.arrival import decode as original
from experiments.arrival import exact
from experiments.arrival.exact import require
from tools.assembler import json_bytes, program_bytes
from . import decode, firmware


def _medium(image):
    """Walk the shared SET, all four counter paths and every STOP window."""
    data = program_bytes(image)
    require(len(data) == 512 and image.get("idle_inputs") == 0, "medium length or idle")
    words = struct.unpack("<128I", data)
    require(previous._skip(words, 0) == 7 and words[7] == words[9] == 0x000C0C00 and
            words[8] == 0xC508FFFF, "wrong initialization, START or post-START clear")
    costs, used = [], {0, 7, 8}
    for count in range(4):
        gpio, pc, updated = count << 2, 1, False
        visited = set()
        while pc != 10:
            require(pc in (1, 2, 3, 4, 5, 6, 9) and pc not in visited, "invalid carry path")
            visited.add(pc)
            word = words[pc]
            if pc in (1, 2):
                # Pin 2 tests high, pin 3 tests low, both issue exactly once.
                require(not updated and word >> 24 == (0xD5 if pc == 1 else 0xD9)
                        and word & 0xffff == 0, "wrong count comparison")
                level, pin = word >> 26 & 1, word >> 27 & 7
                pc = pc+1 if (gpio >> pin & 1) == level else word >> 16 & 255
            elif pc in (3, 5, 9):
                mask, enabled, value = word >> 16, word >> 8 & 255, word & 255
                require(not updated and mask == enabled and not (mask & ~12) and
                        not (value & ~mask), "wrong SET or output ownership")
                gpio = (gpio & ~mask) | value
                updated = True
                pc += 1
            else:
                require(updated, "missing SET before return")
                pc = previous._skip(words, pc)
        require(updated and gpio == ((count+1) % 4) << 2, "wrong count")
        used.update(visited)
        costs.append(len(visited))
    require(used == set(range(10)), "unused control words")

    widths = []
    for pc in range(10, 128, 2):
        target = pc+2 if pc < 126 else 1
        require(words[pc] >> 16 == 0xCD00 | target and words[pc+1] == previous.HALT,
                "wrong STOP probe, timeout or HALT")
        widths.append((words[pc] & 0xffff)+1)
    require(widths[0] <= 59 and widths[1:] == [63]*58, "wrong medium windows")

    # The clear between ARM and slot zero is the last instruction of
    # a conceptual wrap. Tick 0 is blind. The actual first probe is at 1.
    tick, bins = 1, []
    for count, gap in enumerate(costs):
        for index, width in enumerate(widths):
            lo = tick if index else tick-costs[count-1]
            bins.append(original.Bin(11+2*index, count, lo, tick+width-1, tick))
            tick += width
        tick += gap
    require(costs == [3, 4, 3, 3] and tick-1 == 4*sum(widths)+13, "wrong carry duration")
    return original.Layout(tuple(bins), 2, tick-1, None)


def layout(program):
    return _medium(program.image) if "first" in program.params else original.layout(program)


def schedule(program):
    """Per-image arithmetic certificate, with G33/G34 checks on the unchanged copies."""
    if "first" not in program.params:
        return previous.certify(program)
    table = _medium(program.image)
    first = program.params["first"]
    block = first+58*63
    require(table.bins[0].hi == first and table.period == 4*block+13, "profile disagrees with words")
    widths = [row.width for row in table.bins]
    return dict(bits=2, slots=59, bins=len(widths), wrap=True, period=table.period,
                observed_ticks=4*block, blind_ticks=13, max_blind_ticks=4, hold=table.hold,
                first_probe=1, initial_blind_ticks=1, carry_ticks=[3, 4, 3, 3],
                min_width=min(widths), max_width=max(widths), overflow=None,
                max_extra_feedback_ticks=block-2, binary_sha256=program.image["binary_sha256"],
                intervals_sha256=sha256(json_bytes(table.bins)).hexdigest())


def mutations(program):
    """Rehash each single-bit change, retaining the original declared program."""
    if "first" not in program.params:
        return previous.mutations(program)
    schedule(program)
    data = bytearray(program_bytes(program.image))
    words = list(program.image["words"])
    image = dict(program.image, words=words)
    mutant = program._replace(image=image)
    rejected = 0
    for digit in range(len(data)*8):
        pc, bit = divmod(digit, 32)
        byte, shift = divmod(digit, 8)
        initial = words[pc]
        words[pc] = f"{int(initial, 16) ^ (1 << bit):08x}"
        data[byte] ^= 1 << shift
        image["binary_sha256"] = sha256(data).hexdigest()
        try:
            schedule(mutant)
        except ValueError:
            rejected += 1
        else:
            raise ValueError(f"mutation survived at word {pc} bit {bit}")
        words[pc] = initial
        data[byte] ^= 1 << shift
    return dict(tested=len(data)*8, rejected=rejected)


def _delays(table):
    """Count skipped raw ticks between successive actual observation spans."""
    first = table.bins[0].first
    edge = table.bins[0].lo
    cursor, delays = 0, {}
    for row in table.bins:
        require(row.lo == edge <= row.first <= row.hi and table.decode(row.code) == row,
                "bad interval partition")
        for tick in range(cursor, row.first):
            delays[tick] = row.first-tick
        cursor = edge = row.hi+1
        for t in (row.lo, row.hi):
            u = t % table.period
            require(table.lookup(u) == row.code and table.sample(u) == u+max(0, row.first-t),
                    "wrong endpoint or wrap")
    require(edge == table.period+table.bins[0].lo, "incomplete period")
    if table.wrap:
        for tick in range(cursor, table.period):
            delays[tick] = table.period+first-tick
    require(max(delays.values(), default=0)+1 == table.hold, "wrong pulse saturation")
    return delays


def _lengths(fine, medium, slow):
    """The only duration-sensitive onsets are in the two controllers' gaps."""
    require(not _delays(fine), "phase misses STOP")
    repeating, finite = _delays(medium), _delays(slow)
    require(repeating.get(0) == 1 and min(repeating) == 0, "missing initial blind tick")
    require(all(t % medium.period not in repeating for t in finite), "overlapping misses")
    saturation = max(medium.hold, slow.hold)
    lengths = [dict(high_ticks=d, medium_missed=0, slow_missed=0, both_missed=0)
               for d in range(1, saturation+1)]

    def exercise(tick, delay, name):
        table = medium if name == "medium" else slow
        require(table.sample(tick) == tick+delay, "wrong missed duration")
        full = dict(phase63=fine.lookup(tick), medium=medium.lookup(tick), slow=slow.lookup(tick))
        missing = dict(full)
        missing[name] = table.overflow
        for row in lengths:
            duration = row["high_ticks"]
            observed = decode.expected(tick, duration)
            require(observed == (missing if duration <= delay else full),
                    "wrong detection or omission")
            require(decode.decode_three(observed) == tick, "duration alias")
            if duration <= delay:
                row[name+"_missed"] += 1

    # A missing slow word leaves only phase and medium. Require a unique
    # pair across the whole horizon. A missing medium word retains the
    # finite interval, so phase must distinguish misses only in that bin.
    seen = set()
    for tick, delay in finite.items():
        key = fine.lookup(tick), medium.lookup(tick)
        require(key not in seen, "indistinguishable slow misses")
        seen.add(key)
        exercise(tick, delay, "slow")
    seen.clear()
    previous_code, last, peak = None, None, 0
    for offset in range(0, decode.HORIZON, medium.period):
        for gap, delay in repeating.items():
            tick = gap+offset
            if tick >= decode.HORIZON:
                break
            code = slow.lookup(tick)
            if code != previous_code:
                seen.clear()
                previous_code = code
            phase = fine.lookup(tick)
            require(phase not in seen, "indistinguishable medium misses")
            seen.add(phase)
            peak = max(peak, len(seen))
            exercise(tick, delay, "medium")
            last = tick
    for row in lengths:
        row["both_observed"] = decode.HORIZON-row["medium_missed"]-row["slow_missed"]
    exceptions = decode.HORIZON-lengths[0]["both_observed"]
    require(lengths[-1]["both_observed"] == decode.HORIZON, "pulse length failed to saturate")
    return dict(durations=lengths, saturation=saturation, exceptional_onsets=exceptions,
                duration_decodes=exceptions*saturation, peak_gaps_per_slow_bin=peak,
                distinct_nonempty_codes=decode.HORIZON+exceptions,
                medium_blind_ticks=list(repeating), last_medium_gap=last,
                first_slow_gap=min(finite), last_slow_gap=max(finite))


def _bounds():
    """Apply G37's per-word successor argument to every allocation of seven pins."""
    # H+I-1 <= 2I and H+I <= 128, with H HALTs and I other reachable words.
    halts = max(h for h in range(129) for i in range(129-h) if h+i-1 <= 2*i)
    symbols = [halts*(1 << bits)+1 for bits in range(7)]
    maximum, split = max((prod(symbols[b] for b in group), group)
                         for group in combinations_with_replacement(range(7), 3) if sum(group) <= 7)
    # G35 counts ordinary windows plus before/after-SET HALTs, paying
    # six control words per count bit. The new medium image directly
    # shares its clear SET and falls outside this narrower family.
    old = max(prod((64-3*b)*(1 << b) for b in group)
              for group in combinations_with_replacement(range(7), 3) if sum(group) <= 8)
    require(halts == 64 and max(maximum, old) < decode.HORIZON+1, "failed pin exclusion")
    return dict(reachable_halts_at_most=halts, codes_by_feedback_bits=symbols,
                max_codes_with_seven_pins=maximum, maximizing_split=list(split),
                required=decode.HORIZON+1, minimum_feedback_pins=8,
                g35_family_eight_pin_upper_bound=old)


def _controls():
    predict, recover = decode.expected, decode.decode_three
    absent = predict(None)
    require(absent == dict(phase63=None, medium=None, slow=(7, 63)) and recover(absent) is None,
            "wrong absence code")
    try:
        recover(absent, elapsed=decode.READ_TICK-1)
    except ValueError:
        pass
    else:
        raise ValueError("premature status accepted")
    require(recover(dict(predict(17), phase63=predict(18)["phase63"])) == 18,
            "lost skew control")
    first, second = 3705, 3768
    early, late = predict(first), predict(second)
    require(dict(early, medium=late["medium"]) == late and recover(late) == second and
            dict(late, medium=None) == early and recover(early) == first and
            decode.halts(second)["medium"] == second+3, "lost mixed-time or repeat control")
    omitted = dict(phase63=2, medium=64, slow=14869)
    for name, other in omitted.items():
        require([n for n in decode.THREE if predict(1)[n] != predict(other)[n]] == [name],
                "missing omitted-copy alias")
    # A slightly narrower first slot still has enough period for a
    # unique held-pulse intersection. It aliases two slow misses.
    alternative = layout(firmware.medium(first=45))
    a, b = 781246, 39062503
    slow = decode.tables()["slow"]
    require(alternative.period >= max(r.width for r in slow.bins)+63 and
            a % 63 == b % 63 and alternative.lookup(a) == alternative.lookup(b) and
            all(alternative.sample(t) == t and slow.sample(t) > t for t in (a, b)),
            "missing short-pulse alias")
    # In the original two-bit wrapping layout, 58 slots allow only
    # 232 hits plus running. Phase always hits for an in-range pulse.
    old_capacity = 63*(4*58+1)*(64*53+1)
    require(old_capacity < decode.HORIZON, "old slot count no longer excluded")
    return dict(skew=dict(onset=17, phase63=18, decoded=18),
                two_pulses=dict(first=first, second=second, decoded=second),
                mixed_status_times=dict(onset=second, medium_read=second+2, decoded=first),
                rejected_elapsed=decode.READ_TICK-1, aliases_with_one_if_omitted=omitted,
                first_width_45_alias=[a, b], previous_58_slots_at_most=old_capacity)


def certify():
    """Certify the common deadline, all onset intervals and each possible miss."""
    images = firmware.programs()
    for program in images.values():
        schedule(program)
    fine, medium, slow = (layout(images[k]) for k in decode.THREE)
    require(fine.period == 63 and fine.hold == 1 and medium.period == 14829 and
            slow.period == decode.HORIZON and slow.halt(None) == decode.READ_TICK and
            medium.halt(None) is None and fine.halt(None) is None, "read timing")
    # Outside the gap sets every duration gives precisely the held-pulse
    # codes. _cover checks every translated intersection and every fine
    # phase offset. The explicit walk then checks all gap lengths.
    coverage = exact._cover(fine, medium, slow)
    lengths = _lengths(fine, medium, slow)
    summaries = {name: program.summary() for name, program in images.items()}
    pins = fine.bits+medium.bits+slow.bits
    bounds = _bounds()
    require(pins == bounds["minimum_feedback_pins"], "wrong construction cost")
    return dict(status="PASS_EIGHT_PINS", ticks=[0, decode.HORIZON-1],
                earliest_status_tick=decode.READ_TICK, engines=3, feedback_pins=pins,
                event_pins_per_engine=2, max_full_pc_reads=3, stop_high_ticks=1,
                words=sum(s["words"] for s in summaries.values()), allocated_words=3*128,
                load_edges=sum(s["load_edges"] for s in summaries.values()), images=summaries,
                no_event=decode.expected(None), no_event_halts=decode.halts(None),
                bounds=bounds, controls=_controls(), **coverage, **lengths)


if __name__ == "__main__":
    print(json.dumps(certify(), indent=2, sort_keys=True))
