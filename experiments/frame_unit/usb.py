"""Low-speed USB device: chip firmware, a controller, and an independent USB host.

The bus host below shares no code with the chip. It builds waveforms from the
USB 2.0 rules, samples the reply by time, and uses its own CRC routines.
"""
import random
from fractions import Fraction

from experiments.frame_unit.chip import Asm, Chip, config

CLOCK = 60_000_000
BIT = Fraction(40)
OUT, IN, SETUP, DATA0, DATA1, ACK, NAK, STALL = 0xE1, 0x69, 0x2D, 0xC3, 0x4B, 0xD2, 0x5A, 0x1E


TURN = 160      # clocks from the end of a packet to a reply, beyond the fixed path


def firmware():
    """Endpoint 0 of a low-speed device.

    f0: next IN data is DATA1. f1: next OUT data is DATA1. f2: last accepted packet was a SETUP.
    f3: bus reset seen, until the next SETUP. host: send an empty packet. host2: answer STALL.
    While received bytes wait for the controller, IN and OUT get NAK. So a controller that
    flushes old replies before it takes the last SETUP byte can never answer with stale data.
    """
    a = Asm()

    def addressed():
        """Token for this address and endpoint 0, with a good CRC5."""
        a.event("crc_b", 1, 0, "drop"); a.match(1, None, "drop"); a.match(2, 0, "drop", 0x07)

    a.label("drop"); a.frame("drop", "ack")
    a.label("idle"); a.event("rx_done", 1, 4095, "quiet")
    a.label("packet"); a.event("rx_err", 0, 0, "drop")
    a.match(0, IN, "not_in"); addressed()
    a.frame("drop", "ack"); a.wait(TURN)
    a.event("rx_empty", 1, 0, "nak")
    a.event("host2", 0, 0, "stall")
    a.event("tx_ready", 1, 0, "no_data")
    a.event("f0", 0, 0, "in1")
    a.frame(send=True, head=DATA0, payload=True, crc=1); a.goto("sent")
    a.label("in1"); a.frame(send=True, head=DATA1, payload=True, crc=1)
    a.label("sent"); a.event("tx_busy", 0, 4095, "sent")
    a.event("in_frame", 1, 1200, "resend"); a.event("rx_done", 1, 1200, "resend")
    a.event("rx_err", 0, 0, "resend"); a.match(0, ACK, "resend")
    a.frame("drop", "ack", "tx_commit", flip=[0]); a.goto("idle")
    # Not an ACK. Keep the packet: it may be the host's retry.
    a.label("resend"); a.frame("tx_rewind"); a.goto("idle")

    a.label("no_data"); a.event("host", 1, 0, "nak")
    a.event("f0", 0, 0, "empty1")
    a.frame(send=True, head=DATA0, crc=1); a.goto("sent0")
    a.label("empty1"); a.frame(send=True, head=DATA1, crc=1)
    a.label("sent0"); a.event("tx_busy", 0, 4095, "sent0")
    a.event("in_frame", 1, 1200, "idle"); a.event("rx_done", 1, 1200, "idle")
    a.event("rx_err", 0, 0, "idle"); a.match(0, ACK, "idle")
    a.frame("drop", "ack", "host_clear", flip=[0]); a.goto("idle")

    a.label("stall"); a.frame(send=True, head=STALL); a.goto("finish")
    a.label("nak"); a.frame(send=True, head=NAK)
    a.label("finish"); a.event("tx_busy", 0, 4095, "finish"); a.goto("idle")

    def body(name):
        """Wait for the data packet. The longest one can take more than one full wait."""
        a.event("in_frame", 1, 1200, "drop")
        a.event("rx_done", 1, 4095, name + "_long"); a.goto(name + "_got")
        a.label(name + "_long"); a.event("rx_done", 1, 4095, "drop")
        a.label(name + "_got"); a.event("rx_err", 0, 0, "drop")
        a.match(0, 0x43, "packet", 0x77)           # no data packet: the token was repeated

    a.label("not_in"); a.match(0, SETUP, "not_setup"); addressed()
    a.frame("drop", "ack"); body("setup"); a.event("crc_a", 1, 0, "drop"); a.match(0, DATA0, "drop")
    a.frame("commit", "ack", "host_clear", raise_=[0, 1, 2], lower=[3]); a.goto("reply")

    a.label("not_setup"); a.match(0, OUT, "drop"); addressed()
    a.event("rx_empty", 1, 0, "full")
    a.frame("drop", "ack", lower=[2]); body("out"); a.event("crc_a", 1, 0, "drop")
    a.event("host2", 0, 0, "refuse")
    a.match(0, DATA0, "is1")
    a.event("f1", 0, 0, "repeat"); a.goto("keep")
    a.label("is1"); a.match(0, DATA1, "drop")
    a.event("f1", 1, 0, "repeat")
    a.label("keep"); a.frame("commit", "ack", flip=[1]); a.goto("reply")
    a.label("repeat"); a.frame("drop", "ack")      # already taken, acknowledge again
    a.label("reply"); a.wait(TURN); a.frame(send=True, head=ACK); a.goto("finish")
    # The controller has not read the last packet, so this one may not fit. Its CRC is not needed.
    a.label("full"); a.frame("drop", "ack"); body("full")
    a.frame("drop", "ack"); a.wait(TURN); a.goto("nak")
    a.label("refuse"); a.frame("drop", "ack"); a.wait(TURN); a.goto("stall")

    # Both lines low at seven moments over 6 us is a bus reset. The spacings avoid
    # multiples of a bit, so edges cannot imitate it. Any packet ends the check at once.
    a.label("quiet")
    for k, gap in enumerate((0, 61, 67, 53, 71, 59, 66)):
        if gap:
            a.event("rx_done", 1, gap, f"low{k}"); a.goto("packet")
        a.label(f"low{k}"); a.wait_pin(0, 0, 0, "idle"); a.wait_pin(1, 0, 0, "idle")
    a.frame("drop", "ack", raise_=[3], lower=[0, 1, 2]); a.goto("idle")
    return a.build()


