"""Make the script a board runs, and what an independent observer must then see.

Packets, waveforms and expectations come from the peers in experiments/frame_unit.
Times are in clocks of the 120 MHz controller; a USB bit is 80 of them.
"""
import base64
import random

from experiments.frame_board import firmware
from experiments.frame_unit import ethernet, usb
from experiments.frame_unit.usb import ACK, DATA0, DATA1, IN, NAK, OUT, SETUP, STALL
from tools.assembler import assemble

BIT = 80
WINDOW = 200            # captured bit times for each USB transaction
LEAD = 50               # the host drives J this long before a packet
RATES = dict(nominal=0.0, fast=0.0125, slow=-0.0125)       # peer's bit rate offset
FLIP = {"J": "K", "K": "J", "0": "0"}


def b64(x): return base64.b64encode(bytes(x)).decode()


def pack(words): return b"".join(w.to_bytes(4, "little") for w in words)


def image(program): return pack([int(w, 16) for w in program["words"]])


class Suite:
    ident, chain = 0x23, 18         # interface ID and configuration bytes of the chip
    folder = None                   # a folder with more on_board.py and suite.py for a later chip
    judges = {}                     # more kinds of tests for check.py
    after_cut = None                # answer to the packet after one that stopped without its end

    def __init__(self, name): self.name, self.steps, self.expect = name, [], []

    def add(self, step, **expect):
        self.steps.append(step)
        if expect: self.expect.append(expect)

    def load(self, words, cfg, idle, damage=None):
        cfg = bytes(cfg).ljust(self.chain, b"\0")
        self.add(["load", b64(pack(words)), b64(cfg), damage, idle], kind="load", image=pack(words), config=bytes(cfg), damage=damage)


class Usb:
    """A USB host as a list of steps. It never sees the chip."""
    def __init__(self, suite, tag, rate=0.0, jitter=0, seed=1):
        self.s, self.tag, self.jitter, self.rng, self.n = suite, tag, jitter, random.Random(seed), 0
        self.period = BIT / (1 + rate)

    def wave(self, cells, gap, after_device):
        """gap: bit times from the last closing J to the first K."""
        edges, t = [0], LEAD
        for k in range(len(cells) + 1):
            edges.append(round(LEAD + k * self.period + (self.rng.uniform(-self.jitter, self.jitter) if 0 < k < len(cells) else 0)))
        # Header overheads: 9 clocks after a device's packet, else 6 and the host's own J cell.
        delay = round(gap * BIT) - LEAD - 9 if after_device else round(gap * BIT - self.period) - LEAD - 6
        assert delay >= (100 if after_device else 0), "the host would drive too early"
        out = bytearray((int(after_device) | delay << 1 | len(cells) << 16).to_bytes(4, "little"))
        for c, a, b in zip("J" + "".join(cells), edges, edges[1:]):
            out.append(usb.PINS[c] | (b - a - 43) << 2)
        return bytes(out)

    def play(self, label, packets, replies):
        """packets: cell lists of the host. replies: for each, the device's packet or None. The host
        goes on by time after silence, and after the device's packet otherwise."""
        wave, after, expect = b"", False, []
        for cells, reply in zip(packets, replies):
            assert len(wave) % 4 == 0, "a packet that is not the last one must fill whole words"
            gap = self.rng.uniform(2.4, 7.4) if after else self.rng.uniform(2.3, 7.0)
            wave += self.wave(cells, gap, after)
            expect.append(("host", "".join(cells)))
            if reply is not None: expect.append(("device", reply))
            after = reply is not None
        # What is left of the last word must read as a long delay, or the host would take the line again.
        wave += b"\xfe\xff\xff"[:-len(wave) % 4]
        name = f"{self.tag}/{self.n:03d} {label}"; self.n += 1
        self.s.add(["play", name, b64(wave)], kind="usb", name=name, packets=expect, period=self.period)

    # ---- transactions; reply None means the device must stay silent
    def two(self, label, pid, address, bits, reply, mutate=None):
        c = usb.cells(bits); c = mutate(c) if mutate else c
        self.play(label, [usb.cells(usb.token(pid, address, 0)), c], [None, reply])

    def setup(self, address, body, reply=ACK, mutate=None, label="SETUP"):
        self.two(label, SETUP, address, usb.data(DATA0, body), None if reply is None else usb.lsb(reply, 8), mutate)

    def out(self, address, pid, body, reply=ACK, label="OUT"):
        self.two(label, OUT, address, usb.data(pid, body), None if reply is None else usb.lsb(reply, 8))

    def get(self, address, reply, ack=True, mutate=None, endpoint=0, label="IN"):
        """reply: None, a handshake PID, or (data PID, bytes)."""
        c = usb.cells(usb.token(IN, address, endpoint)); c = mutate(c) if mutate else c
        if isinstance(reply, tuple):
            bits, tail = usb.data(*reply), [usb.cells(usb.lsb(ACK, 8))] if ack else []
        else: bits, tail = None if reply is None else usb.lsb(reply, 8), []
        self.play(label, [c] + tail, [bits] + [None] * len(tail))

    # ---- the controller next to the chip
    def take(self, *packet, setup=False):
        name = f"{self.tag}/{self.n:03d} controller"
        self.s.add(["take", name], kind="take", name=name, bytes=list(b"".join(bytes(p) for p in packet)), setup=setup)

    def answer(self, body): self.s.add(["answer", list(body)])
    def step(self, *step): self.s.add(list(step))

    def bus_reset(self, ms=10):
        self.s.add(["reset", ms], kind="reset", ms=ms)
        self.step("reset_done")

    def idle_answer(self): self.get(0, NAK, label="IN, nothing queued")


