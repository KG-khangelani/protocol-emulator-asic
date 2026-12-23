# SPDX-License-Identifier: Apache-2.0
"""Independent required pin waveforms for one legal subset, no controller simulation."""
from __future__ import annotations

from hashlib import sha256
from itertools import product

from experiments.resident_io.traces import check

P = 16
S = 16
C = S + 9*P + P//2
L = C + 12
F = L + 16*P
CUT = F + 4
H = F + P
T = H + P
D = T + 16
SECOND = D + 8
U = T + 21 + P
IDLE = 0x84


def serial(a):
    """Raw input through the tick preceding first selection."""
    bits = [0] + [(a >> j) & 1 for j in range(8)] + [1]
    return (bytes([IDLE])*S + bytes(4 + 128*level for level in bits for _ in range(P))
            + bytes([IDLE])*(L-S-10*P))


def clock(bit):
    """Drive MOSI only at high age two. Keep data input 7 high."""
    return b"\x80"*P + b"\x81\x81" + bytes([129 + 2*bit]) + b"\x81"*(P-3)


def spi(b):
    """Eight selected data clocks, up to but excluding the turnaround."""
    return b"".join(clock((b >> i) & 1) for i in range(7, -1, -1))


def continuation(accept):
    """Both input tails are independent of the two bytes in the prefix."""
    tail = clock(int(accept))[CUT-F+1:] + b"\x80"*16
    if not accept:
        tail += bytes([IDLE])*8 + spi(0x96) + clock(1) + b"\x80"*16
    return tail + bytes([IDLE])*(21+11*P+8-16)


def reply(a):
    """Required MISO levels from the retried drive to the next release."""
    return bytes(int(c) for c in f"{a:08b}" for _ in range(2*P))


