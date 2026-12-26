"""A low-speed USB host port on one channel, its controller, and an independent mouse to test it.

The chip owns the frame: a keep-alive every millisecond and eight slots for one
transaction each. It sends tokens and data, checks PID, CRC16, handshake and data
toggle, acknowledges, and tries again. The controller owns addresses, toggles and
transfers. `Mouse` is written from USB 2.0 chapters 7 to 9 and shares no code with
the chip, its firmware or its controller.

Transmit queue, one transaction:
    packet 1: command byte, then the two token bytes with their CRC5
    packet 2: the data of a SETUP or OUT. Left out if the command says it is empty
Command bits:
    1:0  0 IN, 1 OUT, 2 SETUP, 3 the line itself (then the command byte is the whole packet)
    2    OUT: no data follows, send an empty packet. Line: reset the bus first
    7, 3 toggle: 0x80 for DATA0, 0x08 for DATA1. For IN it is the toggle to expect
    4    a first NAK is the result. For interrupt endpoints
Receive queue, exactly one packet for each transaction, in order:
    a data packet      PID, data, two CRC bytes. Its CRC and toggle were right
    0xD2 0x5A 0x1E     ACK, NAK, STALL as received
    0x00               no good answer in four tries
    line               the eight pins. Bits 1:0 are 10 for a low-speed device, 00 for none
A NAK is tried 8 times, one bad answer counts like two NAKs. The controller can
queue the same transaction again after any of these limits. Every transaction ends by
itself, so the queue never has to be emptied. If it is, wait two slots (250 us) before
the next byte: a packet that has just started must find the queue empty.
"""
import random

from experiments.frame_unit import usb
from experiments.frame_unit.usb import ACK, CFG, DATA0, DATA1, NAK, SETUP, STALL, TURN
from experiments.two_channel import usb_keyboard
from experiments.two_channel.chip import Asm, Board, turn
from experiments.two_channel.usb_keyboard import FLIP, MS, ONE_BYTE, Desk, Keyboard, Unusable, ask, letters, plug_in

IN, OUT, SET, LINE = 0, 1, 2, 3
EMPTY, RESET, ONCE = 4, 4, 16
SLOT = 7475                  # an eighth of a millisecond, less an eighth of the keep-alive
WINDOW = 24 * 40             # to the end of SYNC. The reply itself may start 17 bits after our packet
STEP = 800                   # data packets are timed in steps of 20 bits
ACK_TIME = 780               # our ACK must be over before the next slot
SHORT, PAD = 2300, 200       # fill the slot after a reply without data, and after every transaction
SETTLE, REST = 6 * 40, 7 * 40   # quiet time after a damaged packet, and more of it if that was data