CFG = config(20, stuff=1, skip=1, hold=1, sync=0x80,
             a=(16, 0xA001, 0xB001), b=(5, 0x14, 0x06))


# ------------------------------------------------------------ independent host
def crc_bits(bits, poly, width):
    """MSB-first textbook division, as printed in the USB specification."""
    r = (1 << width) - 1
    for b in bits:
        top = r >> (width - 1) & 1
        r = (r << 1) & ((1 << width) - 1)
        if top ^ b: r ^= poly
    r ^= (1 << width) - 1
    return [r >> i & 1 for i in range(width - 1, -1, -1)]


def lsb(value, n): return [value >> i & 1 for i in range(n)]


def token(pid, address, endpoint):
    f = lsb(address, 7) + lsb(endpoint, 4)
    return lsb(pid, 8) + f + crc_bits(f, 0b00101, 5)


def data(pid, body):
    f = [b for x in body for b in lsb(x, 8)]
    return lsb(pid, 8) + f + crc_bits(f, 0x8005, 16)


def cells(bits):
    """Line states J, K and 0, including SYNC, stuffing and the end of packet."""
    state, out, ones = "J", [], 0
    for b in [0] * 7 + [1] + bits:
        if ones == 6:
            state = "K" if state == "J" else "J"; out.append(state); ones = 0
        if b: ones += 1
        else: state = "K" if state == "J" else "J"; ones = 0
        out.append(state)
    if ones == 6:
        out.append("K" if state == "J" else "J")
    return out + ["0", "0", "J"]


PINS = {"J": 0b10, "K": 0b01, "0": 0b00}      # {D-, D+}; low speed idles with D- high