def with_crc(pid, body):
    """The data packet as the chip's queue holds it: PID, body, CRC16."""
    bits = usb.data(pid, body)
    return bytes(usb.byte(bits[i:i + 8]) for i in range(0, len(bits), 8))


def enumeration(u, address):
    """The same story as usb.enumerate_device()."""
    u.bus_reset()

    def descriptor(at):
        req = bytes([0x80, 6, 0, 1, 0, 0, 18, 0])
        u.setup(at, req, label="SETUP get descriptor"); u.take(with_crc(DATA0, req), setup=True)
        u.get(at, NAK, label="IN before the controller answered")
        pid = DATA1
        for i in range(0, 18, 8):
            part = usb.DEVICE[i:i + 8]; u.answer(part)
            if i == 8: u.get(at, (pid, part), ack=False, label="IN, host ACK lost")
            u.get(at, (pid, part), label=f"IN descriptor {i}"); pid ^= DATA0 ^ DATA1
        u.out(at, DATA1, b"", label="OUT status"); u.take(with_crc(DATA1, b""))
    descriptor(0)
    req = bytes([0, 5, address, 0, 0, 0, 0, 0])
    u.setup(0, req, label="SETUP set address"); u.take(with_crc(DATA0, req), setup=True)
    u.answer(b""); u.get(0, (DATA1, b""), label="IN status")
    u.step("address", address)
    u.get(0, None, label="IN at the old address")
    descriptor(address)


def service(u, at):
    """Repeats, a full queue and STALL, at an address that is already set."""
    a, b = bytes(range(0x10, 0x18)), b"\xff" * 8
    req = bytes([0x21, 9, 0, 2, 0, 0, 16, 0])
    u.setup(at, req, label="SETUP set report"); u.take(with_crc(DATA0, req), setup=True)
    u.out(at, DATA1, a, label="OUT 1")
    u.out(at, DATA0, b, NAK, label="OUT 2 while the first waits")
    u.take(with_crc(DATA1, a))
    u.out(at, DATA1, a, label="OUT 1 repeated"); u.take()
    u.out(at, DATA0, b, label="OUT 2, six stuffed runs"); u.take(with_crc(DATA0, b))
    u.step("stall", True)
    u.get(at, STALL, label="IN, controller refuses"); u.out(at, DATA1, a, STALL, label="OUT, controller refuses")
    u.take()
    u.setup(at, req, label="SETUP after STALL"); u.take(with_crc(DATA0, req), setup=True)
    u.get(at, NAK, label="IN after SETUP")


def damage(u, stride=1):
    """Packets with one wrong cell in every position after SYNC, and well-timed nonsense."""
    def flip(i):
        def f(s): s = list(s); s[i] = FLIP[s[i]]; return s
        return f
    n = len(usb.cells(usb.token(IN, 0, 0)))
    for i in range(8, n - 3, stride):
        u.get(0, None, mutate=flip(i), label=f"IN, cell {i} wrong")
        if i % 4 == 0: u.idle_answer()
    body = bytes([0xFF, 0, 1, 0x80, 0x55, 4, 0xFE, 6])
    n = len(usb.cells(usb.data(DATA0, body)))
    for i in range(8, n - 3, stride):
        u.setup(0, body, None, flip(i), label=f"SETUP data, cell {i} wrong")
    u.take(); u.idle_answer()
    bits = [b for x in bytes(8) for b in usb.lsb(x, 8)] + [1, 0, 1, 0]
    u.two("SETUP with 4 extra bits and a right CRC", SETUP, 0, usb.lsb(DATA0, 8) + bits + usb.crc_bits(bits, 0x8005, 16), None)
    u.two("SETUP with 4 bits after the CRC", SETUP, 0, usb.data(DATA0, bytes(range(8))) + [0, 1, 0, 1], None)
    u.get(3, None, label="IN for another address"); u.get(0, None, endpoint=1, label="IN for endpoint 1")
    u.setup(5, body, None, label="SETUP for another address")
    # The host stops in the middle: no end of packet. The 0x23 chip then also misses the next packet,
    # because its receiver waits for both lines low. After that it is back.
    cut = usb.cells(usb.data(DATA0, body))[:44]; cut += ["J"] * 20
    u.play("SETUP data cut off", [usb.cells(usb.token(SETUP, 0, 0)), cut], [None, None])
    u.get(0, u.s.after_cut, label="IN right after the cut-off packet"); u.idle_answer()
    u.take(); u.setup(0, body, label="SETUP, good again"); u.take(with_crc(DATA0, body), setup=True)
    u.idle_answer()


