"""Tests that some faults of the campaign in experiments/two_channel/mutate.py need. Needs Verilator.

Frames with bit stuffing that stop anywhere, go silent, or go on, and drops at every
moment. CAN frames with moved and ringing edges, and a sender that hears a wrong bit at
every place. `listen` and `hear` say what a receiver must store. They are written from
docs/specs/two-channel.md and share nothing with the chip or with the proofs.
"""
import random
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.frame_unit import usb  # noqa: E402
from experiments.two_channel import can  # noqa: E402
from experiments.two_channel.chip import Asm, Board, config  # noqa: E402

needs_tools = unittest.skipUnless(shutil.which("verilator"), "Verilator is not installed")
HALF = 24
BIT = 2 * HALF
OTHER = {"J": "K", "K": "J"}


def usb_like(half=HALF, **kw):
    """USB line rules with CRC A over the body. Queued frames are not held."""
    return config(half, **dict(dict(stuff=1, skip=1, sync=0x80, a=(16, 0xA001, 0xB001), b=(5, 0x14, 0x06)), **kw))


def listen(states, stuffing=True):
    """One line state per bit in. Out: for each bit (inside a frame, seven quiet bits), and all
    frames as (bytes, bad). A bit is one if the level did not change. Of a frame with a stuffing
    error only the bytes before the error are listed, for the rest means nothing."""
    marks, frames, level, same, ones, last, frame, error = [], [], "J", 99, 0, [], None, False      # after a long silence
    for state in states:
        now = "J" if state == "0" else state          # with both pins low, pin 0 is as in J
        bit = int(now == level); level = now
        same = same + 1 if bit else 0
        end = cut = False
        if state == "0": end = frame is not None
        elif frame is None:
            last = (last + [bit])[-8:]
            if last == [0] * 7 + [1]: frame, error, last = [], False, []
            ones = ones + 1 if bit else 0
        else:
            cut = end = stuffing and same >= 16
            if stuffing and ones == 6 and not error:
                error = bool(bit); ones = 0
            elif not error:
                frame.append(bit); ones = ones + 1 if bit else 0
        if end:
            whole, rest = len(frame) // 8, frame[len(frame) // 8 * 8:]
            body = bytes(usb.byte(frame[8 * k:8 * k + 8]) for k in range(whole))
            frames.append((body, bool(error or cut or rest not in ([], [1]))))
            frame, last = None, []
        marks.append((int(frame is not None), int(same >= 7)))
    return marks, frames


def same_frames(got, want):
    """Good frames byte by byte, bad ones by their bad mark and the bytes that are known.
    A frame without a whole byte leaves nothing in the queue, or a bad rest."""
    if not want: return not got
    body, bad = want[0]
    if not body and same_frames(got, want[1:]): return True
    if not got or got[0][1] != bad or (got[0][0][:len(body)] if bad else got[0][0]) != body: return False
    return same_frames(got[1:], want[1:])


def play(n, write, states, half=HALF, tail=200, **kw):
    """Run a program on channel n of a new chip against these line states. Gives the chip's
    port and the levels of pins 4 and 5 in the last clock of each bit."""
    begin, log, lead = [1 << 40], [], 24 * half

    def line(t, drive):
        log.append((drive[0] >> 4 & 1, drive[0] >> 5 & 1))
        k = (t - begin[0]) // (2 * half)
        return usb.PINS[states[k] if 0 <= k < len(states) else "J"]
    a = Asm(); write(a)
    b = Board(*((None, line) if n else (line, None))); b.load(n, a.build(), usb_like(half, **kw)); b.start(n)
    begin[0] = b.t + lead; first = len(log) + lead
    for _ in range(lead + 2 * half * len(states) + tail): b.tick()
    return b.port(n), [log[first + 2 * half * (k + 1) - 1] for k in range(len(states))]


def read(port):
    """All received frames as [(bytes, bad)]."""
    out, body = [], b""
    while port.rx_count():
        bad = port.look(10) >> 1 & 1
        byte, last = port.pop(); body += bytes([byte])
        if last: out.append((body, bool(bad))); body = b""
        else: assert not bad
    assert not body, "a frame without an end"
    return out


def keeper(a):
    """Keep every frame. Pin 4 shows event 1, pin 5 event 16."""
    a.set(0x30, 0, 0x30)
    a.label("top"); a.event("in_frame", 1, 0, "no"); a.set(0x10, 0x10, 0x30); a.goto("quiet")
    a.label("no"); a.set(0x10, 0, 0x30)
    a.label("quiet"); a.event("quiet", 1, 0, "loud"); a.set(0x20, 0x20, 0x30); a.goto("done")
    a.label("loud"); a.set(0x20, 0, 0x30)
    a.label("done"); a.event("rx_done", 1, 0, "top"); a.frame("commit", "ack"); a.goto("top")


