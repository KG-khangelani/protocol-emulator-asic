# SPDX-License-Identifier: Apache-2.0
"""Check every lane against a pattern indexed by absolute byte address."""
from __future__ import annotations

from experiments.resident_io.traces import check
from .rtl import IDS


def observe(tr, ui, value, *, enable=False):
    r = tr.edge(ui=ui, enable=enable)
    check((r.value, r.oe) == (value, 255), ("readback", ui, r, value))
    return r


def select(tr, bank):
    r = tr.edge(bank, ui=0xe5)
    check(r.oe == 0 and r.status == 0 and not r.error, ("select bank", bank))
    observe(tr, 0xa5, bank)


def scan(tr, want, enabled):
    check(len(want) == 1024, "incomplete read oracle")
    for n, byte in enumerate(want):
        if not n % 32:
            select(tr, n//32)
        observe(tr, 0x80 | n%32, byte, enable=enabled)


def memory(tr):
    tr.mark("memory")
    seen, patched, reads = set(), 0, 0
    for phase in range(4):
        # Reset wins over the attempted write. The physical macro has
        # old nonzero data from all preceding passes.
        r = tr.edge(0xcd, reset=True, enable=phase % 2, ui=0xc0)
        check((r.status, r.pc, r.count, r.error, r.oe) == (0, 0, 0, 0, 0), "reset failed")
        check(tr.edge(ui=0x67, enable=False).status == IDS[tr.chip.kind], "interface ID")
        observe(tr, 0xa7, IDS[tr.chip.kind])
        for i in (0, 1, 2, 3, 4, 5, 6, 8, 9, 31):
            observe(tr, 0xa0+i, 0)
        image = bytearray(1024)
        scan(tr, image, False)
        reads += 1024
        for word in range(255):
            if not word % 8:
                select(tr, word//8)
            lane = (word+phase) % 4
            base = 4*word
            addr = 0xc0 | (base+lane)%32
            byte = 1+(word*97+phase*31)%255
            r = tr.edge(byte ^ 0x7f, ui=addr, enable=False)
            check(r.count == word and not r.error, "disabled append")
            observe(tr, addr-64, 0)
            r = tr.edge(byte, ui=addr)
            check((r.count, r.error, r.oe) == (word+1, 0, 0), "append")
            image[base+lane] = byte
            seen.add((word, lane))
            for j in range(4):
                observe(tr, 0x80 | (base+j)%32, byte if j == lane else 0, enable=(j+phase) & 1)
            reads += 5
        observe(tr, 0xa8, 255)
        # Arbitrary patches now go backwards across every bank.
        for index in reversed(range(1020)):
            if index == 1019 or index % 32 == 31:
                select(tr, index//32)
            byte = 1+(index*67+phase*119+index//512)%255
            tr.edge(byte, ui=0xc0 | index%32)
            tr.edge(0, ui=0xc0 | index%32, enable=False)
            image[index] = byte
            patched += 1
        scan(tr, image, True)
        scan(tr, image, False)
        reads += 2048
        # A shorter committed image does not destroy the initialized tail.
        for length in (255, 1, 128, 129, 254, 255):
            r = tr.edge(length, ui=0xe0)
            check((r.count, r.status, r.error) == (255, 32, 0), "commit")
            observe(tr, 0xa0, length)
            observe(tr, 0xa5, 0)
            for ui, byte in ((0xe0, 0), (0xe5, 255), (0xc0, 0)):
                r = tr.edge(byte, ui=ui, enable=False)
                check(r.status == 32 and not r.error, "disabled write changed ready")
            observe(tr, 0x80, image[0])
        r = tr.edge(0xa7, ui=0xc0)
        check((r.status, r.count) == (0, 255), "patch did not disarm")
        observe(tr, 0xa0, 255)
        select(tr, 31)
        observe(tr, 0xa0, 0)
        observe(tr, 0x9b, image[1019])
        # Byte addresses 28..31 of bank 31 are a guard, even at count 255.
        r = tr.edge(0x5a, ui=0xdc+phase)
        check((r.error, r.count, r.status) == (1, 255, 0), "guard write accepted")
        observe(tr, 0xa9, 1)
        observe(tr, 0xa5, 0)
        observe(tr, 0x80, 0xa7)
        check(tr.edge(255, ui=0xe0).status == 0, "guard failure did not stick")
    check(len(seen) == 1020 and patched == 4080, "missing byte coverage")
    return dict(first_touch_positions=len(seen), passes=4, reverse_patches=patched,
                scan_and_first_touch_reads=reads, guard_lanes=4, initialized_words=255)


def rejected(tr):
    tr.mark("rejections")
    # After one valid insert every larger length, and length 0, must fail.
    bad = [(0xe0, n) for n in range(256) if n != 1]
    bad += [(0xe5, n) for n in range(32, 256)]
    # Every uninitialized word beyond the first legal append.
    bad += [(0xc0 | ((word%8)*4 + (word%4)), 0x70, word//8) for word in range(2, 256)]
    for item in bad:
        ui, byte = item[:2]
        tr.edge(reset=True)
        tr.edge(0x37, ui=0xc0)
        check(tr.edge(1, ui=0xe0).status == 32, "one word")
        if len(item) == 3:
            select(tr, item[2])
        r = tr.edge(byte, ui=ui)
        check((r.status, r.count, r.error) == (0, 1, 1), ("missed failure", item))
        for control, data in ((0xe5, 1), (0xc0, 0xa5), (0xc4, 0xbc), (0xe0, 1)):
            r = tr.edge(data, ui=control)
            check((r.status, r.count, r.error) == (0, 1, 1), "loader resumed without reset")
        observe(tr, 0xa5, 0)
        observe(tr, 0xa0, 0)
        observe(tr, 0x80, 0x37)
        observe(tr, 0x84, 0)
        tr.edge(0x63, ui=0xe1)
        observe(tr, 0xa1, 0x63)
        for ui, value in ((0x68, 1), (0x69, 1), (0x66, 0)):
            r = tr.edge(ui=ui)
            check((r.oe, r.value, r.status) == (0, 0, value), "error readback")
    tr.edge(reset=True)
    tr.edge(0, ui=0xe5)
    check(tr.edge(1, ui=0xe0).error == 1, "empty image accepted")
    tr.edge(reset=True)
    check(tr.edge(1, ui=0xc4).error == 1, "skipped word zero")
    return dict(invalid_lengths_after_one=255, invalid_banks=224, beyond_next=254,
                empty_commit=1, skipped_first=1, total=len(bad)+2)
