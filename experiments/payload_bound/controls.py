# SPDX-License-Identifier: Apache-2.0
"""Small positive B1 domain and real collisions on its boundary."""
from __future__ import annotations

from hashlib import sha256
from itertools import product

from experiments.resident_io.traces import check
from experiments.timed_rows import assembler, model, rtl
from . import witness as w

SLOTS = (0x96, 0xa5)


def sample(chip):
    """Matching context for the local solver probes, just after an edge."""
    def pack(*parts):
        accum = 0
        for width, val in parts:
            check(type(val) is int and 0 <= val < 1 << width, "noncanonical observation")
            accum = (accum << width) | val
        return accum

    word, valid = chip._current_fetch()
    return dict(s=pack((8, chip.pc), (2, chip.state), (16, chip.wait_left), (8, chip.gpio_value),
                       (8, chip.gpio_oe), (8, chip.scratch)),
                h=pack((8, chip.metastability_stage), (8, chip.sampled_inputs)),
                i=pack((1, valid), (32, word)),
                f=pack((8, chip.tx_payload), (8, chip.tx_payload_alt), (8, chip.program_length),
                       (8, len(chip.program)//4), (32, int.from_bytes(chip.program[:4], "little")),
                       (1, chip.program_ready)),
                r=pack((1, chip.rx_valid), (8, chip.rx_result)))


def source():
    """Specialize to the fixed clock profile. Distinguish either byte by its low bit alone."""
    rows = [f".target {rtl.TARGET}", ".idle 0x84", ".data TX0 0x96", ".data TX1 0xa5",
            "PORT oe=0x70 value=0x40", "listen: UNTIL pin=7 level=0 clocks=512 no=listen",
            "AT pin=7 clocks=24 yes=first1 no=first0"]
    for a in range(2):
        rows.extend([f"first{a}: AT pin=7 clocks=128 no=bad", "AT pin=2 clocks=1 no=bad",
                     f"again{a}: PORT oe=0x70 value=0x50", "UNTIL pin=2 level=0 clocks=81 no=bad",
                     "AT clocks=1"])
        for i in range(7, -1, -1):
            rows.extend([f"SEND out=3 bit={i} slot={a} od=0", "AT clocks=15"])
            if i:
                rows.extend([f"TAKE rx=1 bit={i} commit=0", "AT clocks=15"])
            else:
                rows.append(f"TAKE rx=1 bit=0 commit=1 pin=1 yes=turn{a}1 no=turn{a}0")
        rows.append(f"check{a}: AT pin=2 clocks=30 yes=again{a} no=bad")
        for b in range(2):
            rows.extend([f"turn{a}{b}: LITERAL value=0", "AT clocks=14", "PORT oe=0x70 value=0x50",
                         f"AT pin=1 clocks=16 yes=return{b} no=check{a}"])
    for b in range(2):
        rows.extend([f"return{b}: AT clocks=31", "PORT oe=0x70 value=0x60",
                     "PORT oe=0x70 value=0x40", "AT clocks=15", "PIN out=6 mode=low", "AT clocks=15"])
        for i in range(8):
            rows.extend([f"SEND out=6 bit={i} slot={b} od=0", "AT clocks=15"])
        rows.extend(["PIN out=6 mode=high", "AT clocks=15 to=listen"])
    return "\n".join([*rows, "bad: PORT oe=0x70 value=0x70", "HALT", ""])


def required(a, b, accept, count):
    """One independent (value, OE) pair for every raw output tick of this profile."""
    shift = 0 if accept else w.SECOND-w.L
    done, start = w.T+20+shift, w.U+shift
    check(count == start+10*w.P+8, "missing stop or idle interval")
    values = bytearray([0x40])*count
    oe = bytearray([0x70])*count
    values[w.C+4:done] = bytes([0x50])*(done-w.C-4)
    values[done] = 0x60
    for pos in ([w.L] if accept else [w.L, w.SECOND]):
        for j, bit in enumerate(w.reply(a)):
            values[pos+4+j] |= 8*bit
            oe[pos+4+j] |= 8
    for j, bit in enumerate(w.returning(b if accept else 0x96)):
        values[start+j] = 64*bit
    return bytes(values), bytes(oe)


def simulate(tr, image, a, b, accept):
    key = f"{a:02x}-{b:02x}-"+("ack" if accept else "retry")
    tr.load(key, image)
    raw = w.timelines(a, b, accept)
    before = tr.run(raw[:w.CUT])
    pair = [sample(tr.chip)]
    before.append(tr.edge(raw[w.CUT]))
    pair.append(sample(tr.chip))
    turn = before[-1]
    check((before[-2].oe, turn.value, turn.oe, turn.status >> 6) == (0x78, 0x50, 0x70, 0) and
          tr.chip.scratch == tr.chip.wait_left == 0 and turn.rx == b and turn.valid,
          "wrong release or unseen RX")
    rows = before+tr.run(raw[w.CUT+1:])
    done = w.T+20+(0 if accept else w.SECOND-w.L)
    sent = b if accept else 0x96
    check((rows[done].rx, rows[done].valid) == (sent, 1), "lost the accepted request")
    values = bytes(r.value for r in rows)
    oe = bytes(r.oe for r in rows)
    observed = values, oe
    check(observed == required(SLOTS[a & 1], SLOTS[b & 1], accept, len(raw)),
          "wrong two-choice behavior")
    exact, direction = required(a, b, accept, len(raw))
    check(oe == direction, "ownership error")
    first = next((i for i, (v, t) in enumerate(zip(values, exact, strict=True)) if v != t), None)
    marker = w.L if accept else w.SECOND
    spi = w.sample_spi(bytes(v >> 3 & 1 for v in values[marker+4:marker+260]))
    uart = w.sample_uart(bytes(v >> 6 & 1 for v in values[done+17:done+177]))
    pins = bytes(d for p in zip(values[w.CUT:], oe[w.CUT:], strict=True) for d in p)
    return (dict(name=key, pc=turn.pc, first_mismatch=first, turn_rx=turn.rx, done_rx=sent,
                 spi=spi, uart=uart, suffix_sha256=sha256(pins).hexdigest()), pins, pair)


def local(tr, name, b):
    """Three differences which can affect future pins away from the cut."""
    starts = [".target "+rtl.TARGET, ".idle 0x84", f".data TX0 {b if name == 'DROP_TX' else 0}",
              "PORT oe=0x70 value=0x40"]
    if name == "DROP_LEFT":
        body = ["AT pin=1 clocks=2 yes=waitrow", "AT clocks=1", "waitrow: AT clocks=3",
                "PORT oe=0x70 value=0x50"]
        tick = 5
    elif name == "DROP_SCRATCH":
        body = ["AT clocks=1", "TAKE rx=1 bit=0 commit=0", "REPEAT count=1 yes=flag no=other",
                "flag: PORT oe=0x70 value=0x50 to=stop", "other: PORT oe=0x70 value=0x60"]
        tick = 3
    else:
        check(name == "DROP_TX", "unexpected control")
        body = ["SEND out=3 bit=0 slot=0 od=0"]
        tick = 1
    image = assembler.assemble("\n".join([*starts, *body, "stop: HALT", ""]))
    tr.load(name+str(b), image)
    raw = w.IDLE | (0 if name == "DROP_TX" else 2*b)
    tr.run([raw]+[w.IDLE]*(tick-1))
    before = sample(tr.chip)
    tr.edge(w.IDLE)
    after = sample(tr.chip)
    next_tick = tr.edge(w.IDLE)
    return [before, after], [next_tick.value, next_tick.oe]


def raw_controls(tr):
    """Patch a loaded first word by the public pins. Never execute a patched row as valid firmware."""
    image = assembler.assemble(f".target {rtl.TARGET}\n.idle 0x84\nTAKE rx=7 bit=0 commit=1\nHALT\n")
    cases = {}
    word = int(image["words"][0], 16)
    for kind, addr, byte in (("reserved_take", 0, (word & 255) | 1),
                             ("unused_guard", 3, 255), ("guard", 2, 255)):
        tr.load(kind, image)
        tr.edge(byte, ui=0xc0+addr)
        tr.edge(2, ui=0xe0)
        tr.edge(w.IDLE, enable=False)
        tr.edge(w.IDLE, enable=False)
        observed = [tr.edge(w.IDLE) for _ in range(3)]
        states = [row.status >> 6 for row in observed]
        pcs = [row.pc for row in observed]
        check(all(not row.oe for row in observed), "fault drove the interface")
        if kind == "guard":
            check(states == [0, 3, 3] and pcs == [255]*3 and observed[0].valid, "guard executed")
        elif kind == "unused_guard":
            check(states == [0, 2, 2] and pcs == [1]*3 and observed[0].valid, "wrong branch")
        else:
            check(states == [3]*3 and pcs == [0]*3 and not observed[0].valid, "reserved TAKE executed")
        cases[kind] = dict(states=states, pc=pcs, operand_byte=byte, lane=addr)
    return cases


def vectors(out=None):
    tr = model.Trace()
    image = assembler.assemble(source())
    runs, pcs, base_pins, states = [], set(), {}, {}
    for a, b, decision in product(SLOTS, SLOTS, (True, False)):
        row, base_pins[a, b, decision], states[a, b, decision] = simulate(tr, image, a, b, decision)
        check(row["first_mismatch"] is None, "restricted profile failed")
        runs.append(row)
        pcs.add(row["pc"])
    check(len(pcs) == 4, "lost distinction at release")
    for tag, a, b, decision in (("same_b", 0x94, 0xa5, False), ("same_a", 0x96, 0xa7, True)):
        ref, before, states[a, b, decision] = simulate(tr, image, a, b, decision)
        base = next(r for r in runs if r["name"] == "96-a5-"+("ack" if decision else "retry"))
        after = base_pins[0x96, 0xa5, decision]
        check(before == after and base["pc"] == ref["pc"] and ref["first_mismatch"] is not None,
              "alias control did not collide")
        if tag == "same_b":
            check(ref["first_mismatch"] < w.CUT and ref["spi"] == 0x96 != a, "wrong retry alias")
        else:
            check(ref["first_mismatch"] == w.U+32 and ref["done_rx"] == b != ref["uart"] == 0xa5,
                  "wrong returned alias")
        runs.append(ref)
    rejected = raw_controls(tr)
    probes = {"COUNT_RX": [states[0x96, 0xa5, True], states[0x96, 0xa7, True]],
              "DROP_PC": [states[0x96, 0xa5, True], states[0xa5, 0xa5, True]]}
    differences = {}
    for name in ("DROP_LEFT", "DROP_SCRATCH", "DROP_TX"):
        pairs, values = zip(*(local(tr, name, b) for b in range(2)))
        check(values[0] != values[1], "missing public distinction")
        probes[name], differences[name] = list(pairs), list(values)
    if out:
        (out / "limited.asm").write_bytes(source().encode())
    trace = tr.save(out / "pairs.hex") if out else tr.summary()
    return dict(trace=trace, binary_sha256=image["binary_sha256"], words=len(image["words"]),
                exact_profiles=8, release_pcs=sorted(pcs), cases=runs, raw_controls=rejected,
                probes=probes, differences=differences)
