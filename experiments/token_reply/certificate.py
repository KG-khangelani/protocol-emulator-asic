# SPDX-License-Identifier: Apache-2.0
"""Finite check of the exact endpoint matcher language and its timing bounds."""
from __future__ import annotations

from collections import Counter
from fractions import Fraction as Q
import hashlib
import math

from experiments.resident_io.traces import check
from experiments.token_stream.peer import encode, field
from tools.assembler import program_bytes
from .firmware import compile_endpoint

# Individual ideal cells may vary within this interval. The quantizer
# samples cumulative edges, with arbitrary initial phase in [0,1).
MIN, MAX = Q(98, 3), Q(34)
IN = "10010110"  # LSB first, including complement.
NAK = "01011010"


def unpack(image):
    """Expand the two fixed, non-nested control loops. Preserve branch destinations."""
    words = [int(w, 16) for w in image["words"]]
    check(hashlib.sha256(program_bytes(image)).hexdigest() == image["binary_sha256"], "binary hash")
    check(len(words) <= 128 and words[0] == 0xc500ffff, "armed wait")
    split = words.index(0x80000000) + 1
    drain = split - 4
    check(words[drain:split] == [0xcd00ffff + (drain << 16), 0xc90000f5,
                                 0xcd000000 + (drain << 16), 0x80000000], "drain")
    check(words[-3:] == [0x00030000, 0xc9000000 + (drain << 16), 0x80000000], "release")
    check(words[2] == 0x66000003 and words[split] == 0x64000003, "unexpected loops")
    rx = words[1:2] + [None] + words[3:9]*3 + words[9:drain]
    tx = [None] + words[split+1:split+5]*3 + words[split+5:-3]
    return rx, tx, drain, split


def verify_image(image, expected):
    """Read raw words. Check every sample and the complete set of pin transitions."""
    rx, tx, drain, split = unpack(image)
    t, slots, anchor = 1, [], None
    margin = 1000
    for word in rx:
        if word is None:
            t += 1
        elif word >> 16 == 0x4000:
            t += 1 + (word & 65535)
        else:
            pin, bit = (word >> 27) & 7, (word >> 26) & 1
            timeout, target = word & 65535, (word >> 16) & 255
            check(word >> 30 == 3 and (word >> 24) & 3 == 1, "unexpected match opcode")
            if timeout == 30:
                check((pin, bit, target, len(slots), t) == (0, 1, drain, 30, 485), "relock")
                check(t <= math.floor(15*MIN) and t+timeout >= math.ceil(15*MAX), "uncovered edge")
                anchor, t = 15, 1
                continue
            index = len(slots)//2
            check(index < len(expected) and pin == len(slots) % 2, "wrong pin or index")
            n = index - (anchor or 0)
            margin = min(margin, t - math.ceil(n*MAX), math.floor((n+1)*MIN) - 1 - t)
            check(margin >= 0, "cell window")
            if timeout:
                # Last J observation is also the beginning of the quiet guard.
                check((pin, bit, target, index, timeout) == (1, 0, split, len(expected)-1, 112),
                      "reply condition")
                bit = 1
            else:
                check(target == drain, "unsafe rejection edge")
            check((expected[index] >> pin) & 1 == bit, "wrong line symbol")
            slots.append((pin, bit))
            t += timeout + 1
    check(anchor == 15 and len(slots) == 2*len(expected) and rx[-1] & 65535 == 112,
          "incomplete matcher")
    # t is the issue time of the first reply instruction from relock.
    # Two input synchronization ticks and one LOOP instruction precede K.
    n = len(expected) - 1 - anchor
    earliest = t + 3 - math.ceil(n*MAX)
    latest = t + 3 - math.floor(n*MIN)
    check(earliest >= 2*MAX and latest <= Q(13, 2)*MIN, "turnaround")
    nak = encode("", pid=NAK)[0]
    elapsed, events = 0, []
    for word in tx[1:]:
        if word >> 16 == 0x4000:
            elapsed += 1 + (word & 65535)
        else:
            check(word >> 8 == 0x303 and word & 255 in (0, 1, 2), "unsafe drive")
            events.append((elapsed, word & 255))
            elapsed += 1
    edges = [(i, v) for i, v in enumerate(nak) if not i or v != nak[i-1]]
    check([v for _, v in events] == [v for _, v in edges], "wrong response")
    error = max([abs(3*t-100*i) for (t, _), (i, _) in zip(events, edges)]
                + [abs(3*elapsed-100*len(nak))])
    check(error <= 3 and elapsed == 633, "reply phase")
    return margin, earliest, latest, error


def certify(images):
    """Injectivity plus the checker covers the Cartesian product without simulating it."""
    from .proof import REPRESENTATIVES, concrete, specialize
    templates = {n: concrete(value) for n, value in REPRESENTATIVES.items()}
    h = hashlib.sha256()
    images_seen, words, timing = set(), Counter(), set()
    for payload, image in enumerate(images):
        expected = tuple(encode(field(payload), pid=IN)[0])
        check(image["words"] == specialize(templates[len(expected)], expected), "template mismatch")
        timing.add(verify_image(image, expected))
        words[len(image["words"])] += 1
        images_seen.add(expected)
        h.update(bytes.fromhex(image["binary_sha256"]))
    check(len(images_seen) == 2048 and sum(words.values()) == 2048, "incomplete address space")
    # A token always ends with SE0, SE0, J. Its first SE0 and the
    # previous cells distinguish even strings of unequal stuffed lengths.
    seen, hits = set(), 0
    for value in range(65536):
        sequence = tuple(encode(f"{value:016b}", pid=IN)[0])
        check(sequence[-3:] == (0, 0, 2) and 0 not in sequence[:-3], "EOP")
        seen.add(sequence)
        hits += int(sequence in images_seen)
    check(len(seen) == 65536 and hits == 2048, "ambiguous code")
    check(7*MAX < 246, "an in-packet J run could rearm")
    return dict(images=2048, words={str(k): words[k] for k in sorted(words)},
                signatures=len(seen), matching_pairs=hits, pairs=len(seen)*len(images_seen),
                image_sequence_sha256=h.hexdigest(), period_ticks=[str(MIN), str(MAX)],
                minimum_sample_margin=min(q[0] for q in timing),
                response_min_ticks=min(q[1] for q in timing), response_max_ticks=max(q[2] for q in timing),
                maximum_phase_error_ticks=str(Q(max(q[3] for q in timing), 3)))


def programs():
    for i in range(2048):
        yield compile_endpoint(i & 127, i >> 7).image
