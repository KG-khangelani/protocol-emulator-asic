"""An edge recorder with exact time stamps, and an infrared transmitter with its own carrier.

recorder(pin). Listens to any of the eight pins, also to one that the other channel
drives. Every change of the pin puts a record into the receive queue. Times are the
free 24-bit clock counter, which both channels share.

    Three bytes: low, middle and high byte of the counter. The mark of the second byte is
    the new level. The mark of the third says that edges were lost: then all times are 0,
    and the recorder starts afresh when half of the queue is free.
    One marked byte: the low byte alone. It comes less than 256 clocks after the record
    before it, and the level is the other one.

`Edges` turns the bytes back into (clock, level). The counter wraps every 0.28 s, so
after a longer silence the host has to add its own clock, good to 0.1 s.

infrared(). Pin 3 drives an infrared LED, high for a third of each carrier period. A
queued byte is one time: bit 7 is 1 for light, bits 6 to 0 count carrier periods of
26.3 us. Longer times take several bytes. The end mark sends one marked 0 to the host.
No nested loop is needed: each bit of the count has its own loop.

Independent: `Remote` and `Eye` make signals from the numbers of the NEC format and of a
usual 38 kHz receiver module. They share nothing with the programs.
"""
from experiments.two_channel.streams import CLOCK, QUIET, Stream

US = CLOCK / 1e6
LED = 3                                # the transmitter's pin
CARRIER = 38000


# ------------------------------------------------------------------- recorder
def recorder(pin=2, near=250):
    """near: how long to wait for an edge that needs one byte only, at most 250 clocks."""
    a = Stream()

    def short(level):
        a.wait_pin(pin, level, near, f"far{level}"); a.give("full", "clock0", last=True)

    def far(level):
        """After three bytes the next edge has its own copy of the short wait, to save a jump."""
        a.label(f"far{level}"); a.wait_pin(pin, level, 65535, f"far{level}")
        a.give("full", "clock0"); a.give("full1", "clock1", last=level); a.give("full2", "clock2")
        short(1 - level)
        if level: a.goto("rise")
    a.label("start"); a.test(pin, 1, "far1")
    far(0)
    a.label("fall"); short(0); a.label("rise"); short(1); a.goto("fall")
    far(1)
    a.label("full"); a.give(None, "value", 0)
    a.label("full1"); a.give(None, "value", 0)
    a.label("full2"); a.give(None, "value", 0, last=True)
    a.label("half"); a.event("rx_half", 0, 4095, "half"); a.goto("start")
    return a.build(), QUIET, {}


class Edges:
    """The host's side. `list` holds (clock, new level) of every edge, and None where some were lost."""
    def __init__(self): self.list, self.part, self.now, self.level = [], [], None, None

    def feed(self, byte, mark, when=None):
        """when: about the clock at which the byte was read, if the host has such a clock."""
        if mark and not self.part:
            self.now += (byte - self.now) & 255; self.level ^= 1
        else:
            self.part.append((byte, mark))
            if len(self.part) < 3: return
            (low, _), (mid, self.level), (high, lost) = self.part; self.part = []
            if lost: self.list.append(None); return
            # The three bytes were read in three clocks. Take back a carry that came in between.
            mid = mid - (low == 255) & 255
            high = high - (mid == 255 and low >= 254) & 255
            at = low | mid << 8 | high << 16
            if when is not None: self.now = when - (when - at & 0xFFFFFF)
            else: self.now = at if self.now is None else self.now + (at - self.now & 0xFFFFFF)
        self.list.append((self.now, self.level))

    def all(self, items):
        for byte, mark in items: self.feed(byte, mark)
        return self.list


def pulses(edges, level=1):
    """(start, width, period) of every whole pulse. The last one has no period."""
    out = []
    for k in range(len(edges) - 1):
        if edges[k][1] == level:
            after = edges[k + 2][0] - edges[k][0] if k + 2 < len(edges) else None
            out.append((edges[k][0], edges[k + 1][0] - edges[k][0], after))
    return out


