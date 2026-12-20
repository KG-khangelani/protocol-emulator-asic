# SPDX-License-Identifier: Apache-2.0
"""Full public stimuli for A3. Expected outputs come from bytes and absolute edge numbers."""
from __future__ import annotations

from collections import Counter
from itertools import accumulate

from experiments.byte_reply import workloads as aligned
from experiments.resident_io.traces import Pins, check
from experiments.serial_spi.workloads import IDLE, exchange, serial
from . import firmware, model, probes as observation, proof


class Wire(model.Trace):
    def run(self, inputs):
        return [Pins(*r[:3]) for r in super().run(inputs)]


def suite():
    eight = firmware.pressure(8)
    nine = firmware.pressure()
    return dict(eight=firmware.assemble(eight), nine=firmware.assemble(nine),
                slow=firmware.assemble(nine, period=434), minimum=firmware.assemble(nine, period=8),
                maximum=firmware.assemble(nine, period=512),
                coincidence=firmware.observe([firmware.coincidence(v) for v in range(512)]))


def noisy_offer(tr, program, command, *, invert=False, center=None):
    bits, p = program.bits, program.period
    ready = (bits+1)*p+p//2+4
    wire = serial(command, bits, p)+[IDLE]*6
    flips = 0
    for i in range(bits):
        for j in range(p):
            if (j == p//2 and i == center) or (j != p//2 and invert):
                wire[(i+1)*p+j] ^= 128
                flips += 1
    actual = sum((wire[(k+1)*p+p//2] >> 7) << k for k in range(bits))
    check(actual == (command if center is None else command ^ (1 << center)), "wrong stimulus")
    rows = tr.run(wire)
    check(len(rows) > ready and all(r.value == r.oe == (16 if i >= ready else 0) and not r.halted
                                    for i, r in enumerate(rows)), ("disturbed READY", bits, p, command))
    payload = program.image["payloads"]["TX0" if program.table[actual] else "TX1"]
    return payload, flips


def nine(tr, program):
    tr.load("nine", program.image)
    start = len(tr.records)
    classes, all_commands, pairs = Counter(), set(), set()
    changed = 0
    for i in range(1024):
        value = (i*197+31) % 512
        decision = program.table[value]
        request = (classes[decision]*53+3) % 256
        classes[decision] += 1
        pairs.add((decision, request))
        all_commands.add((value, i >= 512))
        reply, flips = noisy_offer(tr, program, value, invert=i >= 512)
        changed += flips
        widths = tuple(15+((i >> (j % 10)) & 1) for j in range(16))
        exchange(tr, reply, request, widths)
    check(len(all_commands) == 1024 and len(pairs) == 512 and changed == 512*9*15, "missing nine-bit case")
    check(set(tr.records[start::11]) == {3} and set(tr.records[start+1::11]) == {0, 0x62, 0x63},
          "host intervention during repeated service")
    return dict(services=len(all_commands), commands=512, changed_off_center=changed,
                slots=[classes[0], classes[1]], reply_request_pairs=len(pairs), edges=(len(tr.records)-start)//11)


def timing(tr, programs):
    cases = []
    for name in ("minimum", "slow", "maximum"):
        prg = programs[name]
        tr.load(name, prg.image)
        tests = []
        for v in (0, 1, 255, 256, 257, 511):
            reply, flips = noisy_offer(tr, prg, v, invert=True)
            exchange(tr, reply, v & 255)
            tests.append([v, reply, flips])
        cases.append(dict(period=prg.period, cases=tests))
    prg = programs["eight"]
    tr.load("silent-control", prg.image)
    comparison = []
    for pos in (None, 16, 17, 24):
        pins = serial(32, 8)+[IDLE]*6
        if pos is not None:
            pins[pos] ^= 128
        rows = tr.run(pins)
        ready = next(i for i, r in enumerate(rows) if r.oe)
        check(ready == 156 and rows[ready].value == 16, "disturbed ready")
        reply = 0xa5 if pos == 24 else 0x3c
        exchange(tr, reply, 0x96)
        comparison.append(dict(flipped=pos, ready=ready, reply=reply))
    return dict(periods=cases, disturbances=comparison)


def probes(tr, program):
    """Hold each off-sample bit opposite on its pin or use unrelated values on all four inputs."""
    tr.load("coincidence", program.image)
    start = len(tr.records)
    pins, gaps = zip(*firmware.PROBES)
    decision = sum(gaps)
    sample_at = [t-3 for t in accumulate(gaps)]  # last edge of each interval, two raw clocks earlier
    check(min(sample_at) >= 0 and len(set(sample_at)) == len(pins), "ambiguous sample")
    totals = Counter()
    for v in range(512):
        inputs = [((k+v)*87 >> (k % 6)) & 15 for k in range(decision+4)]
        for i, (t, pin) in enumerate(zip(sample_at, pins, strict=True)):
            mask = 1 << pin
            signal = mask if v >> i & 1 else 0
            inputs[t] = inputs[t] & ~mask | signal
            for j in (t-1, t+1):
                inputs[j] = inputs[j] & ~mask | (signal ^ mask)
        # An independent mask expression for the two majorities and three vetoes.
        accept = (v & 13).bit_count() >= 2 and (v & 112).bit_count() >= 2 and (v & 386) == 0
        expected = 32 if accept else 16
        rows = tr.run(inputs)
        check(all(r.oe == r.value == (expected if i == decision else 0) and not r.halted
                  for i, r in enumerate(rows)), ("decision or width", v))
        totals[expected] += 1
    check(totals == {16: 496, 32: 16} and set(tr.records[start::11]) == {3} and
          set(tr.records[start+1::11]) == {0}, "nonserial coverage")
    return dict(cases=512, words=len(program.image["words"]), rom_sha256=program.image["binary_sha256"],
                pins=list(pins), raw_observations=sample_at, marker=decision, period=decision+4,
                accepted=totals[32], rejected=totals[16])


def controls(tr, programs):
    """Change a single off-center tick and one input selector. Preserve both external deadlines."""
    nine_bit = programs["nine"]
    wire = serial(1)+[IDLE]*6
    wire[22] ^= 128
    check(wire[22] == 4 and wire[24] == 132, "first-bit perturbation")
    responses = []
    for name, step, expected in (("original-time", None, 0xa5), ("early-time", 193, 0x3c)):
        tr.load(name, proof.rom(nine_bit, step))
        tr.run([IDLE]*6)
        rows = tr.run(wire)
        check(all(r.value == r.oe == (16 if i >= 172 else 0) for i, r in enumerate(rows)), "changed READY")
        exchange(tr, expected, 0xe7)
        responses.append(expected)
    inputs = [0]*630
    # The four asserted raw levels put bits 3, 4 and 5 in the decision, plus
    # an unrelated high pin 1 at the first sample where the fixture reads pin 0.
    for tick, pin in ((1, 1), (25, 2), (73, 0), (585, 1)):
        inputs[tick] = 1 << pin
    marks = []
    for name, level in (("observe", 16), ("wrong_pin", 32)):
        tr.load(name, observation.rom(programs["coincidence"], name))
        rows = tr.run(inputs)
        check(all(r.value == r.oe == (level if i == 626 else 0) for i, r in enumerate(rows)), "wrong witness")
        marks.append(level)
    return dict(command=1, perturbed=22, center=24, ready=172, replies=responses, raw_code=56,
                marker=626, levels=marks)


def run(out, programs):
    tr = Wire()
    record = dict(nine=nine(tr, programs["nine"]), eight=aligned.batch(tr, "eight", programs["eight"], 4),
                  retries=aligned.cuts(tr, programs["eight"]), faults=aligned.faults(tr, programs["eight"]),
                  timing=timing(tr, programs), probes=probes(tr, programs["coincidence"]),
                  controls=controls(tr, programs))
    record["trace"] = tr.save(out / "choice.hex") if out else tr.summary()
    return record
