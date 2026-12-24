# SPDX-License-Identifier: Apache-2.0
"""Check the binary changes against the fully verified G20 endpoint family."""
from __future__ import annotations

from collections import Counter
import hashlib
from math import ceil, floor

from experiments.resident_io.traces import check
from experiments.token_reply import certificate as baseline
from experiments.token_stream.peer import encode, field
from tools.assembler import program_bytes
from .proof import REPRESENTATIVES, concrete, specialize


def windows(length, first, final):
    """Bound alternating samples relative to reacquisition in token cell 15.

    With arbitrary fractional phase and independently varying cell periods,
    cell k contains [ceil(k*MAX), floor((k+1)*MIN)) for every allowed peer.
    Keep the first and last SE0 pairs within their respective cells. Every
    intervening sample then sees SE0, including across the internal boundary.
    The first J pair must be in the final cell. After that the released peer
    must continue to present J until we reply, as in G20.
    """
    def margin(k, t):
        return min(t - ceil(k*baseline.MAX), floor((k+1)*baseline.MIN) - 1 - (t+1))

    k = length - 18
    zero = min(margin(k, first), margin(k+1, first+34))
    idle = margin(k+2, final)
    check(min(zero, idle) >= 0, "sample outside guaranteed cell")
    check(final > first+37, "no space for delay and J loop")
    return dict(se0=[first, first+35], j=[final, final+113],
                se0_margin=zero, j_pair_margin=idle,
                between_windows_same_bit_gap=final-(first+34))


def compare_image(image, original, length):
    """Verify the complete raw delta from one G20 image, without source labels.

    The caller certifies the original separately. This check keeps the first
    zero and final J observations at the original times and the reply LOOP
    exactly 114 ticks after that J observation. The release SET now falls
    through directly to the relocated four-word drain.
    """
    program_bytes(image)
    check(image["idle_inputs"] == original["idle_inputs"] == 2
          and image["payloads"] == original["payloads"], "load parameters changed")
    words = [int(w, 16) for w in image["words"]]
    old = [int(w, 16) for w in original["words"]]
    start_reply = old.index(0x80000000) + 1
    old_drain, drain = start_reply - 4, len(words) - 4
    start = old_drain - 8
    check(len(words) == len(old)-3 and old[35] == 0xc500001e + (old_drain << 16),
          "unexpected image length or relock")

    def relocate(block):
        return [w + ((drain-old_drain) << 16)
                if w >> 30 == 3 and (w >> 16) & 255 == old_drain else w for w in block]

    def ticks(word):
        if word >> 16 == 0x4000:
            return 1 + (word & 65535)
        check(word >> 30 == 3 and word & 65535 == 0, "unexpected body word")
        return 1

    check(old[start-1] >> 16 == 0x4000 and ticks(old[start-1]) >= 2, "missing last delay")
    check(words[:start] == relocate(old[:start-1]) + [old[start-1]-1], "changed data matcher")
    first = 1 + sum(map(ticks, old[36:start]))
    final = first + sum(map(ticks, old[start:start+6]))
    check(ticks(old[start+6]) == 1 and old[start+7] == 0xc9000070 + (start_reply << 16),
          "unexpected original guard")
    timing = windows(length, first, final)

    # The shortened data delay pays for the first LOOP. The 36 checks,
    # the whole WAIT (including its issue tick) and the second LOOP
    # must fill exactly the old interval from the first SE0 to final J.
    k0 = 0xc1000000 + (drain << 16)
    j0 = 0xc9000000 + (drain << 16)
    j1 = 0xcd000000 + (drain << 16)
    wait = 0x40000000 + (final-first-38)
    check(words[start:start+7] == [0x62000012, k0, j0, wait, 0x62000039, k0, j1],
          "wrong alternating checks or delay")
    check(words[start+7:drain] == old[start_reply:-2], "changed response or release")
    check(words[drain:] == relocate(old[old_drain:start_reply]), "changed drain")
    return timing


def certify(images):
    """Pair every new binary with its G20 counterpart in increasing field order.

    G20's checker verifies each original and counts distinct encoded fields.
    The identical prefix and the first SE0 pair distinguish unequal stuffed
    lengths too. At the first different cell both bits are tested in the cell,
    so a J/K symbol cannot impersonate SE0 or the opposite J/K symbol.
    """
    templates = {n: concrete(value) for n, value in REPRESENTATIVES.items()}
    sizes, timing = Counter(), {}
    digest = hashlib.sha256()

    def originals():
        for payload, image in enumerate(images):
            expected = encode(field(payload), pid=baseline.IN)[0]
            length = len(expected)
            check(image["words"] == specialize(templates[length], expected), "template mismatch")
            original = baseline.compile_endpoint(payload & 127, payload >> 7).image
            bounds = compare_image(image, original, length)
            check(timing.setdefault(str(length), bounds) == bounds, "inconsistent window")
            sizes[len(image["words"])] += 1
            digest.update(bytes.fromhex(image["binary_sha256"]))
            yield original

    result = baseline.certify(originals())
    check(set(timing) == set(map(str, templates)), "missing stuffed length")
    zero = min(w["se0_margin"] for w in timing.values())
    idle = min(w["j_pair_margin"] for w in timing.values())
    result.update(original_image_sequence_sha256=result["image_sequence_sha256"],
                  image_sequence_sha256=digest.hexdigest(),
                  words={str(k): sizes[k] for k in sorted(sizes)}, windows=timing,
                  minimum_sample_margin=min(result["minimum_sample_margin"], zero, idle),
                  minimum_se0_margin=zero, max_same_bit_gap_within_windows=2)
    return result