class Bus:
    def __init__(self, rng=None):
        self.start, self.states, self.period, self.jitter = 0, [], BIT, []
        self.log, self.rng, self.reset = [], rng, False
        self.fights, self.stretch = 0, 0       # stretch: extra clocks in the last cell before SE0

    def send(self, t, bits, period=BIT, jitter=0, mutate=None):
        self.states = cells(bits)
        if mutate: self.states = mutate(self.states)
        self.start, self.period = t, period
        self.jitter = [self.rng.uniform(-jitter, jitter) if self.rng else 0 for _ in self.states] + [0]
        return t + int(period * len(self.states)) + 1 + self.stretch

    def __call__(self, t, drive):
        value, oe = drive
        chip_state = value & 3 if oe & 3 == 3 else None
        host = None
        if self.reset: host = "0"
        elif self.states:
            x = t - self.start
            end = (len(self.states) - 3) * self.period
            if self.stretch and x >= end: x = max(end - 1, x - self.stretch)
            i = int(x / self.period)
            if 0 <= i < len(self.states):
                # jitter moves the boundary at the start of each cell
                if x < i * self.period + self.jitter[i]: i = max(i - 1, 0)
                elif i + 1 < len(self.states) and x >= (i + 1) * self.period + self.jitter[i + 1]: i += 1
                host = self.states[i]
        if host and chip_state is not None: self.fights += 1
        level = PINS[host] if host else chip_state if chip_state is not None else 0b10
        self.log.append(None if chip_state is None else chip_state)
        return level


def decode(log):
    """Read one packet the chip drove. Returns first driven clock and bits."""
    names = {v: k for k, v in PINS.items()}
    first = next((i for i, x in enumerate(log) if x is not None), None)
    if first is None: return None, None
    end = next(i for i in range(first, len(log) + 1) if i == len(log) or log[i] is None)
    n = (end - first) / float(BIT)
    assert abs(n - round(n)) < 0.05, n
    s = [names.get(log[first + int((k + 0.5) * BIT)], "?") for k in range(round(n))]
    assert s[-3:] == ["0", "0", "J"], s
    bits, last, ones = [], "J", 0
    for x in s[:-3]:
        assert x in "JK", s
        b = int(x == last); last = x
        if ones == 6:
            assert b == 0, "missing stuffed bit"; ones = 0; continue
        ones = ones + 1 if b else 0
        bits.append(b)
    assert bits[:8] == [0] * 7 + [1]
    return first, bits[8:]


def byte(bits): return sum(b << i for i, b in enumerate(bits))


class Host:
    """Issues transactions and checks the reply window and every reply bit."""
    def __init__(self, seed=1, jitter=0, period=BIT):
        self.rng = random.Random(seed)
        self.bus = Bus(self.rng)
        self.chip = Chip(self.bus)
        self.chip.load(firmware(), CFG, tx1=0)
        self.jitter, self.period, self.gaps = jitter, period, []
        self.idle(400)

    def idle(self, n):
        for _ in range(n): self.chip.tick()

    def packet(self, bits, mutate=None):
        end = self.bus.send(self.chip.t + 2, bits, self.period, self.jitter, mutate)
        self.idle(end - self.chip.t)
        return end - int(self.period)       # start of the closing J

    def reply(self, since, limit=18):
        """Wait up to `limit` bit times for a packet."""
        mark = len(self.bus.log)
        while len(self.bus.log) - mark < limit * BIT and self.bus.log[-1] is None: self.idle(1)
        if self.bus.log[-1] is None: return None
        begin = len(self.bus.log) - 1
        gap = (self.chip.t - 1 - since) / float(BIT)
        self.gaps.append(gap)
        assert 2 <= gap <= 6.5, gap
        while self.bus.log[-1] is not None: self.idle(1)
        return decode(self.bus.log[begin:])[1]

    def setup(self, address, body, mutate=None):
        self.packet(token(SETUP, address, 0)); self.idle(100)
        r = self.reply(self.packet(data(DATA0, body), mutate))
        self.idle(100)
        return r and byte(r)

    def out(self, address, pid, body, mutate=None):
        self.packet(token(OUT, address, 0)); self.idle(100)
        r = self.reply(self.packet(data(pid, body), mutate))
        self.idle(100)
        return r and byte(r)

    def get(self, address, ack=True, endpoint=0, mutate=None):
        r = self.reply(self.packet(token(IN, address, endpoint), mutate))
        if r is None: return None
        pid = byte(r[:8])
        if pid in (NAK, STALL):
            assert len(r) == 8; self.idle(100); return pid, b""
        body = [byte(r[i:i + 8]) for i in range(8, len(r) - 16, 8)]
        assert r == data(pid, body), "bad data packet"
        if ack: self.idle(120); self.packet(lsb(ACK, 8))
        self.idle(1400 if not ack else 100)
        return pid, bytes(body)