def some_line(rng, bits=380):
    """Good frames, frames that stop, silences of any length, and more bits after a silence. It fits in one queue."""
    states = ["J"] * rng.randrange(10, 40)
    while len(states) < bits:
        packet = usb.cells(usb.data(usb.DATA0, rng.choice([rng.randbytes(3), b"\xff" * 3, b"\0" * 3])))
        if states[-1] == "K" and rng.randrange(2): packet = [OTHER.get(s, s) for s in packet]
        states += packet[:rng.randrange(8, len(packet) - 2)] if rng.randrange(3) else packet
        for _ in range(rng.randrange(3)):
            states += [states[-1]] * rng.choice([5, 6, 7, 8, 12, 13, 14, 15, 16, 17, 30, 33])
            if rng.randrange(3): states += [rng.choice("JK") for _ in range(rng.randrange(1, 20))]
        if rng.randrange(2): states += ["0", "0"] + ["J"] * rng.randrange(1, 25)
    return states + ["0", "0"] + ["J"] * 20


@needs_tools
class Silence(unittest.TestCase):
    """Every bit of random lines against `listen`."""
    def check(self, n, seeds, stuffing):
        for seed in seeds:
            rng = random.Random(seed); states = some_line(rng)
            marks, frames = listen(states, stuffing)
            port, seen = play(n, keeper, states, stuff=int(stuffing))
            wrong = next((k for k, (x, y) in enumerate(zip(seen, marks)) if x != y), None)
            self.assertIsNone(wrong, (seed, wrong, "".join(states[max(0, (wrong or 0) - 24):(wrong or 0) + 1]), seen[wrong or 0], marks[wrong or 0]))
            got = read(port); self.assertTrue(same_frames(got, frames), (seed, got, frames)); port.close()

    def test_on_a(self): self.check(0, range(60), True)
    def test_on_b(self): self.check(1, range(100, 160), True)
    def test_without_stuffing(self):
        for n in (0, 1): self.check(n, range(200 + 100 * n, 230 + 100 * n), False)


@needs_tools
class Drop(unittest.TestCase):
    """One drop at a chosen clock of a good frame. The program then shows event 2, a good CRC A, on pin 5."""
    HALF, BODY = 8, b"\xc3Two\x00\xff!"
    BITS = usb.data(BODY[0], BODY[1:])
    WHOLE = BODY + bytes([usb.byte(BITS[-16:-8]), usb.byte(BITS[-8:])])

    def drop(self, n, at, **kw):
        """`at` counts from the program's first look at the frame. Gives the frames and event 2."""
        def write(a):
            a.set(0x30, 0, 0x30); a.label("w"); a.event("in_frame", 1, 4095, "w"); a.wait(at); a.frame("drop")
            a.label("e"); a.event("rx_done", 1, 4095, "e"); a.event("crc_a", 1, 0, "bad"); a.set(0x20, 0x20, 0x30)
            a.label("bad"); a.frame("commit", "ack"); a.halt()
        states = usb.cells(self.BITS)
        port, _ = play(n, write, states, self.HALF, tail=60, **kw)
        good = port.drive[0] >> 5 & 1; frames = read(port); port.close()
        return frames, good

    def outcomes(self, n, **kw):
        """The outcome at every clock around the first byte and around the end, and now and then between."""
        cells, bit = len(usb.cells(self.BITS)) - 3 - 8, 2 * self.HALF
        first, end = 8 * bit, cells * bit
        clocks = [*range(2, first - 24, 23), *range(first - 24, first + 24), *range(first + 24, end - 24, 37), *range(end - 24, end + 48)]
        return first, end, [(at, *self.drop(n, at, **kw)) for at in clocks]

    def test_the_rest_of_a_frame_is_bad(self):
        """Before the first whole byte a drop takes nothing. Then the rest is bad. After the end all is gone, but the CRC was good."""
        for n in (0, 1):
            first, end, seen = self.outcomes(n); order = []
            for at, frames, good in seen:
                if frames == [(self.WHOLE, False)] and good: kind = 0
                elif len(frames) == 1 and frames[0][1] and self.WHOLE.endswith(frames[0][0]) and not good: kind = 1
                elif frames == [] and good: kind = 2
                else: self.fail((at, frames, good))
                if not order or order[-1][0] != kind: order.append((kind, at))
            self.assertEqual([k for k, _ in order], [0, 1, 2])
            self.assertLessEqual(abs(order[1][1] - first), 12); self.assertLessEqual(abs(order[2][1] - end), 24)

    def test_a_streamed_frame_stays_whole(self):
        """In stream mode every byte is out at once, so a drop does nothing."""
        for n in (0, 1):
            for at, frames, good in self.outcomes(n, stream=1)[2]: self.assertEqual((frames, good), ([(self.WHOLE, False)], 1), at)


