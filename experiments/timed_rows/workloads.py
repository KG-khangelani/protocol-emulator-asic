# SPDX-License-Identifier: Apache-2.0
"""B1 public loader and execution checks. Only top-level pin observations enter the record."""
from __future__ import annotations

from experiments.dense_store import memory
from experiments.dense_store.workloads import commit, patch_word
from experiments.resident_io.traces import check
from experiments.timed_choice.assembler import bind
from . import assembler, model, rtl


def image(*lines, idle=0, tx0=0x96, tx1=0x69):
    header = [f".target {rtl.TARGET}", f".idle {idle}", f".data TX0 {tx0}", f".data TX1 {tx1}"]
    return assembler.assemble("\n".join([*header, *lines])+"\n")


def staircase(tr):
    # Exercise every legal location, including word-zero bypass after
    # another word was placed on the SRAM output by a loader read.
    program = image(*(f"PORT oe=255 value={i+1}" for i in range(254)), "HALT")
    tr.load("walk", program, compact=False)
    memory.observe(tr, 0x9c, 8)
    for pc in range(255):
        r = tr.edge()
        target = min(pc+1, 254)
        check((r.pc, r.value, r.oe, r.status >> 6) == (target, target, 255, 2 if pc == 254 else 0),
              ("fetch", pc, r))
        if pc in (0, 126, 127, 128, 253, 254):
            check(tr.edge(enable=False) == tr.edge(enable=False) == r, "disabled walk")
    check(tr.edge() == r, "sticky halt")
    # Word 0 jumps above 127, then repeatedly to itself or into the guard.
    bad = {"invalid_at": 0x0400, "pin_mode": 0x1903, "pin_unused": 0x1911, "take_bit": 0x1b01,
           "halt_operand": 0x1e01, "port_selector": 0x3f00}
    for name, raw in bad.items():
        tr.mark(name)
        patch_word(tr, 0, 0xfefe1f55)
        patch_word(tr, 254, raw)
        commit(tr, 255)
        a, b = tr.edge(), tr.edge()
        check((a.pc, a.value, a.oe) == (254, 84, 254) and (b.pc, b.value, b.oe, b.status >> 6) == (254, 0, 0, 3)
              and tr.edge() == b and b.valid == 0, "reserved code")
    for name, length, raw in (("short", 254, 0xfefe1f55), ("guard", 255, 0xffff1f55)):
        tr.mark(name)
        patch_word(tr, 0, raw)
        commit(tr, length)
        a, b = tr.edge(), tr.edge()
        check(a.pc == b.pc == length and b.status >> 6 == 3 and b.oe == 0 and tr.edge() == b, "bad address")
    tr.mark("delayed-guard")
    patch_word(tr, 0, 0xfefe0000)
    patch_word(tr, 254, 0xffff0002)
    commit(tr, 255)
    track = [(r.pc, r.status >> 6) for r in tr.run([0]*4)]
    check(track == [(254, 0), (254, 1), (254, 1), (255, 0)] and tr.edge().status == 255, "late guard")
    return dict(words=255, binary_sha256=program["binary_sha256"], first_invalid=[254, 255], bad_codes=bad)


def long_wait(tr):
    p = image("AT pin=0 clocks=65536 no=3", "MARK mask=32", "HALT", "MARK mask=16", "HALT")
    tr.load("long-wait", p)
    for i in range(65535):
        if i in (0, 1, 32766, 65534):
            check(tr.edge(enable=False).pc == 0, "pause moved PC")
        r = tr.edge()
        check(r.status == 96 and r.oe == 0, ("early expiry", i))
    # Freeze one edge before expiry. The latest two raw values advance through the synchronizer.
    for _ in range(2):
        check(tr.edge(1, enable=False).status == 96, "expiry during pause")
    check(tr.edge(0).pc == 1 and tr.edge().value == 32 and tr.edge().status == 162, "lost final sample")
    restart = image("MARK mask=64", "AT clocks=2", "HALT")
    for reset in (False, True):
        tr.load("cancel"+str(int(reset)), restart)
        check(tr.edge().oe == 64 and tr.edge().status == 97, "short wait")
        r = tr.edge(reset=reset, ui=0 if reset else 0x67+64)
        if reset:
            check(r.status == r.oe == r.count == 0, "reset priority")
        else:
            check((r.status, r.value, r.pc) == (32, rtl.ID, 0) and tr.edge().oe == 64, "loader priority")
    return dict(clocks=65536, disabled=6, resumed_target=1, cancelled_by=["read", "reset"])