def usb_suite(s, rates, extra=True, stride=1):
    """Turnaround and address per rate; the program and configuration are loaded for each."""
    words, cfg = firmware.usb_board()
    s.load(words, cfg, 0b10, damage=[5, 0x04])
    s.add(["note", "the damaged load was caught; loading again"])
    for k, name in enumerate(rates):
        s.load(words, cfg, 0b10)
        s.add(["usb", WINDOW * BIT // 2 * 2 // 32])
        u = Usb(s, "usb " + name, RATES[name], jitter=0 if k == 0 else 2, seed=10 + k)
        enumeration(u, (5, 93, 42)[k % 3])
        if extra: service(u, (5, 93, 42)[k % 3])
        s.add(["usb_end"])
    if stride:
        s.load(words, cfg, 0b10)
        s.add(["usb", WINDOW * BIT // 2 * 2 // 32])
        damage(Usb(s, "usb damage", seed=99), stride)
        s.add(["usb_end"])


def ether_suite(s, long=1514, half=30):
    """Frames at 6 FPGA clocks per bit. half: controller clocks per half bit."""
    s.load(ethernet.firmware(), ethernet.CFG, 0); s.add(["ether"])
    rng = random.Random(4)

    def frames(name, inbound, outbound, ppm, jitter, bad=None):
        rows = [bytearray(ethernet.wire(ethernet.frame(rng, n))) for n in inbound]
        if bad is not None: rows[0][8 + bad // 8] ^= 1 << bad % 8
        out = [ethernet.frame(rng, n) for n in outbound]
        gap = 96
        # The Ethernet program looks for something to send every 627 bit times.
        bits = max(sum(8 * len(r) + 3 + gap for r in rows), 627 + sum(8 * (len(f) + 12) + 3 + 100 for f in out)) + 80
        words = bits * 2 * half // 48 + 1
        s.add(["frames", name, [b64(r) for r in rows], [b64(f) for f in out], half, ppm, jitter, 7, gap, words],
              kind="frames", name=name, inbound=[bytes(r) for r in rows], outbound=out, half=half, bad=bad is not None)
    j = half * 8 // 30
    frames("60 bytes in", [60], [], 0, 0)
    frames("60 bytes out", [], [60], 0, 0)
    frames("60 bytes both ways", [60], [60], 100, j)
    frames("60 bytes in, one bit wrong", [60], [], 0, 0, bad=171)
    frames(f"{long} bytes both ways, +100 ppm", [long], [long], 100, j)
    frames(f"60, 333 and 60 both ways, -100 ppm", [60, 333, 60], [60, 333, 60], -100, j)
    s.add(["stop"])


def v1_suite(s):
    """Two released programs, 434 clocks per bit, two 8N1 bytes each."""
    folder = firmware.ROOT / "programs/od128-sram-v1"
    cell = 434 * 10

    def bits(b, stop=1): return [0] + usb.lsb(b, 8) + [stop]
    for name, first, second, stop in (("UART receive", 0x96, 0x69, 1), ("UART receive, second stop bit wrong", 0x3C, 0xA5, 0)):
        p = assemble((folder / "uart_rx.asm").read_text())
        levels = [[1, 1500]] + [[b, cell] for b in bits(first) + bits(second, stop)] + [[1, 3000]]
        s.add(["serial", name, b64(image(p)), 0xFF, 0xFF, p["idle_inputs"], levels, 2050], kind="serial", name=name, image=image(p),
              bytes=[first, second], good=bool(stop), transmit=False, cell=cell)
    p = assemble((folder / "uart_tx.asm").read_text())
    s.add(["serial", "UART transmit", b64(image(p)), 0x3C, 0xA6, p["idle_inputs"], [], 2050], kind="serial", name="UART transmit", image=image(p),
          bytes=[0x3C, 0xA6], good=True, transmit=True, cell=cell)


def make(name):
    s = Suite(name)
    if name == "smoke": usb_suite(s, ["nominal"], extra=False, stride=0)
    if name in ("usb", "full"): usb_suite(s, list(RATES))
    if name in ("ether", "other", "full"): ether_suite(s)
    if name in ("v1", "other", "full"): v1_suite(s)
    return s


SUITES = ("smoke", "usb", "ether", "v1", "other", "full")