def hear(line, half):
    """One CAN level per clock in. Out: for each frame the clocks in which its first and last bit are
    sampled, its bytes, and if it broke the stuffing rule. The bus was idle for long before."""
    point, quarter, full = half + half // 2, half // 2, 2 * half
    phase, before, last, moved, quiet = 0, 1, 1, False, 99
    out, bits = [], None
    for t, level in enumerate(line):
        falls = before and not level; before = level
        if falls and bits is None and quiet >= 10: phase, moved = 0, True
        elif phase == point:
            idle, quiet, moved = quiet >= 10, quiet + 1 if level else 0, False
            if bits is None:
                if idle and not level: bits, run, start, size, broken, ended = [0], 1, t, 0, False, False
            else:
                stuffing = run == 5
                run = run + 1 if level == last else 1
                if stuffing: broken = run == 6; ended = broken or size == len(bits)
                else:
                    bits.append(level); long = len(bits) > 13 and bits[13]
                    if len(bits) == (39 if long else 19):
                        count = 0 if bits[32 if long else 12] else min(8, can.number(bits[-4:]))
                        body = len(bits) + 8 * count; size = body + 15
                    ended = size == len(bits) and run != 5
                if ended:
                    kept = [0] * 5 + bits[:14] + [0] * 4 * bool(long) + bits[14:body if size else None]
                    out.append((start, t, bytes(can.number(kept[k:k + 8]) for k in range(0, len(kept) - 7, 8)), broken))
                    bits = None
            last = level
        elif falls and last and not moved:
            phase, moved = 0 if phase > point else phase - min(phase, quarter), True
        phase = (phase + 1) % full
    return out


