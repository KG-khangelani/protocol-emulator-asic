"""I2S and 1-Wire on the two-channel chip. Needs Verilator.

Every program runs on both channels, and beside another protocol. sigrok's decoders are a
second judge. `Mistakes` runs the same checks over programs with one deliberate error each.
"""
import itertools
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.two_channel import audio, onewire, streams_uart as uart, third_party  # noqa: E402
from experiments.two_channel.streams import CLOCK, Host, Wire, board  # noqa: E402

BUILT = unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")


def noise(t, drive):
    """What the chip drives. A pin that it does not drive changes at every clock."""
    value, oe = drive
    return value & oe | ~oe & -(t & 1) & 15


def start(programs, models=(noise, noise)):
    """One chip and its host. A model is the other side of a wire."""
    wires = [m if isinstance(m, Wire) else Wire(m or noise) for m in models]
    b = board(programs, [w if p else None for p, w in zip(programs, wires)])
    return Host(*[b.port(n) for n, p in enumerate(programs) if p]), *wires


def decode(name, channels):
    try: return third_party.decode(name, CLOCK, channels)
    except OSError: raise unittest.SkipTest("sigrok's decoders are not here and there is no network")


def running(host): return host.ports[0].look(14) & 0x24 == 0


def runs(got, sent):
    """Unbroken runs in the stream `got`, as (first, last) numbers of the samples sent. Raises for any other sample."""
    numbers = {s: i for i, s in enumerate(sent)}
    at, out = [numbers[g] for g in got], []
    for i in at:
        if out and i == out[-1][1] + 1: out[-1][1] = i
        else: out.append([i, i])
    return [tuple(r) for r in out]


# ---------------------------------------------------------------------- I2S
def heard(wire, bits, slot):
    """All stereo samples on the wire, silent ones too. Our listener and sigrok's must agree."""
    first = next(i for i in range(20) if not (wire.log[i] | wire.log[i + 1]) & 7)       # the program has begun
    log, spare = wire.log[first:], wire.pin(audio.SPARE)
    words = audio.listen(log)
    assert {n for _, n, _ in words} == {slot}
    r = decode("i2s", {name: bytes(v >> p & 1 for v in log)
                       for name, p in (("sck", audio.SCK), ("ws", audio.WS), ("sd", audio.SD))})
    judge = [("LR".index(side), slot, value) for _, _, (_, (side, value)) in r.python["i2s"]]
    assert not r.warnings() and words[:-1] in [judge[k:][:len(words) - 1] for k in range(3)]     # it starts earlier
    assert all(x != y for x, y in zip(spare, spare[1:])), "the spare pin was driven"
    return audio.stereo(words, bits)


def periods(wire):
    """Clocks between the falling edges of WS."""
    ws = wire.pin(audio.WS)
    falls = [i for i in range(100, len(ws)) if ws[i - 1] > ws[i]]
    return [y - x for x, y in zip(falls, falls[1:])]


def silence(samples):
    """Lengths of the runs of silent samples."""
    return [len(r) for r in "".join("x-"[any(s)] for s in samples).split("-") if r]