def firmware(reset=3_030_000):
    """`reset` is the length of a bus reset in clocks: 50 ms and one percent, or less in a simulation.

    f0 to f2: slot of the frame. f3 to f5: tries, a NAK adds one and a bad answer adds two.
    f6, f7: how long the data packet of this slot took, in steps of 20 bits. TX0 and TX1: the command.
    """
    a = Asm()

    def measure(name, event, level, first, late):
        """Wait for the end of a data packet and note its length, so that the slot can be filled up."""
        for k, marks in enumerate((None, dict(raise_=[6]), dict(raise_=[7], lower=[6]), dict(raise_=[6]))):
            if k: a.label(f"{name}{k}"); a.mark(**marks)
            a.event(event, level, first if not k else STEP if k < 3 else 1100, f"{name}{k + 1}" if k < 3 else late)
            if k < 3: a.goto(name + "_end")
        a.label(name + "_end")

    a.label("next")
    for f in range(3): a.frame(flip=[f]); a.event(f"f{f}", 0, 0, "slot")
    a.label("frame"); a.frame(lower=[0, 1, 2])
    a.set(3, 0, 3); a.wait(78); a.set(3, 2, 3); a.wait(38); a.set(3, 2, 0); a.wait(73)

    a.label("slot")
    a.event("tx_ready", 1, 0, "none")
    a.event("rx_half", 0, 0, "rest")                   # always leave room for a result
    a.take(1, "rest"); a.frame("tx_rewind"); a.take(0, "rest")
    a.match(3, LINE, "talk", 3)
    a.match(3, RESET, "show", RESET)
    a.set(3, 0, 3); whole = max(1, -(-reset // 60000))
    a.loop(whole, "end"); a.wait(reset // whole - 1)
    a.label("end"); a.set(3, 2, 0); a.wait(600)
    a.label("show"); a.frame("drop", "ack"); a.give("show", "pins", last=True); a.frame("tx_commit")
    a.match(3, 0, "frame", RESET); a.goto("rest")
    a.label("none"); a.frame(lower=[3]); a.mark(lower=[4, 5])
    a.label("rest"); a.wait(SLOT - 8); a.goto("next")

    a.label("talk"); a.frame("drop", "ack")
    a.match(3, IN, "write", 3)
    a.frame(send=True, head=usb.IN, payload=True)
    a.label("in"); a.event("tx_busy", 0, 4095, "in")
    a.event("in_frame", 1, WINDOW, "in_none")
    a.event("rx_done", 1, ONE_BYTE, "longer")          # a handshake, or nothing good
    a.event("rx_err", 0, 0, "busy"); a.wait(SHORT); a.goto("answer")
    a.label("longer"); measure("in", "rx_done", 1, 45 * 40 - ONE_BYTE, "busy")
    a.event("rx_err", 0, 0, "busy")
    a.match(0, DATA0, "try1"); a.goto("data")
    a.label("try1"); a.match(0, DATA1, "busy")
    a.label("data"); a.event("crc_a", 1, 0, "busy")
    # A disturbance can cut a packet so that the rest looks good: DATA with two zero bytes is a
    # good empty packet. Then the device still sends, and D- goes low before our ACK is due.
    a.wait(90); a.wait_pin(1, 0, TURN - 95, "alone"); a.goto("in_none")
    a.label("alone"); a.frame(send=True, head=ACK)
    a.match(0, None, "old", 0x88)
    a.frame("commit"); a.wait(ACK_TIME); a.goto("done")
    a.label("old"); a.wait(ACK_TIME); a.goto("bad")    # the other toggle: a repeat. Ask again
    a.label("in_none"); a.wait(SHORT - SETTLE - REST)
    # The device may still send. Look twice: six ones in the data are seven quiet bits too.
    a.label("busy"); a.event("quiet", 1, 4095, "noise"); a.wait(SETTLE); a.event("quiet", 1, 0, "busy")
    a.label("noise"); a.frame("ack")                   # forget it: the last try must not take it for a NAK
    # After damaged data it also waits for our ACK. Leave it 16 quiet bits (USB 2.0, 8.7.3). They begin
    # up to two bits after the event, which counts the end of the packet too. PAD is the rest of them.
    a.match(3, IN, "bad", 3); a.wait(REST); a.goto("bad")

    a.label("write"); a.match(3, 0, "whole", EMPTY)
    # Start only when the data packet is complete in the queue.
    a.take(0, "rest"); a.take(0, "rest"); a.event("tx_ready", 1, 0, "later")
    a.frame("tx_rewind"); a.take(0, "rest")
    a.label("whole"); a.match(3, SET, "out", 3)
    a.frame(send=True, head=SETUP, payload=True); a.goto("token")
    a.label("later"); a.frame("tx_rewind"); a.goto("rest")
    a.label("out"); a.frame(send=True, head=usb.OUT, payload=True)
    a.label("token"); a.event("tx_busy", 0, 4095, "token"); a.wait(60)
    a.match(3, 0x80, "one", 0x80)
    for name, pid in (("zero", DATA0), ("one", DATA1)):
        if name == "one": a.label("one")
        a.match(3, 0, name + "_empty", EMPTY)
        a.frame(send=True, head=pid, payload=True, crc=1); a.goto("sending")
        a.label(name + "_empty"); a.frame(send=True, head=pid, crc=1)
        if name == "zero": a.goto("sending")
    a.label("sending"); measure("out", "tx_busy", 0, 55 * 40, "rest")
    a.event("in_frame", 1, WINDOW, "bad"); a.event("rx_done", 1, ONE_BYTE, "busy")
    a.event("rx_err", 0, 0, "busy"); a.wait(145); a.goto("answer")

    def result(name, value):
        """One marked byte. Whatever arrived is dropped just before it, so two answers never give two results."""
        a.label(name); a.frame("drop", "ack"); a.give(name, "value", value, last=True)

    a.label("answer"); a.match(0, NAK, "not_nak")
    a.match(3, 0, "refused", ONCE)
    a.frame(flip=[3]); a.event("f3", 0, 0, "pad"); a.goto("bad")
    a.label("not_nak"); a.match(0, STALL, "not_stall"); result("stalled", STALL); a.goto("done")
    a.label("not_stall"); a.match(0, ACK, "busy"); a.match(3, IN, "taken", 3)   # an IN has no ACK
    a.label("bad"); a.event("f4", 1, 0, "set4"); a.mark(lower=[4]); a.event("f5", 1, 0, "set5")
    # The last try. Was it a NAK, or no good answer?
    a.event("rx_done", 1, 0, "nothing"); a.event("rx_err", 0, 0, "nothing"); a.match(0, NAK, "nothing")
    result("refused", NAK); a.goto("done")
    result("taken", ACK); a.goto("done")
    result("nothing", 0)
    a.label("done"); a.frame("drop", "ack", "tx_commit", lower=[3]); a.mark(lower=[4, 5])
    # A transaction that is not done starts again from its command byte. Fill the slot,
    # so that a busy frame is about as long as a quiet one.
    a.label("pad"); a.frame("tx_rewind"); a.event("f6", 0, 0, "half"); a.wait(STEP)
    a.label("half"); a.event("f7", 0, 0, "full"); a.wait(2 * STEP)
    a.label("full"); a.mark(lower=[6, 7]); a.wait(PAD); a.goto("next")
    for f in (4, 5): a.label(f"set{f}"); a.mark(raise_=[f]); a.goto("pad")
    return a.build()


# ----------------------------------------------------------------- controller
def crc5(bits11):
    """Low bit first, as sent. The chip sends the token bytes as they are."""
    r = 31
    for i in range(11):
        r = r >> 1 ^ (0x14 if (r ^ bits11 >> i) & 1 else 0)
    return r ^ 31


def token(address, endpoint):
    v = address | endpoint << 7
    return (v | crc5(v) << 11).to_bytes(2, "little")


class Refused(Exception): """The device answered STALL."""
class Silent(Exception): """No good answer after all tries, or no device after a reset."""


class Master:
    """The controller of the host channel: transfers, enumeration, then polling for reports.

    `every`: clocks between two polls. The descriptor asks for 10 ms at most; less is allowed.
    `patience`: how long a device may answer NAK in a control transfer. USB 2.0 allows no
    request more than five seconds (9.2.6.1).
    `waits`: how long a device is left alone after it appears, after a reset and after
    SET_ADDRESS. The defaults are what USB 2.0 grants it (7.1.7.3, 7.1.7.5 and 9.2.6.3).
    """
    def __init__(self, address=9, every=MS, patience=5000 * MS, waits=(100 * MS, 10 * MS, 2 * MS)):
        self.address, self.every, self.patience, self.waits = address, every, patience, waits
        self.found, self.reports, self.results, self.now = None, [], [], 0
        self.toggle, self.leds, self.failures = DATA0, None, 0

    def run(self):
        while True:
            try:
                if not self.found: self.found = yield from self.enumerate()
                if (yield from self.poll())[0] == 0 and (yield from self.gone()): raise Silent
                if self.leds is not None:
                    value, self.leds = self.leds, None
                    yield from self.control(self.now, bytes([0x21, 9, 0, 2, 0, 0, 1, 0]), bytes([value]))
                yield "rest", self.every
            except Silent: self.found = None; self.failures += 1       # unplugged, or lost: reset and begin again
            except Unusable:                                           # leave it alone until it is unplugged
                self.failures += 1
                while not (yield from self.gone()): yield "rest", MS

    def gone(self):
        """No low-speed device on the line, in three looks in a row."""
        for _ in range(3):
            if (yield from self.line()) & 3 == 2: return False
        return True

    def result(self):
        out = []
        while True:
            state = yield "look", 10
            if not state >> 3: yield "rest", 20; continue
            out.append((yield ("pop",)))
            if state >> 2 & 1: self.results.append(bytes(out)); return bytes(out)

    def transact(self, kind, address=0, endpoint=0, toggle=DATA0, body=b"", once=False):
        """Queue one transaction and wait for its result."""
        head = kind | toggle & 0x88 | (EMPTY if kind == OUT and not body else 0) | (ONCE if once else 0)
        for part in (bytes([head]) + token(address, endpoint), body):
            for i, b in enumerate(part): yield "push", b, i == len(part) - 1, False
        return (yield from self.result())

    def line(self, reset=False):
        """The pins, after a bus reset if asked."""
        yield "push", LINE | (RESET if reset else 0), True, False
        return (yield from self.result())[0]

    def until(self, *args, **kw):
        """Queue again after a limit of the chip, within our own limits."""
        silent, end = 0, (yield ("time",)) + self.patience
        while (yield ("time",)) < end:
            r = yield from self.transact(*args, **kw)
            if r[0] == STALL: raise Refused
            if r[0] == 0:
                silent += 1
                if silent == 3: raise Silent
            elif r[0] != NAK: return r
            else: silent = 0
        raise Silent

    def control(self, address, request, data=b""):
        """One control transfer. None if the device refuses it."""
        n, body, toggle = request[6] | request[7] << 8, b"", DATA1
        try:
            yield from self.until(SET, address, body=request)
            if request[0] & 0x80 and n:
                while True:
                    r = yield from self.until(IN, address, toggle=toggle)
                    body += r[1:-2]; toggle ^= FLIP
                    if len(r) < 11 or len(body) >= n: break
                yield from self.until(OUT, address, toggle=DATA1)
                return body
            for i in range(0, len(data), 8):
                yield from self.until(OUT, address, toggle=toggle, body=data[i:i + 8]); toggle ^= FLIP
            yield from self.until(IN, address, toggle=DATA1)
            if request[:2] == b"\0\5": yield "rest", self.waits[2]
            return b""
        except Refused: return None

    def plugged(self):
        """Wait until a device has been there for waits[0] without a break. A plug can bounce."""
        since = None
        while since is None or (yield ("time",)) - since < self.waits[0]:
            if (yield from self.line()) & 3 != 2: since = None
            elif since is None: since = yield ("time",)
            yield "rest", min(self.every, MS)

    def enumerate(self):
        yield from self.plugged()
        script, answer = plug_in(self.address), None
        while True:
            try: step = script.send(answer)
            except StopIteration as end: found = end.value; break
            if step == "reset":
                answer = yield from self.line(reset=True)
                if answer & 3 != 2: raise Silent
                yield "rest", self.waits[1]
            else: answer = yield from self.control(*step)
        self.now, self.toggle = self.address, DATA0
        return found

    def poll(self):
        """One look at the interrupt endpoint. A new report goes to `reports`, and a halt is cleared."""
        end = self.found["endpoint"]
        r = yield from self.transact(IN, self.now, end, self.toggle, once=True)
        if r[0] == self.toggle: self.toggle ^= FLIP; self.reports.append(r[1:-2])
        if r[0] == STALL: yield from self.control(self.now, ask(2, 1, 0, 0x80 | end)); self.toggle = DATA0
        return r


# ---------------------------------------------------------- independent device
class Mouse:
    """A low-speed device with its own clock. It checks everything that the host sends.

    `ratio`: its clock against the nominal one. `fault(kind)` may return "nak", "silent" (the
    packet from the host was not heard), "lost" (the last packet of the transaction gets lost)
    or "damage" (one bit of the reply flips). `gap`: bit times from a packet to the reply.
    `jitter`: every edge moves by up to this many clocks. `present`: False before it is plugged in.
    `pauses`: how long it hears nothing after a reset, and after its address has changed.
    `idle`: False refuses SET_IDLE, which HID 1.11 (appendix G) asks only of keyboards.
    """
    TEXTS = [bytes([4, 3, 9, 4]), bytes([12, 3]) + "Mouse".encode("utf-16-le")]
    REPORT = bytes.fromhex("05010902a1010901a1000509190129031500250195037501810295017505810305010930"
                           "0931158125" "7f750895028106c0c0")
    DEVICE = bytes([18, 1, 0x10, 1, 0, 0, 0, 8, 9, 0x12, 2, 0, 0, 1, 0, 1, 0, 1])
    CONFIG = (bytes([9, 2, 34, 0, 1, 1, 0, 0xA0, 50, 9, 4, 0, 0, 1, 3, 1, 2, 0, 9, 0x21, 0x11, 1, 0, 1, 0x22])
              + bytes([len(REPORT), 0, 7, 5, 0x82, 3, 8, 0, 10]))

    def __init__(self, ratio=1.0, fault=None, gap=None, seed=1, jitter=0, pauses=(0, 0), idle=True):
        self.pauses, self.deaf, self.idle = pauses, 0, idle
        self.bit, self.fault, self.rng = 40 / ratio, fault or (lambda kind: None), random.Random(seed)
        self.gap = gap or (lambda: self.rng.uniform(2, 6.5))
        self.jitter, self.edges, self.present = jitter, [], True
        self.level, self.since, self.runs = 2, 0, []            # line level, start of it, runs of this packet
        self.states, self.start, self.ended, self.sending = [], 0, 0, False
        self.problems, self.keepalives, self.resets, self.log = [], [], [], bytearray()
        self.reports, self.sent, self.received, self.requests = [], [], [], []
        self.power()

    def power(self):
        self.address = self.configured = 0
        self.expect, self.wait_ack, self.setup = None, None, None
        self.toggle_in = self.toggle_out = self.toggle_2 = DATA0
        self.answer, self.writing, self.halted = [], b"", False

    def wrong(self, t, why): self.problems.append((t, why))

    # ---- the line, called once per clock of the chip
    def __call__(self, t, drive):
        value, oe = drive
        if oe & 3 not in (0, 3): self.wrong(t, "one pin alone is driven")
        host = value & 3 if oe & 3 else None
        own = None
        if self.sending and t >= self.start:
            while self.edges and t >= self.edges[0]: self.edges.pop(0); self.cell += 1
            i = self.cell
            if i < len(self.states): own = usb.PINS[self.states[i]]
            else: self.sending, self.level, self.since, self.runs = False, 2, t, []; self.ended = t - self.bit
        if host is not None and own is not None: self.wrong(t, "both drive")
        level = host if host is not None else own if own is not None else 2 if self.present else 0
        self.log.append(level)
        if level != self.level and own is None: self.change(t, level)
        return level

    def change(self, t, level):
        """The host's line went to a new level. Runs of equal level hold all bits."""
        old, n = self.level, t - self.since
        self.level, self.since = level, t
        if level == 3: self.wrong(t, "both lines high")
        if old == 0:
            if n >= 150:
                self.resets.append(n); self.power(); self.runs = []
                self.ended = self.reset_end = t; self.deaf = t + self.pauses[0]; return
            if n != 80 or level != 2: self.wrong(t, f"end of packet lasts {n}")
            if self.runs: self.packet(t)
            else: self.keepalives.append(t - n)
            self.runs, self.ended = [], t
        elif old == 2 and not self.runs:
            if level == 1: self.quiet = (t - self.ended) / 40; self.runs = [(1, 0)]       # first K of SYNC
        else: self.runs.append((old, n))

    def packet(self, t):
        bits = []
        for state, n in self.runs[1:]:
            if n % 40: self.wrong(t, f"a run of {n} clocks")
            bits += [0] + [1] * (round(n / 40) - 1)
        out, ones = [], 0
        for b in bits:
            if ones == 6:
                if b: self.wrong(t, "seven ones")
                ones = 0; continue
            ones = ones + 1 if b else 0
            out.append(b)
        if out[:8] != [0] * 7 + [1] or len(out) % 8: self.wrong(t, "not whole bytes"); return
        raw = [usb.byte(out[i:i + 8]) for i in range(8, len(out), 8)]
        pid, body = raw[0], raw[1:]
        if pid in (usb.IN, usb.OUT, SETUP):
            if usb.crc_bits(out[16:27], 0b00101, 5) != out[27:] or len(body) != 2: self.wrong(t, "bad token")
            if self.expect: self.wrong(t, "a token in place of data")
            if self.quiet < 2: self.wrong(t, "token too early")
            self.wait_ack = None
            self.token(t, pid, body[0] & 127, body[0] >> 7 | (body[1] & 7) << 1)
        elif pid in (DATA0, DATA1):
            if usb.crc_bits(out[16:-16], 0x8005, 16) != out[-16:]: self.wrong(t, "bad data CRC")
            if not self.expect: self.wrong(t, "data without a token"); return
            if not 2 <= self.quiet <= 7.5: self.wrong(t, f"data after {self.quiet} bits")
            kind, self.expect = self.expect, None
            if kind != "other": self.take(t, kind, pid, bytes(body[:-2]))
        elif pid == ACK and not body:
            if not self.wait_ack: self.wrong(t, "ACK without data"); return
            if not 2 <= self.quiet <= 7.5: self.wrong(t, f"ACK after {self.quiet} bits")
            done, self.wait_ack = self.wait_ack, None
            if self.fault("ack") != "lost": done()
        else: self.wrong(t, f"packet {raw}")

    # ---- replies
    def reply(self, t, pid, body=None, damage=False):
        bits = list(usb.lsb(pid, 8) if body is None else usb.data(pid, body))
        if damage: bits[self.rng.randrange(len(bits))] ^= 1
        self.states, self.start, self.sending, self.cell = usb.cells(bits), t + self.gap() * 40, True, 0
        self.edges = [self.start + k * self.bit + self.rng.uniform(-self.jitter, self.jitter)
                      for k in range(1, len(self.states) + 1)]

    def token(self, t, pid, address, endpoint):
        mine = t >= self.deaf and address == self.address and (endpoint == 0 or endpoint == 2 and self.configured)
        if pid != usb.IN:
            self.expect = ("setup" if pid == SETUP else "out") if mine and not endpoint else "other"
            return
        if not mine: return
        f = self.fault("in")
        if f == "silent": return
        if endpoint: ready = STALL if self.halted else self.reports[0] if self.reports else NAK
        else: ready = self.answer[0] if self.answer else NAK
        if f == "nak" and ready != STALL: ready = NAK
        if isinstance(ready, int): self.reply(t, ready, damage=f == "damage"); return
        self.reply(t, self.toggle_2 if endpoint else self.toggle_in, ready, f == "damage")

        def done():
            if endpoint: self.toggle_2 ^= FLIP; self.sent.append(self.reports.pop(0)); return
            self.toggle_in ^= FLIP
            if self.answer: self.answer.pop(0)
            if self.setup and self.setup[:2] == b"\0\x05": self.address = self.setup[2]; self.deaf = t + self.pauses[1]
        if f != "damage": self.wait_ack = done

    def take(self, t, kind, pid, body):
        f = self.fault(kind)
        if f == "silent": return
        if kind == "setup":
            if pid != DATA0 or len(body) != 8: self.wrong(t, "bad SETUP")
            self.toggle_in = self.toggle_out = DATA1
            self.begin(body)
        elif self.answer == [STALL]: self.reply(t, STALL); return
        elif f == "nak": self.reply(t, NAK); return
        elif pid == self.toggle_out:
            self.toggle_out ^= FLIP
            self.out(t, body)
        if f != "lost": self.reply(t, ACK, damage=f == "damage")

    # ---- requests
    def begin(self, r):
        self.setup, self.writing = r, b""
        self.requests.append(r)
        n = r[6] | r[7] << 8
        got = {(0x80, 6, 1): self.DEVICE, (0x80, 6, 2): self.CONFIG, (0x81, 6, 0x22): self.REPORT}.get((r[0], r[1], r[3]))
        if (r[0], r[1], r[3]) == (0x80, 6, 3) and r[2] < 2: got = self.TEXTS[r[2]]
        if got is not None:
            self.answer = [got[:n][i:i + 8] for i in range(0, min(n, len(got)), 8)]
            if len(got) < n and len(got) % 8 == 0: self.answer.append(b"")
        elif r[0] & 0x80 or r[:2] not in (b"\0\x05", b"\0\x09", b"\x21\x09", b"\x02\x01", b"\x21\x0a")[:4 + self.idle]: self.answer = [STALL]
        else:
            self.answer = [] if n else [b""]
            if r[:2] == b"\0\x09": self.configured, self.toggle_2 = r[2], DATA0
            if r[:2] == b"\x02\x01": self.halted, self.toggle_2 = False, DATA0

    def out(self, t, body):
        if self.setup[0] & 0x80:
            if body: self.wrong(t, "data in a status stage")
            self.answer = []; return
        self.writing += body
        if len(self.writing) >= self.setup[6] | self.setup[7] << 8:
            self.received.append(self.writing); self.answer = [b""]


def port(master, device, channel=0, reset=6000):
    """A chip with one host channel, wired to `device`. Returns its Desk. reset=None: as long as the standard asks."""
    board = Board(*((None, device) if channel else (device, None)))
    board.load(channel, firmware(*[reset] if reset else []), CFG); board.start(channel)
    return Desk(board, {channel: master.run()})


def run(desk, done, limit):
    """Clocks until done() is true. Fails after `limit`."""
    start = desk.t
    while not done():
        for _ in range(200): desk.tick()
        assert desk.t - start < limit, "too slow"
    return desk.t - start


# -------------------------------------------------------- the chip talks to itself
class Wire:
    """D+ and D- between a host channel and a device channel, with the pull-up on D-.

    line(k) is one end. Each end may belong to its own board with its own clock.
    `log` keeps every level that end 0 saw. `noise(t, level)` may change the
    level that both ends of one chip see.
    """
    def __init__(self, noise=None):
        self.ends, self.fights, self.log, self.noise = [(0, 0), (0, 0)], 0, bytearray(), noise

    def level(self):
        driven = [v & 3 for v, oe in self.ends if oe & 3 == 3]
        if len(driven) == 2: self.fights += 1
        return driven[0] if driven else 2

    def line(self, k):
        def one(t, drive):
            self.ends[k] = drive
            v = self.level()
            if k == 0: self.log.append(v)
            return v
        return one

    def both(self, t, drive):
        """Both ends in one chip: UIO0 to UIO4 and UIO1 to UIO5."""
        self.ends = [drive, tuple(map(turn, drive))]
        v = self.level()
        if self.noise: v = self.noise(t, v)
        self.log.append(v)
        return v | v << 4


def itself(master, keyboard, reset=12000, noise=None, host=0):
    """One chip: channel A is the host and channel B the keyboard, or the other way. Returns (Desk, Wire)."""
    wire = Wire(noise); board = Board(wire.both)
    board.load(host, firmware(reset), CFG); board.load(1 - host, usb_keyboard.firmware(), CFG); board.start(0)
    return Desk(board, {host: master.run(), 1 - host: keyboard.run()}), wire


class Two:
    """Two chips on one cable. The keyboard's clock runs `ratio` times as fast as the host's."""
    def __init__(self, master, keyboard, ratio, reset=12000):
        self.wire, self.ratio = Wire(), ratio
        a, b = Board(self.wire.line(0)), Board(self.wire.line(1))
        a.load(0, firmware(reset), CFG); b.load(0, usb_keyboard.firmware(), CFG)
        a.start(); b.start()
        self.a, self.b = Desk(a, {0: master.run()}), Desk(b, {0: keyboard.run()})
        self.skew = b.t - a.t * ratio

    t = property(lambda self: self.a.t)

    def tick(self):
        self.a.tick()
        while self.b.t < self.a.t * self.ratio + self.skew: self.b.tick()


if __name__ == "__main__":
    print(len(firmware()), "words for the host")
    master, keyboard = Master(waits=(MS, 10 * MS, 2 * MS)), Keyboard()        # a tenth of a second is long in a simulation
    desk, wire = itself(master, keyboard)
    t = run(desk, lambda: master.found, 60 * MS)
    print("the chip found", master.found["names"], "in itself after", round(t / MS, 1), "ms")
    keyboard.type("Hi"); run(desk, lambda: len(master.reports) == 4, 20 * MS)
    print("and typed", letters(master.reports), "to itself; both drive:", wire.fights)
