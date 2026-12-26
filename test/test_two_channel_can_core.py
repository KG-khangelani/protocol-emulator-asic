"""The chip's CAN node against third-party judges. Needs Verilator, and a network for the first run.

The other node is the OpenCores CAN controller (Verilog, compatible with the SJA1000). sigrok's
CAN decoder reads the recorded bus. Neither shares anything with the chip, its firmware or `can.Node`.
"""
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel import can  # noqa: E402
from experiments.two_channel.can_core import CLOCK, Core, compare, start  # noqa: E402
from experiments.two_channel.third_party import decode, fetch  # noqa: E402


def every_kind(rng, lengths=range(9)):
    """Base, extended, data and remote frames of every length, in random order.
    A frame of payload 0F or F0 has falling edges ten bits apart, which is the hardest case for two clocks."""
    out = []
    for ext in (False, True):
        for rtr in (False, True):
            for n in lengths:
                data = rng.choice((rng.randbytes(8), bytes(8), b"\xff" * 8, b"\x0f" * 8, b"\x87" * 8))
                out.append((rng.getrandbits(29 if ext else 11), ext, rtr, n, b"" if rtr else data[:n]))
    rng.shuffle(out)
    return out


def sigrok(bus, rate):
    """Every frame that sigrok reads from the recorded bus, and its complaints."""
    r = decode("can", CLOCK, {"can_rx": bus.log}, {"nominal_bitrate": rate})
    frames = [(i, kind == "extended", rtr == "remote", n, bytes(b)) for _, _, (kind, i, rtr, n, b) in r.python["can"]]
    return frames, [n.texts[0] for n in r.warnings()], r


def sigrok_knows(f):
    """It takes a remote frame of length 5 for a frame with 5 bytes, and it still warns about identifiers
    that start with seven ones, which only CAN 1.x forbade."""
    return not (f[2] and f[3]) and f[0] >> (22 if f[1] else 4) != 0x7F


def once(frames):
    """A second copy after damage in the last bits is allowed by CAN."""
    return [f for i, f in enumerate(frames) if not i or f != frames[i - 1]]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("verilator"): raise unittest.SkipTest("Verilator is not installed")
        try: fetch("can"), fetch("sigrok")
        except OSError as e: raise unittest.SkipTest(f"no network: {e}")