def late_host(program, bits=16, slot=16, seed=3):
    """A host that stops at random, and once in the middle of a sample. Returns it, the wires, and the
    samples sent, for both channels."""
    rng = random.Random(seed)
    host, *wires = start([program, program])
    sent, held = {p: [] for p in host.ports}, {}
    for turn in range(6):
        for p in host.ports:
            if turn == 4: host.todo[p].append(held[p])
            for _ in range(rng.randrange(2, 30)): sent[p].append(rng.randbytes(bits // 4)); host.send(p, sent[p][-1])
            if turn == 3: held[p] = host.todo[p].pop()       # the last byte of a sample comes much too late
        host.run(until=lambda: not any(host.todo.values()) and all(p.tx_count() < bits // 4 for p in host.ports))
        host.run(rng.randrange(4000, 40000))
        assert all(p.event("f0") for p in host.ports), "the gap is not reported"
    assert running(host)
    return host, wires, sent


@BUILT
class Transmitter(unittest.TestCase):
    def test_formats(self):
        """Two transmitters at once. Every sample arrives, without a gap, and the rate is as promised."""
        rng, n = random.Random(1), 60
        for jobs in (((16, 16, 48000), (24, 32, 48000)), ((24, 32, 44100), (16, 16, 44100)),
                     ((24, 24, 96000), (16, 32, 96000)), ((16, 32, 32000), (24, 32, 96000))):
            with self.subTest(jobs):
                host, *wires = start([audio.transmitter(*j) for j in jobs])
                sent = [[rng.randbytes(j[0] // 4) for _ in range(n)] for j in jobs]
                for p, samples in zip(host.ports, sent):
                    for s in samples: host.send(p, s)
                host.run((n + 5) * CLOCK // min(j[2] for j in jobs))
                self.assertTrue(running(host))
                for (bits, slot, wanted), w, samples in zip(jobs, wires, sent):
                    got = heard(w, bits, slot)
                    at = got.index(samples[0])
                    self.assertEqual(got[at:at + n], samples)
                    self.assertFalse(any(map(any, got[:at] + got[at + n:])))
                    some, exact = periods(w)[2:2 + n // 2 * 2], CLOCK / audio.rate(wanted)
                    self.assertAlmostEqual(sum(some) / len(some), exact, delta=0.04)
                    self.assertLessEqual(max(some) - min(some), 2)
                host.ports[0].close()

    def test_long_stream_beside_1wire(self):
        """5000 values at 48 kHz without a break. Meanwhile the other channel searches a 1-Wire bus at standard
        speed, with the earliest and the latest device that the data sheet allows, and slow edges."""
        rng, n = random.Random(2), 2500
        line = onewire.Line(*devices(rng, 0, 1), rise=1.5)
        host, sound, wire = start([audio.transmitter(), onewire.master()], [None, line])
        p, q = host.ports
        sent = [rng.randbytes(4) for _ in range(n)]
        for s in sent: host.send(p, s)
        bus = onewire.Bus(host, q)
        found = bus.search()
        self.assertEqual(sorted(found), sorted(d.rom for d in line.devices))
        self.assertEqual(onewire.crc8(memory(bus, line.devices[1], b"\1\2\3")), 0)
        self.assertEqual(line.devices[1].scratch[2:5], b"\1\2\3")
        self.assertEqual(line.faults, [])
        self.assertFalse(host.drained(p))                    # the bus was busy only during the stream
        host.run(until=lambda: host.drained(p)); host.run(5000)
        got = heard(sound, 16, 16)
        self.assertEqual(got[got.index(sent[0]):][:n], sent)
        self.assertEqual(set(periods(sound)) - {1249, 1250, 1251}, set())
        self.assertEqual(len(host.frames(p)), 1)             # only the time before the first sample
        judge = decode("onewire_link+onewire_network", {"owr": wire.pin(onewire.DQ)})
        # Two presence pulses that overlap look like one that is too long.
        self.assertEqual([w for w in judge.warnings() if "PDL > 240.0" not in w.texts], [])
        self.assertEqual([d for _, _, (kind, d) in judge.python["onewire_network"] if kind == "ROM"][:2],
                         [int.from_bytes(r, "little") for r in found])
        p.close()

    def test_late_host(self):
        """Silence on the wire, whole samples only, and a report with the exact length of each gap."""
        for bits, slot, wanted in ((16, 16, 44100), (24, 32, 48000)):
            host, wires, sent = late_host(audio.transmitter(bits, slot, wanted), bits, slot)
            for p, w in zip(host.ports, wires):
                got = heard(w, bits, slot)
                self.assertEqual([s for s in got if any(s)], sent[p])
                told = [c * audio.rate(wanted) / CLOCK for c in audio.gaps(host.frames(p))]
                self.assertEqual(len(told), 6)
                self.assertEqual([round(n) for n in told[1:]], silence(got)[-6:-1])     # the last gap is still open
                self.assertLess(max(abs(n - round(n)) for n in told[1:]), 0.002)
            host.ports[0].close()

    def test_cleared_queue(self):
        """The host empties the queue at any moment, and never reads. The clocks go on, and later samples are whole."""
        rng = random.Random(5)
        host, wire, _ = start([audio.transmitter(24, 32), None])
        p, = host.ports
        host.reading = False                                 # 72 bytes of reports for 64 places
        for _ in range(12):
            for _ in range(8): host.send(p, rng.randbytes(6))
            host.run(until=lambda: host.drained(p) or p.tx_count() < 30)
            host.todo[p].clear()
            for _ in range(rng.randrange(1300)): p.tick()
            p.command(6)
            host.run(4000)
            mark = [rng.randbytes(6) for _ in range(3)]
            for s in mark: host.send(p, s)
            host.run(6000)
            got = heard(wire, 24, 32)
            self.assertEqual(got[got.index(mark[0]):][:3], mark)
        self.assertEqual(set(periods(wire)), {1250})
        self.assertEqual((p.look(11) >> 3, p.look(10) >> 3), (0, 31))
        p.close()


def receiver_faults(program, bits, slot):
    """A host that sleeps, a left and a right slot that lack a bit, and a clock that stops before a sample,
    in a sample, and for good. Returns the unbroken runs of samples and the reasons for the breaks."""
    rng = random.Random(8)
    sent = [rng.randbytes(bits // 4) for _ in range(200)]
    line = audio.Source(sent, bits, slot, 48000, short=(180, 221), stops={260: 20000, 301: 30000})
    host, text, _ = start([uart.transmit(65), program], [None, line])
    p, q = host.ports
    words = rng.randbytes(300); host.send(p, words, last=False)
    host.run(40 * 1250); host.reading = False; host.run(30 * 1250); host.reading = True
    host.run(until=lambda: line.done(p.t)); host.run(5000)
    assert bytes(v for _, v in uart.hear(text.pin(uart.TXD), 65)) == words
    size, frames = bits // 4, host.frames(q)
    good, codes = [f for f in frames if len(f) == size], [f[-1] for f in frames if len(f) > size]
    turns = [k for k, _ in itertools.groupby(len(f) for f in frames)]
    assert [n > size for n in turns] == [False, True] * len(codes), "a report is not where the break is"
    assert max(turns) <= 2 * size, "a report is too long"
    p.close()
    return runs(good, sent), codes


@BUILT
class Receiver(unittest.TestCase):
    def test_formats(self):
        """Other controllers with their own clocks, one on each channel."""
        rng, n = random.Random(6), 60
        for jobs in (((16, 16, 48000), (24, 32, 44100)), ((24, 32, 96000), (16, 32, 48000)),
                     ((16, 17, 32000), (24, 24, 48000)), ((24, 32, 48000), (16, 16, 192000))):
            with self.subTest(jobs):
                sent = [[rng.randbytes(j[0] // 4) for _ in range(n)] for j in jobs]
                models = [audio.Source(s, bits, slot, fs * rng.uniform(0.999, 1.001), late=rng.uniform(0, 3),
                                       high=rng.uniform(0.42, 0.58), phase=rng.random())
                          for (bits, slot, fs), s in zip(jobs, sent)]
                host, *_ = start([audio.receiver(j[0]) for j in jobs], models)
                host.run(until=lambda: all(m.done(host.ports[0].t) for m in models)); host.run(5000)
                for p, (bits, _, _), s in zip(host.ports, jobs, sent):
                    self.assertEqual(host.frames(p), s + [bytes([audio.STOPPED] * (bits // 4 + 1))])
                    self.assertEqual(p.drive[1], 0)
                host.ports[0].close()

    def test_from_the_other_channel(self):
        """One chip sends to itself, also with gaps."""
        rng = random.Random(7)
        out = Wire()
        host, *_ = start([audio.transmitter(24, 32), audio.receiver(24)], [out, lambda t, drive: out.log[-1] & 7])
        p, q = host.ports
        sent = []
        for _ in range(4):
            for _ in range(rng.randrange(20, 60)): sent.append(rng.randbytes(6)); host.send(p, sent[-1])
            host.run(until=lambda: host.drained(p)); host.run(rng.randrange(20000))
        host.run(5000)
        self.assertEqual([f for f in host.frames(q) if any(f)], sent)
        self.assertEqual({len(f) for f in host.frames(q)}, {6})
        p.close()

    def test_faults(self):
        """What is lost is reported at its place, and all other samples are right, beside a UART."""
        self.assertEqual(receiver_faults(audio.receiver(16), 16, 16),
                         ([(0, 47), (70, 89), (91, 109), (112, 129), (131, 149), (151, 199)],
                          [audio.LATE, audio.MISPLACED, audio.MISPLACED, audio.STOPPED, audio.STOPPED, audio.STOPPED]))
        self.assertEqual(receiver_faults(audio.receiver(24), 24, 32),      # a slot of 31 bits is no fault
                         ([(0, 44), (70, 129), (131, 149), (151, 199)],
                          [audio.LATE, audio.STOPPED, audio.STOPPED, audio.STOPPED]))


# ------------------------------------------------------------------- 1-Wire
def devices(rng, *lazy, **kw):
    """Slaves whose times are anywhere from the earliest (0) to the latest (1) that the data sheet allows."""
    return [onewire.Device(bytes([0x28]) + rng.randbytes(6), z, **kw) for z in lazy]


def memory(bus, device, values):
    """Write three bytes into one device and read all nine back."""
    bus.reset(); bus.write(0x55, *device.rom); bus.write(0x4E, *values)
    bus.reset(); bus.write(0x55, *device.rom); bus.write(0xBE)
    return bus.read(9)


def session(program, line):
    """Reset, search and memory at overdrive speed. Raises if anything differs from what the devices hold."""
    host, *_ = start([None, program], [None, line])
    bus = onewire.Bus(host, *host.ports)
    assert bus.overdrive() and bus.reset(), "nobody answers"
    assert sorted(bus.search()) == sorted(d.rom for d in line.devices), "wrong ROMs"
    for n, d in enumerate(line.devices):
        got = memory(bus, d, (n, 0xA5, 0x5A))
        assert got[:8] == bytes(d.scratch) and got[2:5] == bytes([n, 0xA5, 0x5A]), "wrong memory"
        assert onewire.crc8(got) == 0, "wrong CRC"
    assert running(host) and not line.faults, line.faults[:3]
    host.ports[0].close()


@BUILT
class OneWire(unittest.TestCase):
    def test_overdrive_beside_i2s(self):
        """Nine devices that differ in few bits. One of them has no overdrive and stays silent there."""
        rng = random.Random(12)
        first = onewire.Device(bytes.fromhex("28000000000000"), 0)
        line = onewire.Line(first, *[onewire.Device(bytes([0x28, *[0] * 5, 1 << i]), rng.random()) for i in range(6)],
                            onewire.Device(bytes(7), 1), onewire.Device(bytes([0xFF] * 7), 0.5, fast=False), rise=0.2)
        host, wire, sound = start([onewire.master(), audio.transmitter(24, 32, 44100)], [line, None])
        p, q = host.ports
        sent = [rng.randbytes(6) for _ in range(900)]
        for s in sent: host.send(q, s)
        bus = onewire.Bus(host, p)
        bus.overdrive(); found = bus.search()
        self.assertEqual(sorted(found), sorted(d.rom for d in line.devices if d.can))
        self.assertEqual(onewire.crc8(memory(bus, first, b"\1\2\3")), 0)
        self.assertEqual(first.scratch[2:5], b"\1\2\3")
        self.assertEqual(line.faults, [])
        host.run(until=lambda: host.drained(q)); host.run(6000)
        got = heard(sound, 24, 32)
        self.assertEqual(got[got.index(sent[0]):][:900], sent)
        judge = decode("onewire_link+onewire_network", {"owr": wire.pin(onewire.DQ)}).python["onewire_network"]
        self.assertEqual([d for _, _, (kind, d) in judge if kind == "ROM"][:8],
                         [int.from_bytes(r, "little") for r in found])
        p.close()

    def test_two_buses(self):
        """Nobody, a short, a word that is no command, and a ROM with a wrong CRC. The other bus works meanwhile."""
        rng = random.Random(13)
        lines = [onewire.Line(), onewire.Line(*devices(rng, 0.5))]
        host, *_ = start([onewire.master()] * 2, lines)
        p, q = host.ports
        a, b = onewire.Bus(host, p), onewire.Bus(host, q)
        b.overdrive()
        host.send(q, [onewire.READ + onewire.FAST] + [0xFF] * 200)         # more than both queues hold
        self.assertFalse(a.reset()); self.assertEqual(a.search(), [])
        lines[0].hold(True)
        with self.assertRaises(OSError): a.reset()
        lines[0].hold(False); host.run(200); self.assertFalse(a.reset())
        host.send(p, [onewire.RESET]); host.run(20000); lines[0].hold(True)
        host.run(until=lambda: len(host.marks(p)) == 5)
        self.assertEqual(host.marks(p)[-1], onewire.SHORT)
        lines[0].hold(False); host.run(3000)
        self.assertEqual(a.ask(0x77, b"\1\2\3"), (b"", onewire.UNKNOWN))
        self.assertEqual(a.ask(onewire.SEARCH, bytes(64)), (b"", onewire.NOBODY))
        self.assertFalse(a.reset())
        host.reading = False; host.run(100000); host.reading = True         # DQ rests while the queue is full
        host.run(until=lambda: len(host.marks(q)) == 3)
        self.assertEqual(host.frames(q)[-1], b"\xff" * 200 + b"\0")
        b.overdrive(); self.assertEqual(b.search(0xEC), [])                 # nobody in alarm is an answer, not a fault
        lines[1].devices[0].alarm = True; self.assertEqual(b.search(0xEC), [lines[1].devices[0].rom])
        lines[1].devices[0].rom = lines[1].devices[0].rom[:7] + b"\0"
        with self.assertRaises(ValueError): b.search()
        self.assertEqual([l.faults for l in lines], [[], []])
        p.close()


# ----------------------------------------------------------------- mistakes
def changed(program, find, change):
    """The program with `change` made to each word that `find` picks."""
    words, *rest = program
    new = [change(w) if find(w) else w for w in words]
    assert new != words
    return new, *rest


def waits_for(number):
    """Finds WAIT_EVENT of one event."""
    return lambda w: w >> 27 == 0b10001 and w >> 20 & 3 != 2 and (w >> 23 & 15) + 16 * (w >> 21 & 1) == number


@BUILT
class Mistakes(unittest.TestCase):
    """Each of these programs has one mistake that a test above must see."""
    def fails(self, check, *args):
        with self.assertRaises((AssertionError, OSError, ValueError, KeyError)) as why: check(*args)
        self.assertNotIn("it never happened", str(why.exception))

    def test_transmitter(self):
        good = audio.transmitter()

        def plays(program):
            host, wires, sent = late_host(program)
            for p, w in zip(host.ports, wires): assert [s for s in heard(w, 16, 16) if any(s)] == sent[p]
        plays(good)
        # Plays a sample as soon as one byte waits.
        self.fails(plays, changed(good, waits_for(6), lambda w: w & ~(15 << 23) | 3 << 20 | 2 << 23))
        # Low bit first.
        self.fails(plays, changed(good, lambda w: w >> 29 == 5, lambda w: w & ~(1 << 28)))
        # WS changes with the first bit of a word, as in the left-justified format.
        late, ws = list(good[0]), audio.W << 3
        drives = [i for i, w in enumerate(late) if w >> 29 == 5 and w >> 19 & 3 == 1]
        for i, before in zip(drives, drives[-1:] + drives): late[i] = late[i] & ~ws | good[0][before] & ws
        self.fails(plays, (late, *good[1:]))

    def test_receiver(self):
        want = receiver_faults(audio.receiver(), 16, 16)
        never = {"looks at the queue": waits_for(20), "looks at WS": lambda w: w >> 27 == 0b11001 and not w & 0xFFFF}
        for name, find in never.items():
            broken = changed(audio.receiver(), find, lambda w: 0x40000000)          # WAIT 0
            with self.subTest(name):
                self.fails(lambda: self.assertEqual(receiver_faults(broken, 16, 16), want))

    def test_1wire(self):
        def works(lazy=(0, 1), **change):
            """The overdrive times with one of them changed."""
            row = dict(zip("one look zero slot low seek end".split(), onewire.TIMES[1])); row.update(change)
            line = onewire.Line(*devices(random.Random(14), *lazy))
            session(onewire.master([onewire.TIMES[0], tuple(row.values())]), line)
        works()
        for change in (dict(look=2.5), dict(one=0.9), dict(zero=5.5), dict(slot=8), dict(low=45), dict(end=40),
                       dict(seek=5, lazy=(1,)), dict(seek=12, lazy=(0,))):
            with self.subTest(change): self.fails(lambda: works(**change))


if __name__ == "__main__":
    unittest.main()
