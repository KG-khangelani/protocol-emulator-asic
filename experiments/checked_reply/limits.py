# SPDX-License-Identifier: Apache-2.0
"""Nominal G20/G30 public-pin comparison and deliberate out-of-fixture inputs."""
from __future__ import annotations

from copy import deepcopy

from experiments.resident_io.traces import Trace, check
from experiments.token_reply.firmware import compile_endpoint as original
from .firmware import compile_endpoint


SE0, K, J, SE1 = range(4)
EOP, END_J, DRIVE = 1133, 1233, 1333
ZERO_CHECKS = range(1149, 1185)
IDLE_CHECKS = range(1216, 1330)

# Address 63, endpoint 10. Take the actual two-bit symbols from the E0094
# exhaustive stream. Cell 0 occupies the least significant pair of bits.
PACKED = 0x209555A65556A595999
REQUEST = [(PACKED >> (2*i)) & 3 for i in range(37)
           for _ in range((i+1)*100//3 - i*100//3)] + [J]*100
# G20 pin contract, including the driven final J and following release.
NAK = [level for level, width in ((K, 33), (J, 34), (K, 33), (J, 34), (K, 33), (J, 34),
                                  (K, 66), (J, 66), (K, 100), (J, 67), (K, 33),
                                  (SE0, 67), (J, 33)) for _ in range(width)]
RELEASE = DRIVE + len(NAK)
STOP = RELEASE + 260


def permits(wave, revised):
    """Pin-time oracle for changes at or after EOP, independent of the ROM."""
    if revised:
        for region, expected in ((ZERO_CHECKS, SE0), (IDLE_CHECKS, J)):
            for i in region:
                mask = 1 << ((i-region.start) % 2)
                if (wave[i] ^ expected) & mask:
                    return False
        return True
    # G20 tested K then J in each zero cell, then K once and J continuously.
    return (all(not (wave[i] & K or wave[i+1] & J) for i in (1149, 1183))
            and not (wave[1216] & K) and all(x & J for x in wave[1217:1330]))


def transaction(trace, wave, revised, *, start=0, conflict=False):
    """Check every driven and released tick, including silence after a mismatch."""
    check(len(wave) in (DRIVE, DRIVE+1) and wave[:EOP] == REQUEST[:EOP], "changed prefix")
    accepted = permits(wave, revised)
    halt = None
    readback = J
    for i in range(start, STOP):
        row = trace.edge(wave[i] if i < len(wave) else readback)
        check(row.status & 32 and row.status >> 6 != 3, ("not ready or fault", i, row))
        if row.halted and halt is None:
            halt = i
        if halt is not None:
            check(row.halted, "halt did not stick")
        if accepted and DRIVE <= i < RELEASE:
            check(row.oe == 3 and row.value == NAK[i-DRIVE], ("wrong reply", i, row))
        else:
            check(row.oe == row.value == 0, ("unexpected drive", i, row))
        readback = (SE1 if conflict else row.value) if row.oe else J
    check(not accepted or halt is None, "halt on response")
    return dict(drive_ticks=len(NAK) if accepted else 0, halt_tick=halt)


def selected():
    """Use a fresh load per pair member. Some trials also retry without reloading."""
    yield "clean", REQUEST
    for name, value in (("sparse_SE0", SE0), ("sparse_K", K), ("last_K_only", K)):
        wave = REQUEST.copy()
        wave[EOP:1200] = [J]*67
        if name != "last_K_only":
            wave[1150] = value
        wave[1184] = value
        yield name, wave
    yield "SE1_before_drive", REQUEST[:END_J] + [SE1]*100
    # For each observation, corrupt exactly the unobserved wire. These
    # patterns can remove SE0 or J entirely. Shift each by a tick as a control.
    zero = [J if i % 2 else K for i in range(EOP, 1200)]
    idle = [SE1 if i % 2 else SE0 for i in range(1200, DRIVE)]
    yield "no_SE0", REQUEST[:EOP] + zero + REQUEST[1200:]
    yield "no_J", REQUEST[:1200] + idle
    yield "neither", REQUEST[:EOP] + zero + idle
    yield "shift_no_SE0", REQUEST[:EOP] + [x ^ 3 for x in zero] + REQUEST[1200:]
    yield "shift_no_J", REQUEST[:1200] + [x ^ 3 for x in idle]
    yield "SE1_between_windows", REQUEST[:1185] + [SE1]*31 + REQUEST[1216:]
    for value, lead in ((SE1, 5), (SE0, 5), (K, 4), (K, 3), (K, 1)):
        wave = REQUEST.copy()
        wave[-lead] = value
        yield f"{('SE0', 'K', 'J', 'SE1')[value]}_minus_{lead}", wave
    yield "conflicting_readback", REQUEST


def paired(trace, programs):
    """Record selected public cases for independent HDL replay."""
    results = {}
    repeat = {"sparse_SE0", "sparse_K", "SE1_before_drive", "neither"}
    for name, wave in selected():
        results[name] = {}
        for version, program in programs.items():
            revised = version == "G30"
            trace.load(version+"-"+name, program)
            check(not any(row.oe for row in trace.run([J]*6)), "unexpected startup drive")
            trial = transaction(trace, wave, revised, conflict=name == "conflicting_readback")
            if name in repeat:
                if trial["halt_tick"] is None:
                    retry = transaction(trace, REQUEST, revised)
                    trial["retry_ticks"] = retry["drive_ticks"]
                else:
                    rows = trace.run(REQUEST+[J]*(STOP-DRIVE))
                    check(all(r.halted and r.oe == r.value == 0 for r in rows), "halted retry")
                    trial["retry_ticks"] = 0
            results[name][version] = trial
    for name in ("sparse_SE0", "sparse_K", "SE1_before_drive"):
        pair = results[name]
        check(pair["G20"]["drive_ticks"] == 633 and pair["G30"]["drive_ticks"] == 0,
              ("required contrast", name))
    check(trace.summary()["edges"] <= 130000, "guard trace too long")
    return results


def disturbance(at, pin, kind):
    """Invert a wire for one tick, two ticks, or until nominal first drive.

    At drive minus one the two-tick case includes the first drive tick.
    No persistent disturbance extends into the planned response.
    """
    check(EOP <= at < DRIVE and pin in (0, 1), "bad disturbance")
    stop = {"one": at+1, "two": at+2, "persistent": DRIVE}[kind]
    wave = REQUEST.copy()
    if stop > DRIVE:
        wave.append(J)
    for i in range(at, stop):
        wave[i] ^= 1 << pin
    return wave


def ranges(points):
    """Lossless [first, last inclusive, stride] triples for ordered onset ticks."""
    result = []
    i = 0
    while i < len(points):
        stride = points[i+1]-points[i] if i+1 < len(points) else 1
        j = i
        while j+1 < len(points) and points[j+1]-points[j] == stride:
            j += 1
        result.append([points[i], points[j], stride])
        i = j+1
    return result


def sweep(programs):
    """Fork the same post-load prefix for each perturbation. Only pins are scored."""
    prefix = {}
    for version, program in programs.items():
        t = Trace()
        t.load(version, program)
        rows = t.run([J]*6 + REQUEST[:EOP])
        check(all(r.oe == r.value == 0 and not r.halted for r in rows), "bad sweep prefix")
        prefix[version] = t
    counts = {}
    for kind in ("one", "two", "persistent"):
        counts[kind] = {}
        for pin in (0, 1):
            escapes = {v: [] for v in programs}
            halted = {v: [] for v in programs}
            for at in range(EOP, DRIVE):
                wave = disturbance(at, pin, kind)
                for version, base in prefix.items():
                    result = transaction(deepcopy(base), wave, version == "G30", start=EOP)
                    if result["drive_ticks"]:
                        escapes[version].append(at)
                    elif result["halt_tick"] is not None:
                        halted[version].append(at)
            old, new = set(escapes["G20"]), set(escapes["G30"])
            row = dict(tested_per_image=DRIVE-EOP, newly_blocked=len(old-new),
                       newly_missed=len(new-old))
            for version in programs:
                row[version] = dict(escapes=len(escapes[version]), escape_starts=ranges(escapes[version]),
                                    halts=len(halted[version]), halt_starts=ranges(halted[version]))
            counts[kind][str(pin)] = row
    return counts


def measure(out):
    check(len(REQUEST) == DRIVE and REQUEST[EOP:1200] == [SE0]*67
          and REQUEST[1200:] == [J]*133 and len(NAK) == 633, "wrong nominal fixture")
    programs = dict(G20=original(63, 10).image, G30=compile_endpoint(63, 10).image)
    trace = Trace()
    cases = paired(trace, programs)
    trace.write(out / "guard.hex")
    return dict(trace=trace.summary(), cases=cases, sweep=sweep(programs),
                address=63, endpoint=10, phase=0, period_ticks="100/3",
                drive_tick=DRIVE, release_tick=RELEASE, onset_ticks_inclusive=[EOP, DRIVE-1],
                ranges="first, last inclusive, stride")
