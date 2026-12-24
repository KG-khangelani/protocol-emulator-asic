# SPDX-License-Identifier: Apache-2.0
"""Check all three unmutated binaries directly against an independent schedule.

One abstract path for success and one for each first negative ACK suffice.
AT destinations must coincide. PIN may branch on SDA only on an ACK fall.
REPEAT may inspect a known constant only. A TAKE makes scratch unknown
until LITERAL overwrites it. SEND and TAKE use symbolic bit coordinates.

Each SCL release must be followed by a checked pair of UNTILs. All hits
join immediately, so we charge three clocks for an unstretched success.
Replacing those three by any first hit through 50,000 shifts the rest of
the schedule by exactly the difference. Without a hit the pair must go
straight to the TIMEOUT port write and a sticky HALT. The argument uses
the specified B1 row semantics on continuously enabled clocks.
"""
from collections import Counter
from math import ceil

from experiments.resident_io.traces import check
from experiments.timed_rows import assembler
from tools.i2c_oracle import DEADLINE, PERIOD, observation_edge
from . import firmware


def expected(kind, reject):
    """Post-edge actions in nominal core clocks from the first PORT."""
    both = kind == "write_read"
    events = [(0, "port", 0), (235, "sda", 1), (435, "scl", 1)]
    t = 435
    ack = 0

    def pulse(action, *, at=1, test=False):
        nonlocal t
        if at < 260:
            events.append((t+at, *action))
        events.append((t+260, "scl", 0))
        if at >= 260:
            events.append((t+at, *action))
        t += 501
        events.append((t, "ack" if test else "scl", 1))

    for phase in range(1+both):
        if phase:
            events.extend([(t+1, "sda", 0), (t+260, "scl", 0),
                           (t+499, "sda", 1), (t+699, "scl", 1)])
            t += 699
        for bit in range(7, -1, -1):
            if both and bit == 0:
                pulse(("sda", 1-phase), at=2)
            else:
                pulse(("send", 0, bit))
        pulse(("sda", 0), test=True)
        ack += 1
        if ack == reject:
            break
        if kind == "read" or phase:
            for bit in range(7, -1, -1):
                pulse(("take", bit, int(bit == 0)), at=500)
            pulse(("sda", 0))  # final NACK
        else:
            for bit in range(7, -1, -1):
                pulse(("send", 1, bit), at=2 if both and bit == 7 else 1)
            pulse(("sda", 0), test=True)
            ack += 1
            if ack == reject:
                break
    check(not reject or reject == ack, "unreachable negative ACK")
    return events+[(t+2, "sda", 1), (t+260, "scl", 0), (t+463, "sda", 0),
                   (t+698, "port", 8 if reject else 4), (t+699, "halt")]


def walk(words, reject, seen):
    events = []
    pc = scratch = ack = 0
    t = -1
    for _ in range(2*len(words)):
        seen.add(pc)
        w = words[pc]
        yes, no, code = w >> 24, w >> 16 & 255, w & 65535
        t += 1
        if code == 0x1e00:
            return events+[(t, "halt")]
        if code == 0x1900:  # release SCL and consume the complete wait
            events.append((t, "scl", 0))
            p = yes
            check(no == p and p+2 < len(words), "SCL release branch")
            first, second = words[p:p+2]
            fail = second >> 16 & 255
            check(first & 65535 == 0x0e00+389 and second & 65535 == 0x0c00+79 and
                  first >> 16 & 255 == p+1 and first >> 24 == second >> 24 == p+2,
                  "split wait or expiry changed")
            halt = words[fail] >> 24
            check(words[fail] & 0xffffff == 0x1c1f0c and words[halt] & 65535 == 0x1e00,
                  "unsafe timeout path")
            seen.update((p, p+1, fail, halt))
            t += 3
            pc = p+2
            continue
        if code == 0x3901:  # pull SCL low and test synchronized SDA
            ack += 1
            events.append((t, "ack", 1))
            pc = yes if ack == reject else no
            continue
        if code & 0xff00 == 0x1c00:
            check(scratch is not None, "REPEAT depends on receive bits")
            done = scratch == code & 255
            scratch = 0 if done else (scratch+1) % 256
            pc = yes if done else no
            continue
        if code & 0xff00 == 0x1f00:
            check(no == 28, "bad PORT ownership")
            events.append((t, "port", code & 255))
        else:
            check(yes == no, "unaccounted data-dependent destination")
            if code < 512:
                t += code
            elif code in (0x1901, 0x1920, 0x1921):
                events.append((t, "sda" if code & 32 else "scl", code & 1))
            elif code & 0xffe1 == 0x1a21:
                events.append((t, "send", code >> 1 & 1, code >> 2 & 7))
            elif code & 0xffe1 == 0x1b20:
                events.append((t, "take", code >> 2 & 7, code >> 1 & 1))
                scratch = None
            elif code & 0xff00 == 0x1d00:
                scratch = code & 255
            else:
                raise ValueError(f"unexpected row {pc} = {w:08x}")
        pc = yes
    raise ValueError("unterminated path")


def certify(kind, image):
    binary = assembler.binary(image)
    words = [int.from_bytes(binary[i:i+4], "little") for i in range(0, len(binary), 4)]
    seen, releases = set(), []
    for reject in range({"write": 3, "read": 2, "write_read": 4}[kind]):
        events = walk(words, reject, seen)
        check(events == expected(kind, reject), ("schedule mismatch", kind, reject))
        releases.append(sum(e[1:] == ("scl", 0) for e in events))
    check(seen == set(range(len(words))), "unchecked row")
    counts = Counter(i["opcode"] for i in image["instructions"])
    return dict(words=len(words), binary_sha256=image["binary_sha256"], operations=dict(counts),
                load_clocks=len(assembler.load_plan(image)["steps"]), releases_by_first_nack=releases,
                wait_pairs=sum(w & 65535 == 0x1900 for w in words))


def programs():
    return {kind: certify(kind, firmware.image(kind)) for kind in firmware.KINDS}


def timing():
    """Project nominal event distances onto the successful stretch phases.

    All raw ticks in one core period have the same observation time. Waiting
    another full clock only adds four ticks before that observation, so the
    residual high time depends on the phase alone. The shortest sampling
    interval has no stretch on the next release. The first transaction
    permits delays 0 and 1 on its first release with identical sampled pins.
    """
    high = [observation_edge(r)-r for r in range(4)]
    check(observation_edge(199991) == DEADLINE < observation_edge(199992),
          "wrong first losing phase")
    # Distances from SCL release to a regular fall, Sr or STOP, respectively.
    hold = [min(high)+4*(span-3) for span in (501-260, 499-260, 463-260)]
    check(hold == [961, 953, 809], "changed high timing")
    rising = 4*260 + hold[0]
    check(rising >= PERIOD > rising-4, "incorrect adjacent-rise bound")
    return dict(last_winning_delay_ticks=199991, min_high_ticks=hold[0],
                min_restart_setup_ticks=hold[1], min_stop_setup_ticks=hold[2],
                min_sampling_interval_ticks=rising, min_nominal_pair_clocks=ceil((PERIOD+3)/4),
                latest_success_halt_clocks={kind: expected(kind, 0)[-1][0]+n*(DEADLINE//4-3)
                                            for kind, n in zip(firmware.KINDS, (19, 19, 38))})
