# SPDX-License-Identifier: Apache-2.0
"""Timed serial command, two retriable SPI replies, boundary failures and a nonserial observer."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256

from experiments.byte_reply import workloads as aligned
from experiments.resident_io.spi import frame
from experiments.resident_io.traces import check
from experiments.serial_spi.workloads import IDLE, P, exchange, expect, offer, serial
from experiments.spi_aperture.workloads import perturb
from experiments.timed_choice import firmware as prior, workloads as old
from experiments.timed_rows import assembler
from tools.assembler import AssemblyError
from . import arm_proof, certificate, firmware, probe_check, profiles


def suite():
    t8, t9 = prior.pressure(8), prior.pressure()
    return dict(eight=firmware.assemble(t8), nine=firmware.assemble(t9), falling=firmware.assemble(t9, tick=29),
                minimum=firmware.assemble(t9, period=8), maximum=firmware.assemble(t9, period=512),
                slow=firmware.assemble(t9, period=434),
                coincidence=firmware.observe([prior.coincidence(i) for i in range(512)]))


def separate(program):
    text = certificate.split(program)
    try:
        assembler.assemble(text)
    except AssemblyError as err:
        check("exceeds 255 words" in str(err), "wrong rejection")
        count = len([s for s in text.splitlines() if not s.startswith(".")])
        check(count == 265, "wrong separate handler count")
        return dict(words=count, reason=str(err), source_sha256=sha256(text.encode("ascii")).hexdigest())
    raise AssertionError("the separate release graph unexpectedly fits")


def cuts(tr, program, key):
    tr.load(key+"-cuts", program.image)
    counts = Counter()
    for bit in (1, 0):
        v = program.table.index(bit)
        answer = 0xa5 if bit else 0x3c
        offer(tr, v, program.bits)
        for cut in range(5, 257):
            wire = [128 | x for x in frame(cut & 255)]
            expect(tr.run(wire[:cut]), answer, P, partial=True)
            rows = tr.run([wire[cut-1] | 4]*4+[IDLE]*4)
            off = 1+max((i+1 for i, r in enumerate(rows) if r.oe & 8), default=0)
            check(off <= 6 and all(r.oe == r.value == 16 and not r.halted for r in rows[off-1:]),
                  ("changed class on a cut", v, cut))
            counts[off] += 1
        exchange(tr, answer, 0x69)
    check(sum(counts.values()) == 504 and max(counts) == (6 if key == "falling" else 5), "incomplete cuts")
    return dict(cuts=504, release_raw={str(k): v for k, v in sorted(counts.items())})


def reset(tr):
    tr.edge(ui=0xa1, enable=False)
    for _ in range(2):
        tr.edge(IDLE, enable=False)


def malformed(tr, program, key):
    tr.load(key+"-limits", program.image)
    by_width, late = {}, key == "falling"
    for width in range(7, 69):
        reset(tr)
        offer(tr, 1)
        widths = (width,)*16
        rows = tr.run([128 | x for x in frame(0x69, widths)]+[IDLE]*8)
        done = [i for i, r in enumerate(rows) if r.value == 32]
        fault = [i for i, r in enumerate(rows) if r.value == 64]
        if done:
            check(done == [16*width+19] and not fault and tr.edge(IDLE, ui=0x62).status == 0x69, "false done")
            expect(rows[:-8], 0xa5, widths)
            outcome = "done"
        elif fault:
            outcome = "error"
        else:
            check(late and width == 8, "unaccounted outcome")
            # The falling-only routine consumes two 16-clock bits as one.
            # It treats the final deselection as a cut and awaits retry.
            check(all(r.value == r.oe == 16 for r in rows[-4:]), "lost retry")
            exchange(tr, 0xa5, 0x96)
            outcome = "retained"
        by_width[str(width)] = outcome
    good = [int(k) for k, v in by_width.items() if v == "done"]
    check(good == ([15, 16] if late else list(range(7, 17))), "acceptance moved")
    reset(tr)
    # Force a stuck high starting at the second low tick after selection.
    offer(tr, 1)
    tr.run([128]*2)
    bad = tr.run([129]*64)
    error = next(i+1 for i, r in enumerate(bad) if r.value == 64)
    check(error == (35 if late else 22) and all(r.oe == r.value == 64 for r in bad[error-1:]), "stall change")
    reset(tr)
    # Earliest selection after the stop guard. Count directly from simultaneous high SCK and low CS.
    tr.run(serial(1)[:170])
    early = tr.run([129]*70)
    off = max([i+2 for i, r in enumerate(early) if r.oe & 8] or [1])
    check(off == (38 if late else 1), "wrong preselection stall")
    return dict(fixed=by_width, high_after_two_raw_low_error=error, early_selected_high_release=off)


def wide(tr, program):
    tr.load("wide", program.image)
    counts = [set() for _ in range(16)]
    for i in range(256):
        value = (i*37) % 512
        payload, _ = old.noisy_offer(tr, program, value, invert=True)
        intervals = tuple(7+((i*(1, 3, 7, 9)[j % 4]+j*j) % 10) for j in range(16))
        for j, width in enumerate(intervals):
            counts[j].add(width)
        wire = [128 | b for b in frame(i, intervals)]
        low = 0
        for j in range(8):
            rise = low+intervals[2*j]
            stop = rise+intervals[2*j+1]
            for t in range(low, stop):
                if t != rise+2:
                    wire[t] ^= 2
            low = stop
        rows = tr.run(wire)
        expect(rows, payload, intervals)
        check(tr.edge(IDLE, ui=0x62).status == i and tr.edge(IDLE, ui=0x63).status == 1, "wrong wide RX")
        tr.run([IDLE]*3)
    check(all(s == set(range(7, 17)) for s in counts), "width coverage")
    return dict(widths=list(range(7, 17)), requests=256, independent_schedules=10**16)


def contrast(tr, programs):
    results = {}
    for name in ("nine", "falling"):
        tr.load("contrast-"+name, programs[name].image)
        data = []
        for k in (17, 18, 29, 30):
            offer(tr, 1)
            widths = (15,)*16
            response = tr.run([128 | b for b in perturb(0x69, widths, k)])
            expect(response, 0xa5, widths)
            byte = tr.edge(IDLE, ui=0x62).status
            check(tr.edge(IDLE, ui=0x63).status == 1, "missing capture")
            tr.run([IDLE]*3)
            data.append(byte)
        check(data == ([105, 150, 150, 150] if name == "nine" else [105, 105, 105, 150]), "aperture")
        results[name] = data
    return dict(inverted_prefixes=[17, 18, 29, 30], request=105, read=results)


def controls(tr, programs):
    outputs = []
    p = programs["nine"]
    wire = serial(1)+[IDLE]*6
    wire[23] ^= 128
    for label, image, expected in (("right", p.image, 0xa5), ("early", arm_proof.early(p), 0x3c)):
        tr.load(label, image)
        rows = tr.run(wire)
        check(all(r.value == r.oe == (16 if i >= 172 else 0) for i, r in enumerate(rows)), "changed READY")
        exchange(tr, expected, 0xe7)
        outputs.append(expected)
    raw = [0]*630
    for t, pin in ((1, 1), (25, 2), (73, 0), (585, 1)):
        raw[t] = 1 << pin
    markers = []
    p = programs["coincidence"]
    for label, image, expected in (("right-pin", p.image, 16), ("other-pin", probe_check.wrong(p), 32)):
        tr.load(label, image)
        rows = tr.run(raw)
        check(all(r.value == r.oe == (expected if i == 626 else 0) for i, r in enumerate(rows)), "changed pulse")
        markers.append(expected)
    return dict(center=24, changed=23, command=1, ready=172, replies=outputs, marker=626, masks=markers)


def vectors(out=None, programs=None):
    programs = programs or suite()
    tr = profiles.Wire()
    record = dict(nine=old.nine(tr, programs["nine"]), eight=aligned.batch(tr, "eight", programs["eight"], 4),
                  faults=aligned.faults(tr, programs["eight"]), timing=old.timing(tr, programs),
                  observers=old.probes(tr, programs["coincidence"]), controls=controls(tr, programs),
                  wide=wide(tr, programs["nine"]), contrast=contrast(tr, programs),
                  split=separate(programs["nine"]))
    for key in ("nine", "falling"):
        record[key+"_cuts"] = cuts(tr, programs[key], key)
        record[key+"_limits"] = malformed(tr, programs[key], key)
    record["trace"] = tr.save(out / "bridge.hex") if out else tr.summary()
    return record