class Clean(Base):
    """No disturbance: the unmodified controller must see no error at all."""
    def exchange(self, rate, ppm, out, back, **kw):
        core = Core(rate, ppm, **kw); self.addCleanup(core.close)
        bus, c = start([core], rate); port = c.ports[0]; self.addCleanup(port.close)
        core.queue += back
        for f in out: c.send(port, *can.as_sent(f))
        c.run((len(out) + len(back)) * 150 * CLOCK // rate)
        self.assertEqual(core.got, out); self.assertEqual(c.got[port], back)
        self.assertEqual((core.sent, core.queue, port.tx_count()), (back, [], 0))
        self.assertEqual((core.errors, core.peak, core.overruns, c.records[port]), ([], (0, 0), 0, []))
        return bus, core

    def test_every_kind_at_1m(self): self.every_kind(1_000_000, (-5000, 0, 5000))
    def test_every_kind_at_500k(self): self.every_kind(500_000, (-5000, 5000))
    def test_every_kind_at_250k(self): self.every_kind(250_000, (3000,), (0, 1, 8))
    def test_every_kind_at_125k(self): self.every_kind(125_000, (-3000,), (0, 8))

    def every_kind(self, rate, clocks, *lengths):
        for ppm in clocks:
            rng = random.Random(f"{rate}{ppm}")
            with self.subTest(ppm=ppm): self.exchange(rate, ppm, every_kind(rng, *lengths), every_kind(rng, *lengths))

    def test_length_codes_above_eight(self):
        """Nine to fifteen are legal and mean eight bytes."""
        rng = random.Random(4); f = every_kind(rng, range(9, 16))
        self.exchange(1_000_000, 0, f, every_kind(rng, range(9, 16)))

    def test_basic_mode(self):
        """The controller's older register set, which the PCA82C200 had. It has no error counters,
        so here the records of the chip show that nobody flagged an error."""
        rng = random.Random(5)
        frames = [[f for f in every_kind(rng) if not f[1]] for _ in range(2)]
        self.exchange(1_000_000, 1000, *frames, basic=True)

    def test_controller_only_listens(self):
        """The two channels of one chip talk to each other. The controller may not even acknowledge."""
        rng = random.Random(8); rate = 1_000_000
        core = Core(rate, 3000, listen=True); self.addCleanup(core.close)
        bus, c = start([core], rate, (0, 1)); a, b = c.ports; self.addCleanup(a.close)
        sets = [[(f[0] & ~1 | k, *f[1:]) for f in every_kind(rng, (0, 1, 7, 8))] for k in (0, 1)]
        for port, mine in zip(c.ports, sets):
            for f in mine: c.send(port, *can.as_sent(f))
        c.run(32 * 140 * CLOCK // rate)
        self.assertEqual((c.got[a], c.got[b]), (sets[1], sets[0]))
        self.assertEqual(sorted(core.got), sorted(sets[0] + sets[1]))
        self.assertEqual((core.errors, core.peak, core.lost, c.records[a], c.records[b]), ([], (0, 0), [], [], []))

    def test_other_bit_timings(self):
        """Sample points at 75, 87.5 and 70 percent with 8, 16 and 20 quanta. The controller sees the bus two of
        its clocks late. So 87.5 percent at 16 MHz and 1 Mbit/s fails, with any node that is not such a core."""
        rng, lengths = random.Random(6), (0, 3, 8)
        for rate, clock, segments, jump in ((1_000_000, 16_000_000, (5, 2), 1), (1_000_000, 32_000_000, (13, 2), 2),
                                            (500_000, 20_000_000, (13, 6), 3)):
            with self.subTest(clock=clock, segments=segments):
                self.exchange(rate, 2000, every_kind(rng, lengths), every_kind(rng, lengths), clock=clock,
                              segments=segments, jump=jump)

    def test_clocks_far_apart(self):
        """1.5 percent between the two clocks. Two real nodes may differ by 1 percent at these settings."""
        frames = [(k * 0x111, False, False, 8, bytes([(0x0F0F >> k) & 255] * 8)) for k in range(7)]
        for ppm in (-15000, 15000):
            with self.subTest(ppm=ppm): self.exchange(1_000_000, ppm, frames, [(i + 1, *f) for i, *f in frames])

    def test_sigrok_reads_every_frame(self):
        for rate, ppm in ((1_000_000, 4000), (500_000, -4000)):
            rng = random.Random(rate)
            out, back = ([f for _ in range(2) for f in every_kind(rng) if sigrok_knows(f)] for _ in range(2))
            with self.subTest(rate=rate):
                bus, core = self.exchange(rate, ppm, out, back)
                frames, warnings, r = sigrok(bus, rate)
                self.assertEqual(warnings, [])
                self.assertEqual([f for f in frames if f in out], out)       # both orders are kept
                self.assertEqual([f for f in frames if f in back], back)
                self.assertEqual(len(frames), len(out + back))
                self.assertEqual(set(r.texts("can", "ack-slot")), {"ACK slot: ACK"})
                bit = CLOCK // rate                 # the judge is not blind: one zero in the end of a frame
                at = r.python["can"][5][1] - 3 * bit
                bus.log[at:at + bit] = [0] * bit
                self.assertIn("End of frame (EOF) must be 7 recessive bits", sigrok(bus, rate)[1])


class Arbitration(Base):
    @staticmethod
    def rank(f):
        """The bits that fight for the bus, first bit first. A zero wins."""
        ident, ext, rtr = f[:3]
        return f"{ident >> 18:011b}11{ident & 0x3FFFF:018b}{rtr:b}" if ext else f"{ident:011b}{rtr:b}0"

    def ties(self, pairs):
        """The chip and the controller start in the same bit. The controller reports where it lost."""
        rate, bit = 1_000_000, 60
        first = (0, False, False, 0, b"")
        for mine, other in pairs:
            with self.subTest(chip=mine, controller=other):
                core, third = Core(rate, 1500), Core(rate, -1500)
                bus, c = start([core, third], rate); port = c.ports[0]
                third.queue.append(first); c.run(15 * bit)            # the bus is busy with this frame
                core.queue.append(other); c.send(port, *can.as_sent(mine))
                c.run(400 * bit)
                a, b = self.rank(mine), self.rank(other)
                order = [mine, other] if a < b else [other, mine]
                self.assertEqual(third.got, order)
                self.assertEqual((core.got, c.got[port]), ([first, mine], [first, other]))
                at = next(i for i in range(32) if a[i] != b[i])
                self.assertEqual(core.lost, [at] if a < b else [])
                self.assertEqual((core.errors, third.errors, c.records[port]), ([], [], []))
                # The chip sent its start bit together with the second frame, whoever won.
                one = len(can.stuffed(can.frame_bits(*first)))
                begin = bus.log.index(0, bus.log.index(0) + (one + 12) * bit)
                self.assertEqual(set(bus.chip[begin + bit // 4:begin + bit]), {0})
                port.close(); core.close(); third.close()

    def both_ways(self, pairs): self.ties([p for a, b in pairs for p in ((a, b), (b, a))])

    def test_every_bit_of_a_base_identifier(self):
        rng, pairs = random.Random(11), []
        for k in range(11):
            i = rng.getrandbits(11)
            pairs.append(((i, False, False, 1, b"a"), (i ^ 1 << k, False, False, 2, b"bc")))
        self.both_ways(pairs)

    def test_every_other_bit_of_an_extended_identifier(self):
        rng, pairs = random.Random(12), []
        for k in range(0, 18, 2):
            i = rng.getrandbits(29)
            pairs.append(((i, True, False, 1, b"a"), (i ^ 1 << k, True, False, 0, b"")))
        self.both_ways(pairs)

    def test_kinds_of_frames(self):
        """Data wins over remote, and base wins over extended, with the same identifier."""
        i, low = 0x2B4, 0x1C3A5
        data, remote = (i, False, False, 2, b"hi"), (i, False, True, 2, b"")
        long, long_remote = (i << 18 | low, True, False, 2, b"yo"), (i << 18 | low, True, True, 2, b"")
        self.both_ways([(data, remote), (data, long), (remote, long), (long, long_remote), (data, long_remote)])

    def test_two_controllers_and_both_channels(self):
        rng, rate = random.Random(13), 500_000
        cores = [Core(rate, 3000), Core(rate, -3000)]
        bus, c = start(cores, rate, (0, 1), chip_delay=6)
        sets = [[((f[0] & ~3 | k), *f[1:]) for f in every_kind(rng, range(0, 9, 2)) if sigrok_knows(f)] for k in range(4)]
        for core, mine in zip(cores, sets): core.queue += mine
        for p, mine in zip(c.ports, sets[2:]):
            for f in mine: c.send(p, *can.as_sent(f))
        everything = sum(sets, [])
        c.run(len(everything) * 140 * CLOCK // rate)
        for k, got in enumerate((cores[0].got, cores[1].got, c.got[c.ports[0]], c.got[c.ports[1]])):
            self.assertEqual(sorted(got), sorted(f for f in everything if f not in sets[k]), k)
        self.assertEqual([x.errors for x in cores] + list(c.records.values()), [[], [], [], []])
        self.assertGreater(min(len(x.lost) for x in cores), 3)
        frames, warnings, _ = sigrok(bus, rate)
        self.assertEqual((sorted(frames), warnings), (sorted(everything), []))
        c.ports[0].close()
        for x in cores: x.close()


class Damage(Base):
    """The controller is compiled with one repaired line here, see `REPAIR`."""
    def noisy(self, seed, width, victims, n=12):
        """Noise at the given nodes, and then silence. No wrong frame, nothing lost, all in order."""
        rng, bit = random.Random(seed), 60
        core = Core(1_000_000, 2000, repaired=True)
        bus, c = start([core], 1_000_000); port = c.ports[0]
        end = port.t + n * 2 * 150 * bit * 5 // 4
        at = until = level = 0

        def hurt(t, who, true):
            nonlocal at, until, level
            if t >= at and t < end:
                at = t + rng.randrange(20 * bit, 400 * bit)
                until, level = t + rng.randrange(*width), rng.getrandbits(1)
            return level if t < until and (who is core) in victims else true
        bus.hurt = hurt
        out = [can.random_frame(rng, rng.getrandbits(10) << 1) for _ in range(n)]
        back = [can.random_frame(rng, rng.getrandbits(10) << 1 | 1) for _ in range(n)]
        core.queue += back
        for f in out: c.send(port, *can.as_sent(f))
        c.run(n * 2 * 150 * bit * 2)
        self.assertEqual(once(core.got), out); self.assertEqual(once(c.got[port]), back)
        self.assertEqual((port.tx_count(), core.queue), (0, []))
        # After the noise: no new error, and the controller's own counters fall with every good frame.
        old, errors, records = core.counters, len(core.errors), len(c.records[port])
        self.assertGreater(errors + records, 1)
        core.got.clear(); c.got[port].clear()
        out, back = every_kind(rng, (1, 8)), every_kind(rng, (0, 5))
        core.queue += back
        for f in out: c.send(port, *can.as_sent(f))
        c.run(17 * 150 * bit)
        self.assertEqual((core.got, c.got[port]), (out, back))
        self.assertEqual((len(core.errors), len(c.records[port])), (errors, records))
        self.assertEqual(core.counters, tuple(max(0, x - 8) for x in old))
        port.close(); core.close()

    def test_noise_for_all_below_a_bit(self):
        for seed in range(3): self.noisy(seed, (5, 50), (0, 1))

    def test_noise_for_all_of_several_bits(self):
        for seed in range(3): self.noisy(seed + 10, (60, 400), (0, 1))

    def test_noise_at_the_controller(self):
        for seed in range(3): self.noisy(seed + 20, (50, 80), (1,))

    def test_noise_at_the_chip(self):
        for seed in range(4): self.noisy(seed + 30, (50, 80), (0,))

    def test_bus_off(self):
        """The controller hears its own frames wrong until it leaves the bus. Meanwhile the chip repeats its
        frame, because nobody answers. The controller must see 128 pauses before it may come back."""
        core, bit = Core(1_000_000, repaired=True), 60
        bus, c = start([core], 1_000_000); port = c.ports[0]
        bus.hurt = lambda t, who, level: 1 if who is core and not core.bus_off else level
        back = [(0x123, False, False, 2, b"ok"), (0x1234567, True, False, 8, b"recovery")]
        core.queue += back
        while not core.bus_off and port.t < 9000 * bit: c.run(100)
        self.assertEqual(core.bus_off, 1)
        before = len(c.records[port])
        out = (0x555, False, False, 4, b"back"); c.send(port, *can.as_sent(out))
        end = port.t + 14000 * bit
        while port.t < end and (core.queue or port.tx_count()): c.run(100 * bit)
        self.assertIn(len(c.records[port]) - before, range(126, 131))
        self.assertEqual((once(core.got), once(c.got[port])), ([out], back))
        self.assertEqual((port.tx_count(), core.queue, core.bus_off), (0, [], 1))
        port.close(); core.close()

    # One wrong bit at every place of a frame. Two controllers show what must happen.
    FRAMES = (0x2A5, False, False, 1, b"\x5c"), (0x0A53C19D, True, True, 3, b"")

    def one_bad_bit(self, sender, receiver, who):
        wrong = []
        for f in self.FRAMES:
            for flip in range(1, len(can.stuffed(can.frame_bits(*f))) + 10):
                ref, got = (compare(*p, f, flip, who)[1:] for p in (("core", "core"), (sender, receiver)))
                if got != ref: wrong.append((len(f[4]), flip, f"{len(got[0])} copies, must be {len(ref[0])}", got[1]))
        self.assertEqual(wrong, [])

    def test_bad_bit_at_the_receiving_chip(self): self.one_bad_bit("core", "chip", "receiver")
    def test_bad_bit_while_the_chip_receives(self): self.one_bad_bit("core", "chip", "both")
    def test_bad_bit_at_the_controller_while_the_chip_receives(self): self.one_bad_bit("core", "chip", "sender")
    def test_bad_bit_at_the_sending_chip(self): self.one_bad_bit("chip", "core", "sender")
    def test_bad_bit_while_the_chip_sends(self): self.one_bad_bit("chip", "core", "both")
    def test_bad_bit_at_the_controller_while_the_chip_sends(self): self.one_bad_bit("chip", "core", "receiver")

    def test_error_flags_of_a_receiver(self):
        """Up to the end of the frame, the whole bus looks the same as with a real controller.
        Left out: the chip does not check its own acknowledge bit."""
        f = self.FRAMES[0]; n = len(can.stuffed(can.frame_bits(*f)))
        places = [i for i in range(1, n + 9) if i != n + 1]
        self.assertEqual([(i, who) for i in places for who in ("both", "receiver")
                          if compare("core", "chip", f, i, who)[0] != compare("core", "core", f, i, who)[0]], [])

    def test_the_repair_is_needed_without_the_chip(self):
        """Two unmodified controllers, a break in the data field, and wrong data in the next frame."""
        from experiments.two_channel import can_core
        real = can_core.build
        can_core.build = lambda repaired: real(False)
        try: got = compare("core", "core", (0x2A5, False, False, 3, b"abc"), 37, "both")[1]
        finally: can_core.build = real
        self.assertNotEqual(got[0][4], b"abc")


if __name__ == "__main__":
    unittest.main()