def contacts(tr):
    for name in ("event", "dwell"):
        for level in (0, 1):
            for end in range(4):
                p = image(f"WATCH pin=0 level={level} veto=1 block=1 mode={name} clocks=16 yes=1 no=2",
                          "MARK mask=32 to=3", "MARK mask=16", "HALT",
                          idle=level if name == "dwell" else 1-level)
                tr.load(f"{name}-{level}-{end}", p)
                hold = p["idle_inputs"]
                for _ in range(13):
                    check(tr.edge(hold).status == 96, "early watch")
                check(tr.edge(end).status == tr.edge(0).status == 96, "off-by-one input")
                good = bool((end & 1) == level and not (end & 2))
                check(tr.edge().pc == (1 if good else 2) and tr.edge().oe == (32 if good else 16),
                      "last-clock precedence")
    return dict(final_contacts=16, simultaneous_event_and_veto=4)


def sending(tr):
    counts = 0
    for slot in (0, 1):
        for od in (0, 1):
            commands = [f"SEND out={pin} bit={bit} slot={slot} od={od}" for pin in range(8) for bit in range(8)]
            p = image(*commands, "HALT")
            tr.load(f"send-{slot}-{od}", p)
            value, oe = 0, 0
            for i in range(64):
                pin, bit = divmod(i, 8)
                high = ((0x96, 0x69)[slot] >> bit) & 1
                value = (value & ~(1 << pin)) | ((high & (1-od)) << pin)
                oe = (oe & ~(1 << pin)) | ((1-od*high) << pin)
                r = tr.edge()
                check((r.value, r.oe) == (value, oe), "SEND or release")
                counts += 1
            check(tr.edge().status >> 6 == 2, "terminal drive")
    return dict(samples=counts, slots=2, pins=8, indices=8, open_drain=True)


def capture(tr):
    p = image("LITERAL value=255", *(f"TAKE rx={i} bit={7-i} commit={int(i == 7)}" for i in range(8)),
              "REPEAT count=1 yes=0 no=10", "LITERAL value=0", "loop: REPEAT count=256 no=loop",
              "PIN out=1 mode=low", "PIN out=1 mode=high", "PIN out=1 mode=release", "HALT", idle=0)
    tr.load("rx-then-repeat", p)
    # Index zero reads the second idle flush. Indices 1..7 come from consecutive raw bytes.
    for t in range(8):
        check(tr.edge(0xaa).valid == 0, "premature receive")
    check(tr.edge(enable=False).valid == 0, "paused capture")
    # The pause moves the final source by one raw sample, without consuming the row.
    r = tr.edge()
    check((r.rx, r.valid, r.pc) == (0x55, 1, 9), "capture commit")
    check(tr.edge().pc == 10 and tr.edge().pc == 11, "scratch sharing")
    for i in range(256):
        r = tr.edge()
        check(r.pc == (12 if i == 255 else 11) and r.rx == 0x55 and r.valid == 1, "counter altered RX")
    check([(r.value, r.oe) for r in tr.run([0]*3)] == [(0, 2), (2, 2), (0, 0)], "PIN levels")
    check(tr.edge().status >> 6 == 2, "counter halt")
    return dict(rx=85, repeats=256, paused_before_commit=True)


def vectors(out=None):
    tr = model.Trace()
    scan = bind(memory.memory, IDS={"full": rtl.ID})(tr)
    result = dict(loader=scan, rejects=memory.rejected(tr), addresses=staircase(tr), timer=long_wait(tr),
                  watch=contacts(tr), tx=sending(tr), rx=capture(tr))
    result["trace"] = tr.save(out / "rows.hex") if out else tr.summary()
    return result
