# SPDX-License-Identifier: Apache-2.0
"""Black-box requirements inherited from E0091, plus explicit data-hold controls."""
from __future__ import annotations

import hashlib

from experiments.resident_io.compare import TX, RX, requests, score
from experiments.resident_io.build import spi as split_phase
from experiments.resident_io.events import detector_input, response
from experiments.resident_io.spi import FRESH, NORMAL, check_transfer, frame, registers, select
from experiments.resident_io.traces import Trace, check, check_pulses
from tools.assembler import SCHEMA, TARGET
from .programs import uart


def comparison(t, spi):
    """Reuse precisely the same requester and aperture as for seven and nine ops."""
    t.load("matched", spi, TX)
    windows, obs = {}, []
    for name, widths, stimulus in requests():
        t.edge(TX, ui=0xe1)
        t.edge(4, enable=False)
        t.edge(4, enable=False)
        t.run([4]*5)
        lo = len(obs)
        obs.extend(t.run(stimulus))
        windows[name] = (lo, len(obs), widths)
        obs.extend([t.edge(stimulus[-1], ui=selector) for selector in (0x62, 0x63)])
    summary, verdicts = score(obs, windows)
    check(len(verdicts) == 331 and summary["aborts_passed"] == 252 and
          summary["stalls_passed"] == 16 and summary["fixed_ticks_delivered"] == [15, 16] and
          summary["worst_abort_ticks"] == 6 and summary["worst_stall_ticks"] == 22 and
          summary["fixed_outcomes"] == {"delivered": 2, "stall": 60} and summary["uneven"] == "stall",
          ("unexpected envelope", summary))
    raw = bytes(v for row in obs for v in row)
    return dict(summary, cases=len(windows), sampled_sha256=hashlib.sha256(raw).hexdigest())


def late_data(t, spi, name):
    """Hold the complement for the first eight clocks of every bit."""
    select(t, spi, name, TX)
    wire = frame(0xa5)
    for i in range(8):
        for k in range(32*i, 32*i+8):
            wire[k] ^= 2
    check_transfer(t.run(wire), TX, NORMAL)
    check(t.edge(4, ui=0x63).status == 1, "missing raw commit")
    return t.edge(4, ui=0x62).status


def transfers(t, spi):
    result = comparison(t, spi)
    for i, widths in enumerate((NORMAL, FRESH, (16, 15)*8, (15,)*16)):
        for tx in (0, 0xff, 0xc3, 0x96):
            select(t, spi, f"transfer-{i}-{tx}", tx)
            check_transfer(t.run(frame(tx ^ 0xff, widths)), tx, widths)
            registers(t, tx ^ 0xff, tx)
    # Consecutive interrupted prefixes, alternating data and parked SCK.
    select(t, spi, "long", 0x5a)
    for i in range(300):
        cut = 5 + (101*i) % 244
        widths = NORMAL if i % 2 else FRESH
        wire = frame(i & 255, widths)
        check_transfer(t.run(wire[:cut]), 0x5a, widths, prefix=True)
        rows = t.run([wire[cut-1] | 4]*4 + [4]*4)
        check(all(not r.halted and not (r.value & 48) for r in rows) and
              all(r.oe == 48 for r in rows[5:]), ("missed abort", i))
    check_transfer(t.run(frame(0xd2, FRESH)), 0x5a, FRESH)
    registers(t, 0xd2, 0x5a)
    # A partial exchange can commit a byte long before completion.
    select(t, spi, "partial", TX)
    wire = frame(RX)
    t.run(wire[:230])
    valid = t.edge(wire[229] | 4, ui=0x63)
    raw = t.edge(wire[229] | 4, ui=0x62)
    check((valid.status, raw.status) == (1, RX) and not raw.halted and not (raw.value & 48),
          "missing early result control")
    t.run([wire[229] | 4]*2 + [4]*4)
    check_transfer(t.run(frame(0x25)), TX, NORMAL)
    registers(t, 0x25, TX)
    select(t, spi, "held", TX)
    t.run(wire[:256])
    held = t.run([0]*110)
    stop = next(i+1 for i, r in enumerate(held) if r.halted)
    check(stop == 88 and all(r.value == 32 and r.oe == 48 for r in held[stop-1:]), "deselect")
    observed = late_data(t, spi, "late")
    check(observed == 0x5a, "late-data witness no longer reproduced")
    return dict(matched=result, final_deselect_ticks=stop, interrupted_before_success=300,
                premature_raw_rx=raw.status, late_mosi=dict(expected=0xa5, received=observed))


