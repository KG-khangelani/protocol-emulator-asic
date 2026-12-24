# SPDX-License-Identifier: Apache-2.0
"""Check serial lower bounds and raw instruction paths without the layout algorithm."""
from __future__ import annotations

from collections import Counter
import hashlib
from itertools import combinations
from tools.assembler import CAPACITY, program_bytes
from .traces import check


def restriction(parent, child):
    """True when fixing additional low bits of parent can produce child."""
    if len(parent) < len(child):
        return False
    stride = len(parent) // len(child)
    return any(parent[p::stride] == child for p in range(stride))


def verify_cost(table, cert):
    bits = len(table).bit_length() - 1
    check(1 <= bits <= 9 and len(table) == 1 << bits and bits == cert["bits"]
          and all(type(b) is int and b in (0, 1) for b in table), "invalid truth table")
    check(len(cert["incomparable_ids"]) == bits + 1, "wrong number of witnesses")
    numbers, groups, lower = [], [], []
    for depth, ids in enumerate(cert["incomparable_ids"]):
        stride = 1 << depth
        # Enumerate prefixes directly. No suffix traversal, matching or code layout.
        group = sorted({tuple(table[p::stride]) for p in range(stride)})
        groups.append(len(group))
        numbers.extend(group)
        check(all(type(i) is int and 0 <= i < len(numbers) for i in ids), "invalid witness ID")
        for i, j in combinations(ids, 2):
            a, b = numbers[i], numbers[j]
            check(not (restriction(a, b) or restriction(b, a)), ("comparable states", depth, i, j))
        lower.append(len(ids))
    check(groups == cert["residuals"] and lower == cert["copies"], "incorrect layer size")
    bound = 3 + 2 * sum(lower[:-1]) + 6 * lower[-1] + 5
    check(cert["words"] == bound and cert["fits"] == (bound <= CAPACITY), "incorrect lower bound")
    return bound


def verify_binary(table, period, image, cert):
    """Walk every valid symbol using raw WAIT/WAIT_PIN opcodes and fixed handlers."""
    check(type(period) is int and 8 <= period <= 65536 and period % 2 == 0, "invalid bit period")
    direct = cert["direct"]
    bound = verify_cost(table, direct)
    groups = cert["tail_groups"]
    check(all(type(n) is int and n >= 1 for n in groups) and sum(groups) == direct["copies"][-1],
          "invalid tail grouping")
    expected_size = bound - sum(5*n - 6 for n in groups if n > 1)
    check(cert["words"] == expected_size == len(image["words"]), "inconsistent packed size")
    raw = program_bytes(image)
    rom = [int.from_bytes(raw[i:i+4], "little") for i in range(0, len(raw), 4)]
    check(rom[:3] == [0xc900ffff, 0x40000000 | (period//2 - 2), 0xc9000000],
          "start detector changed")
    bad_stop = len(rom) - 5
    check(rom[bad_stop:] == [0x00704040, 0x00700000, 0xcd00ffff | (bad_stop+2) << 16,
                             0xc9000000, 0x80000000], "break recovery changed")
    starts, stops, hops = set(), set(), set()
    for symbol, result in enumerate(table):
        pc = 3
        for depth in range(direct["bits"]):
            check(3 <= pc < bad_stop - 1, ("branch range", pc))
            starts.add(pc)
            check(rom[pc] == 0x40000000 | (period-2), ("sample phase", pc))
            branch = rom[pc+1]
            check((branch & 0xfb00ffff) == 0xc9000000, ("RX branch encoding", pc+1))
            level = (branch >> 26) & 1
            pc = pc + 2 if ((symbol >> depth) & 1) == level else (branch >> 16) & 255
        check(3 <= pc < bad_stop, ("invalid stop path", pc))
        spent = 0
        if rom[pc] == 0x40000000:
            hops.add(pc)
            pc += 1
            spent = 1
        elif (rom[pc] & 0xe0ffffff) == 0x60000000:
            hops.add(pc)
            distance = (rom[pc] >> 24) & 31
            check(distance > 0, "empty zero-trip loop")
            pc += 1 + distance
            spent = 1
        stops.add(pc)
        expected = [0x40000000 | (period-2-spent), 0xcd000000 | (bad_stop << 16),
                    0x00701010 if result else 0x00702020, 0x00700000, 0xc9000000, 0x80000000]
        check(rom[pc:pc+6] == expected, ("wrong serial decision", symbol, pc))
    check(len(starts) == sum(direct["copies"][:-1]) and len(stops) == len(groups)
          and len(hops) == sum(n for n in groups if n > 1), "wrong number of live slots")


def survey():
    """Exhaust all predicates on population count, including constant outputs."""
    from .serial import serial_program
    result = {}
    for bits in (8, 9):
        direct, packed = Counter(), Counter()
        stream = hashlib.sha256()
        for mask in range(1 << (bits+1)):
            table = tuple((mask >> bin(i).count("1")) & 1 for i in range(1 << bits))
            _, image, cert = serial_program(table, 16)
            verify_binary(table, 16, image, cert)
            direct[cert["direct"]["words"]] += 1
            packed[cert["words"]] += 1
            stream.update(bytes.fromhex(image["binary_sha256"]))
        result[str(bits)] = dict(
            predicates=sum(packed.values()), symbols_checked=sum(packed.values()) << bits,
            direct_fits=sum(n for k, n in direct.items() if k <= CAPACITY),
            direct_histogram={str(k): v for k, v in sorted(direct.items())},
            packed_histogram={str(k): v for k, v in sorted(packed.items())},
            binary_hash_stream=stream.hexdigest())
    return result
