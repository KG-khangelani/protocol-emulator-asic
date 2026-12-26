"""I2S for one channel: a stereo transmitter that makes the clocks, and a receiver that follows them.

Pins: 0 SCK, 1 WS (low is left), 2 SD. Pin 3 only satisfies the shift words. No program here
drives it. High bit first, one SCK after the edge of WS.

A stereo sample is one frame in a queue: left, right, high byte first, 2 or 3 bytes each, and
the last byte marked.

Transmitter: SCK and WS never stop. If no whole sample waits when the next one is due, SD stays
low for a sample, so the two sides never swap. Flag f0 (event 12) is up during such a gap. Each
gap leaves a frame of six bytes for the host: the clock counter at its start and at its end, low
byte first. The time before the first sample is the first gap. The host must read before ten
gaps have piled up. The mean rate is exact for 32, 48 and 96 kHz, and 32 ppm high for 44.1 kHz.
Periods of SCK differ by at most two clocks. 88.2 kHz is 335 ppm low and needs slots of 16 or
24 bits. 192 kHz does not fit.

Receiver: slots may be longer than a sample. If samples are lost, the queue gets a frame that is
longer than a sample, and its last byte says why: LATE the host left the queue half full,
MISPLACED a WS edge inside a sample, STOPPED no SCK edge for 65 us. It goes on at the next left
sample. SCK may be as fast as 7.5 MHz.

Independent: `listen` and `Source` below are written from the I2S bus specification.
"""
from experiments.two_channel.streams import CLOCK, QUIET, Stream

SCK, WS, SD, SPARE = 0, 1, 2, 3
C, W, D = 1 << SCK, 1 << WS, 1 << SD
LATE, MISPLACED, STOPPED = 0xE1, 0xE2, 0xE3


def rate(wanted):
    """The rate on the wire. The mean length of a sample is a whole number of half clocks."""
    return 2 * CLOCK / round(2 * CLOCK / wanted)