def restless(rng, half):
    """The levels of some CAN frames. Falling edges come early or late and ring, and there are short pulses.
    The start bit rings too: on an idle bus every falling edge restarts the clock, up to the first sample."""
    line = [1] * (half * 26)
    for _ in range(4):
        ext = rng.randrange(2); size = rng.randrange(3)
        frame = can.stuffed(can.frame_bits(rng.getrandbits(29 if ext else 11), bool(ext), False, size, rng.randbytes(size)))
        worst, period = rng.choice([half // 4, half // 2, half * 3 // 4]), 2 * half
        rings, pulses = rng.random() < 0.7, rng.random() < 0.3
        wave = [b for b in [1, *frame] for _ in range(period)] + [1] * (period * rng.choice([9, 10, 11, 12, 20]))
        for k, (a, b) in enumerate(zip([1, 1, *frame], [1, *frame, 1])):
            if a == b: continue
            at = k * period; move = rng.randint(-worst, worst) if k > 1 else 0
            for i in range(min(at, at + move), max(at, at + move)): wave[i] = b if move < 0 else a
            if rings and rng.randrange(2):             # the line bounces once or twice after an edge
                i = at + move
                for _ in range(rng.randrange(1, 3)):
                    i += rng.randrange(1, half // 2); long = rng.randrange(1, 5); wave[i:i + long] = [a] * long; i += long
        if pulses:
            for _ in range(3): i = rng.randrange(len(wave) - 9); wave[i:i + 3] = [1 - wave[i]] * 3
        line += wave
    return line + [1] * (half * 26)


def bus_chip(n, write, line, half):
    """A chip with a CAN program on channel n. Only the unit drives pin 0."""
    a = Asm(); a.set(0x10, 0, 0x10); write(a)
    b = Board(*((None, line) if n else (line, None)))
    b.load(n, a.build(), config(half, can=1, split=1, idle=1, a=(15, can.POLY, 0), b=(15, can.POLY, 0))); b.start(n)
    return b


@needs_tools
class Edges(unittest.TestCase):
    """The bit clock of a CAN listener under edges that no good bus has, against `hear`."""
    def check(self, n, seeds, half):
        def write(a):
            a.label("w"); a.event("in_frame", 1, 4095, "w"); a.set(0x10, 0x10, 0x10)
            a.label("e"); a.event("in_frame", 0, 4095, "e"); a.set(0x10, 0, 0x10); a.frame("commit", "ack"); a.goto("w")
        met = [0, 0]
        for seed in seeds:
            line, begin, log = restless(random.Random(seed), half), [1 << 40], []

            def level(t, drive):
                log.append(drive[0] >> 4 & 1); k = t - begin[0]
                return (line[k] if 0 <= k < len(line) else 1) << 2
            b = bus_chip(n, write, level, half); begin[0] = b.t; first = len(log)
            for _ in range(len(line)): b.tick()
            marks = log[first:]; rise, fall = ([i for i in range(1, len(marks)) if marks[i] == v != marks[i - 1]] for v in (1, 0))
            want = hear(line, half)
            self.assertEqual((len(rise), len(fall)), (len(want), len(want)), seed)
            for (start, end, _, _), r, f in zip(want, rise, fall):
                self.assertIn(r - start, self.UP, seed); self.assertIn(f - end, self.DOWN, seed)
            self.assertEqual(read(b.port(n)), [w[2:] for w in want if w[2]], seed); b.close()
            for w in want: met[w[3]] += 1
        self.assertGreater(min(met), 9)                # good and broken frames both came
    UP, DOWN = range(4, 9), range(4, 11)

    def test_on_a(self): self.check(0, range(50), 30)
    def test_on_b(self): self.check(1, range(100, 150), 30)
    def test_at_other_rates(self):
        for n, half in enumerate((12, 57)): self.check(n, range(200, 230), half)


@needs_tools
class Wrong(unittest.TestCase):
    """The chip sends a frame, and hears one wrong bit, at every place."""
    HALF = 15

    def send(self, n, frame, k):
        """Bit k is heard upside down. Gives the clocks from the start of that bit to the unit's last
        driven clock and to event 0, and then the events under, rx_err and in_frame."""
        def write(a):
            a.label("w"); a.event("tx_ready", 1, 4095, "w"); a.frame(send=True, payload=True, crc=1)
            a.label("d"); a.event("rx_done", 1, 4095, "d"); a.set(0x10, 0x10, 0x10); a.halt()
        driven, done = [], []

        def level(t, drive):
            if drive[1] & 1: driven.append(t)
            if drive[0] & 0x10: done.append(t)
            v = drive[0] & 1 if drive[1] & 1 else 1
            return (v ^ (bool(driven) and (t - driven[0]) // (2 * self.HALF) == k)) << 2
        b = bus_chip(n, write, level, self.HALF); p = b.port(n); raw = can.pack(*can.as_sent(frame))
        for i, byte in enumerate(raw): p.push(byte, last=i == len(raw) - 1)
        for _ in range(200 * 2 * self.HALF):
            if not done: b.tick()
        self.assertTrue(done, "event 0 never came")
        for _ in range(2 * self.HALF): b.tick()        # a good last bit is still being driven
        start = driven[0] + 2 * self.HALF * k
        out = driven[-1] - start, done[0] - start, p.event("under"), p.event("rx_err"), p.event("in_frame"); b.close()
        return out

    def check(self, frame):
        """A high bit lost before the end of the header is a lost arbitration, but for a stuffed bit.
        Any other wrong bit is an error at once. The unit lets go in both cases."""
        plain = can.frame_bits(*frame); sent, place, run = can.stuffed(plain), 0, 0
        point = self.HALF + self.HALF // 2
        for k, bit in enumerate(sent):
            stuffing = run == 5; run = run + 1 if k and sent[k - 1] == bit else 1
            lost = bit and not stuffing and place < (39 if frame[1] else 19)
            place += not stuffing
            for n in (0, 1):
                release, done, *events = self.send(n, frame, k)
                self.assertIn(release, range(point, point + 5), (k, n)); self.assertEqual(events, [1, 1, 0], (k, n))
                if lost: self.assertGreater(done, 5 * 2 * self.HALF, (k, n))     # six high bits on a silent bus end it later
                else: self.assertIn(done, range(point + 3, point + 10), (k, n))
        release, done, *events = self.send(0, frame, len(sent) + 5)
        self.assertEqual((release + 1, events), (-5 * 2 * self.HALF, [0, 0, 0]))

    def test_base_frame(self): self.check((0x5A3, False, False, 2, b"\x0f\xa5"))
    def test_extended_frame(self): self.check((0x0ABCDE1F, True, False, 1, b"\x81"))
    def test_long_runs(self): self.check((0x7C0, False, False, 1, b"\xff"))


if __name__ == "__main__":
    unittest.main()
