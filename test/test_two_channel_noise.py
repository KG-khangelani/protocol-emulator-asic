"""Tests of what the second round of attacks on the two-channel chip found. Needs Verilator.

A keep inside an arriving frame. Disturbances on a CAN bus that only the chip hears, in
the start bit, in the end of a frame and in the gap after it. Whose failure a damaged
frame is, and what a host that reads late learns.
"""
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "test"))
sys.path.insert(0, str(ROOT))

from experiments.frame_unit import usb  # noqa: E402
from experiments.two_channel import can  # noqa: E402
from test_two_channel_faults import HALF, play, read, usb_like  # noqa: E402,F401

needs_tools = unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
BIT = 60                      # 1 Mbit/s


def packet(body):
    """Sync, the bytes without a CRC, and the end, as line states."""
    return usb.cells([b >> k & 1 for b in body for k in range(8)])


@needs_tools
class Keep(unittest.TestCase):
    """A keep takes the frames that have ended, and never a part of the next one."""
    ONE, TWO = b"\x11\x12\x13\x14", b"\x21\x22\x23\x24"

    def test_a_given_byte_waits_for_the_frame(self):
        """A give after a keep inside an arriving frame, and one in every clock around the end of the frame. It works
        before the first byte or once the program has decided, and the frame shows only if it was kept."""
        for n in (0, 1):
            for then in ("commit", "drop"):
                for at in (2, 2 * HALF * 18, *range(2 * HALF * 33 - 30, 2 * HALF * 33 + 40, 1 + 6 * n)):
                    def write(a):
                        a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(at)
                        if at < 2 * HALF * 30: a.frame("commit")      # inside the frame: takes nothing
                        a.label("g"); a.give("busy", "value", 0xEE, last=True); a.set(0x10, 0x10, 0x10)
                        a.label("e"); a.event("rx_done", 1, 4095, "e"); a.frame(then, "ack"); a.halt()
                        a.label("busy"); a.event("rx_done", 1, 0, "g"); a.frame(then, "ack"); a.goto("g2")
                        a.label("g2"); a.give("g2", "value", 0xEE, last=True); a.halt()
                    port, _ = play(n, write, packet(self.ONE) + ["J"] * 20)
                    early, got = port.drive[0] >> 4 & 1, read(port); port.close()
                    whole = [(self.ONE, False)] * (then == "commit")
                    self.assertEqual(got, [(b"\xee", False), *whole] if early else [*whole, (b"\xee", False)], (n, then, at))

    def test_the_next_frame_does_not_join(self):
        def write(a):
            for last in ("drop", "commit"):
                a.label(last); a.event("in_frame", 1, 4095, last); a.wait(2 * HALF * 18); a.frame("commit")
                a.label(last + "2"); a.event("rx_done", 1, 4095, last + "2"); a.frame(last, "ack")
            a.halt()
        for n in (0, 1):
            port, _ = play(n, write, packet(self.ONE) + ["J"] * 20 + packet(self.TWO) + ["J"] * 20)
            self.assertEqual(read(port), [(self.TWO, False)]); port.close()

    def test_a_late_keep(self):
        """The first frame is kept while the second one arrives, and the second one is dropped."""
        def write(a):
            a.label("e"); a.event("rx_done", 1, 4095, "e"); a.frame("ack")
            a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(2 * HALF * 18); a.frame("commit")
            a.label("d"); a.event("rx_done", 1, 4095, "d"); a.frame("drop", "ack"); a.halt()
        for n in (0, 1):
            port, _ = play(n, write, packet(self.ONE) + ["J"] * 20 + packet(self.TWO) + ["J"] * 20)
            self.assertEqual(read(port), [(self.ONE, False)]); port.close()


class Deaf(can.Bus):
    """A bus on which only the chip hears what `ear` makes of the level. The clock counts from the first start bit."""
    def __init__(self, nodes, ear):
        super().__init__(nodes); self.ear, self.first = ear, None

    def line(self, key):
        inner = super().line(key)

        def hear(t, drive):
            level = inner(t, drive) >> 2
            if self.first is None and not self.level: self.first = t
            return (self.ear(t - self.first, level) if self.first is not None else level) << 2
        return hear