DEVICE = bytes([18, 1, 0x10, 1, 0, 0, 0, 8, 9, 0x12, 1, 0, 0, 1, 0, 0, 0, 1])


class Controller:
    """The microcontroller next to the chip. It sees bytes, never line states."""
    def __init__(self, chip): self.chip, self.queue, self.address = chip, b"", None

    def take(self):
        c, out = self.chip, []
        while c.rx_count():
            if c.event("f2") and c.look(10) >> 2 & 1:     # last byte of a SETUP: drop old replies first
                c.command(6); c.command(5); c.command(8)
            b, last = c.pop(); out.append(b)
            if last: break
        return bytes(out)

    def bus_reset(self):
        """Event f3 is set: return to address 0 and drop everything old. The chip keeps
        its address until this is done. USB allows 10 ms after the reset ends."""
        c = self.chip
        c.command(6); c.command(5); c.command(8); c.push(0, alt=True)
        while c.rx_count(): c.pop()

    def answer(self, body):
        c = self.chip
        for i, b in enumerate(body): c.push(b, last=i == len(body) - 1)
        if not body: c.command(4)


def enumerate_device(h, address=5):
    """Reset, read the device descriptor, set the address, then read it again."""
    c, mcu = h.chip, Controller(h.chip)
    h.bus.reset = True; h.idle(12000); h.bus.reset = False; h.idle(200)
    assert c.event("f3")

    def read_descriptor(at):
        req = bytes([0x80, 6, 0, 1, 0, 0, 18, 0])
        assert h.setup(at, req) == ACK
        got = mcu.take()
        assert got[0] == DATA0 and got[1:9] == req and len(got) == 11 and c.event("f2")
        assert h.get(at)[0] == NAK                    # nothing queued yet
        full, pid = b"", DATA1
        for i in range(0, 18, 8):
            mcu.answer(DEVICE[i:i + 8])
            if i == 8:                                # lose one acknowledgement
                assert h.get(at, ack=False) == (pid, DEVICE[8:16])
            r = h.get(at)
            assert r[0] == pid, r
            full += r[1]; pid ^= DATA0 ^ DATA1
        assert full == DEVICE
        assert h.out(at, DATA1, b"") == ACK           # status stage
        assert mcu.take() == bytes([DATA1, 0, 0])
    read_descriptor(0)
    req = bytes([0, 5, address, 0, 0, 0, 0, 0])
    assert h.setup(0, req) == ACK
    assert mcu.take()[1:9] == req
    mcu.answer(b"")
    assert h.get(0) == (DATA1, b"")
    c.push(address | 0, alt=True)
    h.idle(100)
    assert h.get(0) is None                           # the old address is silent
    read_descriptor(address)
    return h


if __name__ == "__main__":
    print(len(firmware()), "words")
    h = enumerate_device(Host())
    print("enumerated", h.chip.t, "clocks; reply gaps", min(h.gaps), max(h.gaps), "fights", h.bus.fights)