# -------------------------------------------------------------------- infrared
def infrared(period=round(CLOCK / CARRIER), light=None):
    """A mark or space is at most 16 clocks (0.3 us) longer than its number of periods."""
    a = Stream(); m = 1 << LED; light = light or period // 3
    a.set(m, 0, m)
    a.label("next"); a.take(0)
    for n in (64, 32, 16, 8, 4, 2, 1):
        a.match(3, n, f"no{n}", bits=n)
        a.loop(n, f"no{n}")
        a.set_tx0(m, m, "high"); a.w(light - 1); a.set(m, 0, m); a.w(period - light - 1)     # bit 7 of TX0 is pin 3
        a.label(f"no{n}")
    a.event("took_last", 1, 0, "next"); a.give(None, "value", 0, last=True); a.goto("next")
    return a.build(), QUIET, {}


def times(widths_, carrier=CARRIER):
    """Queue bytes for light and dark times in turn, in microseconds."""
    out = bytearray()
    for k, us in enumerate(widths_):
        n = round(us * carrier / 1e6)
        while n: part = min(n, 127); out.append((k & 1 ^ 1) << 7 | part); n -= part
    return bytes(out)


def widths(edges, active, join=0):
    """Light and dark times in turn, in microseconds. Dark times up to `join` us belong to the light
    around them. That removes a carrier, and adds the dark end of its last period."""
    out = []
    for x, y in zip(edges, edges[1:]):
        us, light = (y[0] - x[0]) / US, x[1] == active
        if out and (out[-1][0] == light or not light and us <= join): out[-1][1] += us
        elif light or out: out.append([light, us])
    return [us for _, us in out]


NEC = 562.5                            # one unit in microseconds


def nec(times_, tolerance=0.2):
    """(address, command) of an NEC frame, "repeat", or None. The input is light and dark times in turn."""
    def like(us, units): return abs(us - units * NEC) < tolerance * units * NEC + 60
    t = times_
    if len(t) >= 3 and like(t[0], 16) and like(t[1], 4) and like(t[2], 1): return "repeat"
    if len(t) < 67 or not (like(t[0], 16) and like(t[1], 8)): return None
    value = 0
    for k in range(32):
        light, dark = t[2 + 2 * k], t[3 + 2 * k]
        if not like(light, 1) or not (like(dark, 1) or like(dark, 3)): return None
        value |= like(dark, 3) << k
    address, not_a, command, not_c = value.to_bytes(4, "little")
    return (address, command) if address ^ not_a == command ^ not_c == 255 else None


# ---------------------------------------------------------------- independent signals
def nec_frame(address, command):
    """Light and dark times in microseconds, as in the data sheets of the usual remote controls."""
    value = address | (address ^ 255) << 8 | command << 16 | (command ^ 255) << 24
    return [9000, 4500] + [x for k in range(32) for x in (562.5, 1687.5 if value >> k & 1 else 562.5)] + [562.5]


class Pulses:
    """A pin that changes at given clocks. `rest` is its level before the first change."""
    def __init__(self, changes=(), pin=2, rest=0): self.changes, self.pin, self.at, self.level = list(changes), 1 << pin, 0, rest

    def __call__(self, t, drive):
        while self.at < len(self.changes) and self.changes[self.at] <= t: self.at += 1; self.level ^= 1
        return self.pin * self.level


class Remote(Pulses):
    """The output of an infrared receiver that hears a remote control: low while there is light."""
    def __init__(self, widths_, pin=2): super().__init__((), pin, 1); self.widths = widths_

    def press(self, start):
        """Gives the clock at which all is over."""
        self.changes, self.at = [start], 0
        for us in self.widths: start += us * US; self.changes.append(start)
        return int(start)


class Eye:
    """A 38 kHz receiver module looking at one pin. Low after ten periods of carrier, high again when
    the carrier has been away for ten periods. Its input is pin `led` of the channel, its output pin `out`."""
    def __init__(self, led, out):
        self.led, self.out = led, 1 << out
        self.was, self.rose, self.count, self.level = 0, -1 << 30, 0, 1
        self.long = int(12 * CLOCK / CARRIER)

    def __call__(self, t, drive):
        light = drive[0] >> self.led & 1
        if light and not self.was:
            gap, self.rose = t - self.rose, t
            self.count = self.count + 1 if abs(gap * CARRIER / CLOCK - 1) < 0.08 else 0
            if self.count >= 10: self.level = 0
        elif t - self.rose > self.long: self.level, self.count = 1, 0
        self.was = light
        return self.out * self.level