def events(t, detector, feed):
    t.load("detector", detector)
    cases = [(i*24, 1+i % 5, (6, 14, None)[i % 3]) for i in range(300)]
    check_pulses(t.run(detector_input(7200, cases)),
                 [p for start, _, ack in cases for p in response(start, ack)])
    for gap in (13, 14, 15):
        t.load(f"boundary-{gap}", detector)
        pins = detector_input(60, [(0, 5, 6), (gap, 1, 6)])
        check_pulses(t.run(pins), response(0) + (response(gap) if gap == 15 else []),
                     halt=17 if gap == 14 else None)
    t.load("held", detector)
    check_pulses(t.run(detector_input(65640, [(0, 65600, 6), (65602, 1, 6)])),
                 response(0) + response(65602))
    t.load("feed", feed)
    stream = bytearray(7200)
    pulses = []
    for i in range(300):
        start = i*24
        stream[start] = 1
        if i % 3 == 0:
            stream[start+1] = 4
            stream[start+6] = 8
            pulses.append((start+4, 1, 16))
        elif i % 3 == 1:
            stream[start+6] = 8
            pulses.append((start+9, 2, 32))
        else:
            pulses.append((start+12, 4, 64))
    check_pulses(t.run(stream), pulses)
    return dict(detector=300, feed=300, held=65600, first_accepted_gap=15)


def serial(t, program):
    t.load("two", program)
    pairs = [(0, 0xff), (0xff, 0), (0x96, 0x3c), (0xa5, 0x69)]
    for a, b in pairs:
        for value, command in ((a, 0xe1), (b, 0xe4)):
            check(t.edge(value, ui=command).oe == 0, "host contention")
        for _ in range(2):
            t.edge(2, enable=False)
        bits = [1]
        for value in (a, b):
            bits += [0] + [(value >> i) & 1 for i in range(8)] + [1]
        rows = t.run([2]*(434*len(bits)+2))
        check(all(not r.halted and r.oe == 1 and r.value == bits[i//434]
                  for i, r in enumerate(rows[:-2])), "8N1 waveform")
        check(rows[-1].halted and rows[-1].oe == 0, "UART release")
    controls = {}
    for before in (True, False):
        name = "before" if before else "after"
        t.load(name, uart(original=before).image)
        signal = [2]*9120
        signal[30] = 0
        rows = t.run(signal)
        flag = next((i for i, r in enumerate(rows) if r.oe & 16), None)
        stop = next(i for i, r in enumerate(rows) if r.halted)
        check(stop == 8715 and flag == (None if before else 33), "idle-line glitch")
        check(before or all(r.oe & r.value & 16 for r in rows[flag:]), "lost marker")
        controls[name] = dict(halt_tick=stop, first_error_tick=flag)
    return dict(pairs=len(pairs), normal_halt_tick=9115, glitch_at=30, controls=controls)


def model(out, images):
    traces = {}
    controls = {}
    for name, operation in (("spi", lambda t: transfers(t, images["spi"])),
                            ("events", lambda t: events(t, images["detector"], images["feed"])),
                            ("uart", lambda t: serial(t, images["uart"]))):
        t = Trace()
        controls[name] = operation(t)
        traces[name] = t.summary()
        t.write(out / f"{name}.hex")
    boot = Trace()
    boot.load("spi", images["spi"])
    boot.write(out / "pairs.hex")
    traces["pairs"] = boot.summary()
    split = Trace()
    received = late_data(split, split_phase().image, "later-sample")
    check(received == 0xa5, "split-phase sample changed")
    controls["late_split_phase"] = received
    split.write(out / "split.hex")
    traces["split"] = split.summary()
    reject = Trace()
    # Valid encodings from excluded classes and a reserved burst with
    # period zero. Their load and readback are independent of execution.
    words = (0x40000002, 0x61000001, 0xa0600040, 0xa0480000, 0xa0500000, 0xa0600000)
    for word in words:
        part = Trace()
        binary = word.to_bytes(4, "little")
        image = dict(schema=SCHEMA, target=TARGET, interface_id=0x22, idle_inputs=0,
                     words=[f"{word:08x}"], binary_sha256=hashlib.sha256(binary).hexdigest(),
                     payloads={"TX0": 0xaa, "TX1": 0x55})
        part.load("word", image)
        reject.offsets[f"{word:08x}"] = len(reject.records)//6
        reject.records.extend(part.records)
        reject.records.extend(bytes((3, 0, 0, 0xe0, 0, 0))*4)
    reject.write(out / "reject.hex")
    traces["reject"] = reject.summary()
    return dict(traces=traces, controls=controls)