def spread(bits, clocks):
    """Bit lengths that differ by one clock: (times, lengths inside a loop, lengths after it)."""
    short, extra = divmod(clocks, bits)
    def lengths(n, longer): return [short] * (n - longer) + [short + 1] * longer
    ways = [((bits - tail) // body, lengths(body, e), lengths(tail, extra - (bits - tail) // body * e))
            for body in range(1, 5) for tail in range(1, 9) if (bits - tail) % body == 0
            for e in range(body + 1) if 0 <= extra - (bits - tail) // body * e <= tail]
    return min(ways, key=lambda way: len(way[1]) + len(way[2]))


def transmitter(bits=16, slot=None, wanted=48000):
    """Samples of 16 or 24 bits in slots of `slot` bits. The other bits of a slot are low."""
    slot = slot or (16 if bits == 16 else 32)
    halves = round(2 * CLOCK / wanted)
    odd = halves % 2                             # then every second sample is one clock longer
    edge = [round(k * (halves // 2) / (2 * slot)) for k in range(2 * slot + 1)]
    sound = [(8, True)] * (bits // 8) + [(slot - bits, False)] * (slot > bits)
    silence = [(slot, False)]
    a = Stream()

    def plan(pieces):
        """(WS in it, WS in its last bit, is data, loop count, bit lengths in the loop, after it)."""
        k = 0
        for ws in (0, 1):
            for n, data in pieces:
                k += n
                yield ws, ws ^ (k % slot == 0), data, *spread(n, edge[k] - edge[k - n])

    def fill(t, high, end, *words):
        """From clock t of a bit to `end`: SCK rises at `high`, and one-clock `words` go as early as they can."""
        words = list(words)
        while t < end or words:
            if t == high: a.set(C, C, C); t += 1
            elif words: words.pop(0)(); t += 1
            else:
                stop = high if t < high else end
                a.w(stop - t); t = stop
        assert t == end, "too fast for this program"

    def low(ws, data):
        if data: a.drive(SD, SPARE, mask=C | W, value=ws * W)
        else: a.set(C | W | D, ws * W, C | W | D)

    def bit(n, ws, data, spare=0, *words):
        """One bit of n clocks. The caller has a word for each of the last `spare` clocks."""
        low(ws, data)
        if data: a.sample(SD, SPARE, clocks=n // 2 - 1)
        fill(n // 2 if data else 1, n // 2, n - spare, *words)

    def move(word, *args, **kw):
        """A move that cannot be done is left out. The clocks go on whatever the host does."""
        here = f"after{len(a.words)}"
        word(*args, here, **kw); a.label(here)

    def take(): move(a.take, 0)
    def stamp(last): return [lambda i=i: move(a.give, source=f"clock{i}", last=last and i == 2) for i in range(3)]

    def sample(start, pieces):
        """A stereo sample up to its last bit. Each loop word takes the last clock of the bit before it."""
        a.label(start)
        steps = list(plan(pieces))
        for step, (ws, then, data, times, body, tail) in enumerate(steps):
            a.loop(times, f"{start}{step}")
            for n in body: bit(n, ws, data)
            a.label(f"{start}{step}")
            for n in tail[:-1]: bit(n, ws, data)
            if step + 1 < len(steps): bit(tail[-1], then, data, 1, *[take] * steps[step + 1][2])

    def choose(pieces, other):
        """The low half of the last bit, and what comes after it. An open shift may stay open: the
        next word that shifts comes after a jump."""
        low(0, pieces[-1][1])
        if odd:
            a.frame(flip=(1,))
            a.event("f1", 1, 0, f"{other} even"); a.w(1); a.label(f"{other} even")
        a.event("tx_ready", 1, 0, other)

    def rest(pieces, spare, *words):
        """The last bit after that choice. Three clock bytes in a row go before the rising edge."""
        now, n = 4 if odd else 2, list(plan(pieces))[-1][-1][-1]
        fill(now, max(n // 2, now + 3), n - spare, *words)

    a.set(C | W | D, 0, C | W | D)
    a.label("gap"); rest(sound, 1, *stamp(False), lambda: a.frame(raise_=(0,)))
    sample("silent", silence); choose(silence, "stay")
    rest(silence, 1, *stamp(True), lambda: a.frame(lower=(0,)), take)
    sample("play", sound); choose(sound, "gap")
    rest(sound, 2, take); a.goto("play")
    a.label("stay"); rest(silence, 2); a.goto("silent")
    return a.build(), QUIET, {}


def receiver(bits=16, stopped=3900):
    """Samples of 16 or 24 bits in slots of any length from there up. No SCK edge for `stopped` clocks is an error.
    SD and WS must hold for 50 ns after the rising edge of SCK, so the source has to change them at the falling edge."""
    a = Stream()

    def rise(to): a.until(SCK, 0, to, stopped); a.until(SCK, 1, to, stopped)
    def shift(): a.v1(f"SHIFT_STEP tx={SPARE} rx={SD} order=msb drive=open_drain payload=TX1")

    a.label("search")
    a.event("rx_half", 0, 4095, "search")
    a.until(WS, 1, "search"); a.until(WS, 0, "search")
    rise("search")                               # the last bit of a right slot
    a.label("sample"); a.event("rx_half", 0, 0, "late")
    for ws in (0, 1):
        for byte in range(bits // 8):
            last, end = byte == bits // 8 - 1, f"byte{ws}{byte}"
            a.loop(8 - last, end)
            rise("stopped"); shift(); a.test(WS, ws, "misplaced")
            a.label(end)
            if last: rise("stopped"); shift()    # WS may change here
            a.give("late", last=last and ws == 1)
        a.test(WS, 1 - ws, f"longer{ws}")
        a.label(f"next{ws}")
    a.goto("sample")
    for ws in (0, 1):
        a.label(f"longer{ws}"); rise("stopped")
        a.test(WS, 1 - ws, f"longer{ws}"); a.goto(f"next{ws}")
    for name, code in (("late", LATE), ("misplaced", MISPLACED), ("stopped", STOPPED)):
        a.label(name); a.loop(bits // 4, f"{name} told")       # with what is there, more than a sample
        a.give(source="value", value=code)
        a.label(f"{name} told"); a.give(source="value", value=code, last=True)
        a.goto("search")
    return a.build(), QUIET, {"tx1": 0xFF}       # all ones keep pin 3 released


# ---------------------------------------------------------------------- host
def counter(three):
    """The clock counter from three bytes that were given one clock apart."""
    b0, b1, b2 = three
    low = b0 | (b1 - (b0 == 255) & 255) << 8
    return low | (b2 - (low >= 0xFFFE) & 255) << 16


def gaps(frames):
    """Clocks of silence in each gap that the transmitter reported, up to 0.28 s."""
    assert all(len(f) == 6 for f in frames), "the host read too late"
    return [counter(f[3:]) - counter(f[:3]) & 0xFFFFFF for f in frames]


# --------------------------------------------------------------- other side
def listen(levels):
    """What a receiver hears, from recorded pins: a list of (side, bits in the slot, value). Raises if a
    limit of the specification does not hold: SCK high and low for 0.35 T, SD and WS stable from 0.2 T
    before the rising edge of SCK to the edge."""
    pins = [bytes(v >> n & 1 for v in levels) for n in range(3)]
    def edges(p):
        out, at = [], 0
        while (at := p.find(1 - p[at], at)) > 0: out.append(at)
        return out
    clock = edges(pins[SCK])
    clock = clock[clock[0] and pins[SCK][clock[0]] == 0:]                   # begin with a rising edge
    ups, downs = clock[::2], clock[1::2]
    period = (ups[-1] - ups[0]) / (len(ups) - 1)
    assert min(d - u for u, d in zip(ups, downs)) >= 0.35 * period, "SCK high is short"
    assert min(u - d for d, u in zip(downs, ups[1:])) >= 0.35 * period, "SCK low is short"
    for name in (WS, SD):
        k = 0
        for at in edges(pins[name]):
            while k < len(ups) and ups[k] < at: k += 1
            assert k == len(ups) or ups[k] - at >= 0.2 * period, f"pin {name} changes at the edge of SCK"
    words, side, bits, value = [], None, 0, 0
    for up in ups:
        ws, value, bits = pins[WS][up], value << 1 | pins[SD][up], bits + 1
        if ws == side: continue
        if words or side is not None: words.append((side, bits, value))
        side, bits, value = ws, 0, 0
    return words[1:]                             # the first slot may have begun earlier


def stereo(words, bits):
    """Whole stereo samples of `bits` bits as bytes, left first. The rest of each slot must be low."""
    words = words[words[0][0]:]
    out = []
    for (side, n, left), (other, m, right) in zip(words[::2], words[1::2]):
        assert (side, other, m) == (0, 1, n) and n >= bits, "slots do not fit"
        extra = n - bits
        assert not (left | right) & (1 << extra) - 1
        out.append(b"".join((v >> extra).to_bytes(bits // 8, "big") for v in (left, right)))
    return out


class Source:
    """Another controller that sends stereo samples. It has its own clock.
    late: clocks from the falling edge of SCK to the change of WS and SD. high: the part of a bit with SCK high.
    Slots count from 0, two for each sample. short: slots without their last bit. stops: {slot: clocks of rest
    before it}."""
    def __init__(self, samples, bits=16, slot=32, rate=48000, late=2.0, high=0.5, phase=0.0, idle=600,
                 short=(), stops={}):
        size, period = bits // 8, CLOCK / rate / (2 * slot)
        line = [(1, 0, 0), (0, 0, 0)]            # (WS, SD, rest before it) of each bit
        for n in range(2 * len(samples)):
            value = int.from_bytes(samples[n // 2][n % 2 * size:][:size], "big") << 64 >> bits
            count, rest = slot - (n in short), stops.get(n, 0)
            for k in range(count):
                line.append((n % 2 ^ (k == count - 1), value >> 63 - k & 1, rest)); rest = 0
        self.levels, before, at = bytearray([W]) * idle, W, phase
        for ws, sd, rest in line:
            now = ws << WS | sd << SD; at += rest
            for level, until in ((before, at + late), (now, at + (1 - high) * period), (now | C, at + period)):
                self.levels += bytes([level]) * (idle + int(until) - len(self.levels))
            before, at = now, at + period
        self.start = None

    def __call__(self, t, drive):
        if self.start is None: self.start = t
        return self.levels[min(t - self.start, len(self.levels) - 1)]

    def done(self, t): return self.start is not None and t - self.start > len(self.levels)