def joined(ear=lambda t, level: level, n=0):
    peers = [can.Node(BIT), can.Node(BIT)]; bus = Deaf(peers, ear); c = can.join(bus, can.CLOCK // BIT, (n,))
    return peers, bus, c, c.ports[0]


class Spoil:
    """For everybody on the bus one bit is upside down, 16 bits after each start bit, while on(frame number)."""
    def __init__(self, on): self.on, self.high, self.start, self.frames = on, 11 * BIT, None, 0

    def __call__(self, t, level):
        if self.start is None:
            if level: self.high += 1
            elif self.high >= 10.5 * BIT: self.start = t; self.frames += 1
            else: self.high = 0
        else:
            n = (t - self.start) / BIT
            if 16 <= n < 17 and self.on(self.frames): level ^= 1
            if n > 25: self.start, self.high = None, 0
        return level


@needs_tools
class Disturbed(unittest.TestCase):
    FIRST = (0x050, False, False, 2, b"ab")
    BITS = len(can.stuffed(can.frame_bits(*FIRST)))

    def gap(self, n, own, at, width):
        """A low pulse `at` clocks after the CRC of the first frame. The next frames follow at once."""
        begin = BIT * self.BITS + at
        peers, _, c, port = joined(lambda t, level: 0 if begin <= t < begin + width else level, n)
        c.run(12 * BIT); follow = [(0x100 + k, False, False, 3, bytes(3)) for k in range(2)]
        if own:
            c.send(port, *can.as_sent(self.FIRST))
            while c.ports[0].tx_count(): c.run(5 * BIT)
        else: peers[0].queue.append(self.FIRST)
        peers[0].queue += follow; c.run(700 * BIT)
        got = [f for f in c.got[port] if f in follow]; port.close()
        self.assertEqual(peers[0].queue, [], (own, at, width))
        self.assertEqual(sorted(set(got)), follow, (own, at, width))        # none is lost. The last end bit can make two of one

    def test_a_low_bit_in_the_end_or_in_the_gap(self):
        for own in (0, 1):
            for bit in range(2, 13): self.gap(bit % 2, own, bit * BIT, BIT)

    def test_a_short_pulse_in_the_end_or_in_the_gap(self):
        """50 ns, around the places where the program and the unit look."""
        for own in (0, 1):
            for bit in range(3, 13): self.gap(bit % 2, own, bit * BIT + 43, 3)
            for at in range(36, 48, 2): self.gap(own, own, 9 * BIT + at, 3); self.gap(own, own, 11 * BIT + at, 3)

    def test_a_pulse_in_every_start_bit(self):
        """Two falling edges come before the first sample. Only the first one counts."""
        rng = random.Random(1)
        for at in (6, 15, 25, 35, 41):
            quiet = [99 * BIT, None]                         # clocks since the bus was low, and where a frame began

            def ear(t, level):
                if quiet[1] is None and not level and quiet[0] >= 10 * BIT: quiet[1] = t
                quiet[0] = quiet[0] + 1 if level else 0
                if quiet[1] is None: return level
                k = t - quiet[1]
                if k > 20 * BIT: quiet[1] = None
                return 1 if at <= k < at + 3 else level
            peers, _, c, port = joined(ear, at % 2); c.run(12 * BIT)
            peers[0].queue += [can.random_frame(rng) for _ in range(6)]; want = list(peers[0].queue); c.run(1000 * BIT)
            self.assertEqual((c.got[port], c.records[port], peers[0].errors), (want, [], []), at); port.close()

    def test_random_pulses(self):
        """Pulses at any time, heard by the chip alone. All frames arrive in the end, both ways."""
        for seed in range(4):
            rng = random.Random(seed); at = sorted(rng.randrange(150_000) for _ in range(24)); hit = {a + k for a in at for k in range(3)}
            peers, _, c, port = joined(lambda t, level: level ^ (t in hit), seed % 2)
            out = [(0x300 + k, False, False, 2, bytes([k, seed])) for k in range(6)]; back = [(0x200 + k, False, False, 8, bytes([k] * 8)) for k in range(12)]
            peers[0].queue += back
            for f in out: c.send(port, *can.as_sent(f))
            c.run(6000 * BIT)
            self.assertEqual(sorted(set(c.got[port])), back, seed); self.assertEqual(sorted(set(peers[1].got)), sorted(out + back), seed)
            self.assertEqual(c.todo[port], [], seed); port.close()


@needs_tools
class Records(unittest.TestCase):
    """What the host learns, and what counts as a failed send."""
    def test_a_damaged_frame_of_the_winner(self):
        """The chip loses every arbitration, and sixteen of the winner's frames are damaged. The chip did nothing wrong."""
        for n in (0, 1):
            peers, bus, c, port = joined(n=n); bus.damage = Spoil(lambda k: k <= 16)
            c.send(port, 0x7F0, b"abc"); peers[0].queue += [(0x010 + k, False, False, 2, b"xy") for k in range(3)]
            c.run(2400 * BIT)
            self.assertEqual(c.records[port], [can.HEARD_BAD] * 16)
            self.assertEqual([f[0] for f in peers[1].got], [0x010, 0x011, 0x012, 0x7F0]); port.close()

    def test_a_late_host_hears_of_bus_off(self):
        peers, bus, c, port = joined(); peers[0].queue += [(0x200 + k, False, False, 4, b"wxyz") for k in range(9)]
        while len(peers[0].sent) < 9: port.tick()
        bus.damage = Spoil(lambda k: True)
        for x in can.pack(0x100, b"abc"): port.push(x, last=x == ord("c"))
        for _ in range(1500 * BIT): port.tick()
        self.assertEqual(port.rx_count(), 31); c.run(600 * BIT)
        self.assertEqual(c.records[port][-1], can.BUS_OFF); self.assertEqual([f[0] for f in c.got[port]], [0x200 + k for k in range(9)])
        # The host brings the node back in the middle of a good frame, and does not hurt it.
        bus.damage = None; frame = (0x055, False, False, 4, b"\0\xff\0\xff"); peers[0].queue.append(frame); c.run(40 * BIT); port.command(4); c.run(300 * BIT)
        self.assertEqual((peers[0].queue, peers[0].errors[-1][0] != "end", port.tx_count()), ([], True, 0))
        self.assertIn((0x100, False, False, 3, b"abc"), peers[1].got); port.close()

    def test_a_node_that_often_fails_leaves_the_bus(self):
        """Not only after 16 bad sends in a row: 8 for a bad one, 1 back for a good one, off above 255.
        Later it comes back with every frame that is still waiting."""
        sent = [(0x100 + k, False, False, 3, bytes([k] * 3)) for k in range(50)]
        for bad, of in ((15, 16), (2, 3), (1, 2), (0, 1)):
            for n in (0, 1):
                peers, bus, c, port = joined(n=n); c.QUIET = 1000; off = []
                bus.damage = Spoil(lambda k: k % of >= of - bad)
                for f in sent: c.send(port, *can.as_sent(f))
                end = port.t + 50 * of * 120 * BIT
                while port.t < end and len(peers[0].got) < 50 and not off:
                    c.run(10 * BIT)
                    if c.back[port]: off.append((len(peers[0].got), c.records[port].count(can.SENT_BAD), port.t))
                self.assertEqual(bool(off), bad > 0, (bad, of))
                if off:
                    good, failed, start = off[0]
                    self.assertTrue(good < 50 and failed >= 16 and 8 * failed - good <= 264, off[0])
                    self.assertGreaterEqual(8 * failed, 256 if of < 16 else 128)
                    c.run(100 * BIT); bus.damage = None; frames = len(peers[0].got) + len(peers[0].errors)
                    c.run(700 * BIT); self.assertEqual(len(peers[0].got) + len(peers[0].errors), frames)      # silent
                    c.run(400 * BIT + 50 * 120 * BIT)
                self.assertEqual((peers[0].got, c.tec[port], c.passive[port], c.back[port]), (sent, 0, False, None), (bad, of))
                port.close()

    def test_alone_it_becomes_passive(self):
        """Nobody acknowledges. After 16 tries it sends no more error flags, and it never goes off for this."""
        peers, bus, c, port = joined(); nodes, bus.nodes = bus.nodes, []
        frame = (0x123, False, False, 2, b"ab"); c.send(port, *can.as_sent(frame)); c.run(2500 * BIT)
        self.assertGreater(c.records[port].count(can.NO_ACK), 18)
        self.assertEqual((c.tec[port], c.passive[port], c.back[port]), (128, True, None))
        bus.nodes = nodes; c.run(400 * BIT)
        self.assertEqual((peers[0].got, c.tec[port], c.passive[port]), ([frame], 127, False)); port.close()

    def test_only_possible_frames(self):
        """The chip believes the length field, so a frame with other data would block the node."""
        for wrong in ((0x800,), (-1,), (1 << 29, b"", True), (1, bytes(9)), (1, b"a", False, True), (1, b"ab", False, False, 1),
                      (1, b"ab", False, False, 9), (1, bytes(8), False, False, 16)):
            with self.assertRaises(ValueError, msg=wrong): can.pack(*wrong)
        self.assertEqual(can.unpack(can.pack(0x7FF, bytes(8), dlc=15)), (0x7FF, False, False, 15, bytes(8)))
        self.assertEqual(can.unpack(can.pack((1 << 29) - 1, rtr=True, ext=True, dlc=8)), ((1 << 29) - 1, True, True, 8, b""))

    def test_a_full_queue_is_reported(self):
        """A frame without room is acknowledged and lost, and the host finds a record in its place."""
        peers, _, c, port = joined(n=1); sent = [(0x100 + k, False, False, 8, bytes([k] * 8)) for k in range(9)]; peers[0].queue += sent
        while peers[0].queue: port.tick()
        c.run(100 * BIT); peers[0].queue.append(sent[0]); c.run(200 * BIT)
        self.assertEqual(c.got[port], sent[:5] + sent[:1]); self.assertIn(can.LOST, c.records[port]); port.close()

    def test_a_passive_node_lets_the_others_finish(self):
        """It hears one wrong bit in the middle of a frame. It makes one record and disturbs nobody."""
        peers, _, c, port = joined(lambda t, level: level ^ (30 * BIT <= t < 31 * BIT)); port.command(7); c.run(12 * BIT)
        sent = [(0x100 + k, False, False, 8, b"\xa5" * 8) for k in range(3)]; peers[0].queue += sent; c.run(600 * BIT)
        self.assertEqual((c.records[port], c.got[port]), ([can.HEARD_BAD], sent[1:])); self.assertEqual((peers[1].got, peers[0].errors), (sent, [])); port.close()


if __name__ == "__main__":
    unittest.main()