def returning(b):
    """Required UART TX from the accepted start through the entire stop."""
    symbol = (1 << 9) | (b << 1)
    return bytes((symbol >> (j//P)) & 1 for j in range(10*P))


def uart(word):
    check(len(word) == L and word[:S] == bytes([IDLE])*S and word[S] == 4 and
          all(u in (4, IDLE) for u in word), "bad UART or idle inputs")
    bits = [word[i] >> 7 for i in range(S+8, L, 16)]
    check(len(bits) == 10 and bits[0] == 0 and bits[-1] == 1, "bad UART centers")
    return int("".join(map(str, reversed(bits[1:9]))), 2)


def edges(raw, start):
    """Decode a complete request by finding all physical rises and falls."""
    pos = start
    while pos < len(raw) and not (raw[pos] & 4):
        check(raw[pos] in range(128, 132), "unavailable input")
        pos += 1
    ends = [i for i in range(start+1, pos) if (raw[i] ^ raw[i-1]) & 1]
    check(len(ends) == 18 and ends == list(range(start+16, pos, 16)) and
          pos == start+304 and raw[start] == 128, "changed selection or clock schedule")
    rises = ends[::2]
    bits = [raw[i+2] >> 1 & 1 for i in rises]
    return int("".join(map(str, bits[:8])), 2), bits[8], pos


def timelines(a, b, accept):
    return serial(a) + spi(b) + b"\x80"*5 + continuation(accept)


def verify_tails(first, second):
    check(first[:CUT+1] == second[:CUT+1] and first[F:CUT+1] == b"\x80"*5,
          "two histories before decision")
    check([i for i in range(D) if first[i] != second[i]] == [H+2] and
          first[H+2] ^ second[H+2] == 2, "wrong decision or early side channel")
    b, ack, end = edges(first, L)
    check((ack, end) == (1, D) and edges(second, L) == (b, 0, D), "unmatched attempts")
    check(first[D:] == bytes([IDLE])*(U+10*P+8-D), "incorrect accepted tail")
    check(second[D:SECOND] == bytes([IDLE])*8 and
          edges(second, SECOND) == (0x96, 1, SECOND+304) and
          second[SECOND+304:] == first[D:], "incorrect retry tail")
    return b


def sample_spi(levels):
    # Inspect the held MISO at each raw rising edge. Drive starts at L'+4.
    check(len(levels) == 256 and all(v <= 1 for v in levels), "invalid retry data")
    return sum(levels[t-SECOND-4] << (7-k) for k, t in
               enumerate(range(SECOND+16, SECOND+256, 32)))


def sample_uart(levels):
    check(len(levels) == 160 and levels[:16] == bytes(16) and levels[-16:] == bytes([1])*16,
          "invalid returned frame")
    return sum(levels[24+16*k] << k for k in range(8))


def count(words=255, *, directed=True):
    """Capacity of the hidden key. Requiring two drive rows tightens the loose bound."""
    check(type(words) is int and words >= 2 and type(directed) is bool, "word count")
    return 256*(words - (2 if directed else 0))


def certify():
    check((S, C, L, F, CUT, H, T, D, SECOND, U) == (16, 168, 180, 436, 440, 452, 468, 484, 492, 505),
          "wrong reference points")
    values = range(256)
    left = [serial(v) for v in values]
    right = [spi(v)+b"\x80"*5 for v in values]
    seen_left = [uart(row) for row in left]
    seen_right = [verify_tails(timelines(0, v, True), timelines(0, v, False)) for v in values]
    spi_required = [reply(v) for v in values]
    uart_required = [returning(v) for v in values]
    first = [sample_spi(levels) for levels in spi_required]
    second = [sample_uart(levels) for levels in uart_required]
    check(all(row == list(values) for row in (seen_left, seen_right, first, second)),
          "incorrect symbol or response")
    prefixes, answers = bytearray(65536), bytearray(65536)
    input_hash, output_hash = sha256(), sha256()
    alias = set()
    for a, b in product(values, repeat=2):
        # No digest in the uniqueness test. Visit both decoded byte pairs directly.
        prefix = 256*seen_left[a]+seen_right[b]
        outcome = 256*first[a]+second[b]
        check(not prefixes[prefix] and not answers[outcome], "lost pair")
        prefixes[prefix] = answers[outcome] = 1
        input_hash.update(left[a]+right[b])
        output_hash.update(spi_required[a]+uart_required[b])
        alias.add((a % 255, b))
    check(all(prefixes) and all(answers), "incomplete coverage")
    controls = dict(only_ack=len(set(second)), only_retry=len(set(first)),
                    seven_return_bits=len(set(first))*len({b & 127 for b in second}),
                    pc_modulo_255=len(alias), extra_address_loose=count(256, directed=False),
                    previous_output_values=sorted({0x50 | ((a & 1) << 3) for a in values}))
    check(controls == dict(only_ack=256, only_retry=256, seven_return_bits=32768,
                           pc_modulo_255=65280, extra_address_loose=65536, previous_output_values=[80, 88]),
          "failed sensitivity control")
    signatures = len(answers)
    loose, directed = count(directed=False), count()
    check(directed < loose < signatures and count(257) < signatures == count(258),
          "lost B1 separation")
    return dict(prefix_edges=CUT+1, first_selection=L, eighth_fall=F, release=CUT,
                input_history=[128, 128], release_outputs=dict(value=0x50, oe=0x70),
                decide=H+2, deselect=D, next_select=SECOND, accepted_uart_start=U,
                prefixes=sum(prefixes), required_signatures=sum(answers),
                prefix_sha256=input_hash.hexdigest(), required_sha256=output_hash.hexdigest(),
                tails={name: dict(edges=len(s), sha256=sha256(s).hexdigest())
                       for name, s in (("ack", continuation(True)), ("retry", continuation(False)))},
                loose=dict(keys=loose, deficit=signatures-loose),
                two_drives_distinct=dict(keys=directed, deficit=signatures-directed, minimum_words=258),
                controls=controls)
