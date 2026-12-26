"""USB and Ethernet at the same time in one chip, served by one controller.

One channel is a low-speed USB device. The other sends and receives 10 Mbit/s
frames back to back. The USB host, the Ethernet peer and their checks are the
independent models of the frame unit experiment.
"""
import random

from experiments.frame_unit import ethernet, usb
from experiments.two_channel.chip import Background, Board


class UsbHost(usb.Host):
    """The bus host of the USB experiment, on one channel of a chip that is busy elsewhere."""
    def __init__(self, port, bus, rng, jitter=0, period=usb.BIT):
        self.rng, self.bus, self.chip = rng, bus, port
        self.jitter, self.period, self.gaps = jitter, period, []
        self.idle(400)


class Traffic:
    """Frames both ways for as long as the test runs."""
    def __init__(self, port, line, seed, sizes, ppm, jitter):
        self.line, self.rng = line, random.Random(seed)
        self.sizes, self.ppm, self.jitter = sizes, ppm, jitter
        self.sent, self.want, self.got = [], [], []
        self.peer_free = port.t * ethernet.NS + 3000
        self.stop = False
        self.background = Background(port, self.work)

    def inbound(self):
        """Keep the peer's transmitter busy: next frame 9.6 us after the last one."""
        t = self.background.board.t
        if self.stop or t * ethernet.NS < self.peer_free - 2000: return
        body = ethernet.frame(self.rng, self.rng.choice(self.sizes)); self.want.append(body)
        self.peer_free = 9600 + self.line.send(max(self.peer_free, t * ethernet.NS + 200), ethernet.wire(body),
                                               100 * (1 + self.ppm / 1e6), self.jitter, self.rng)

    def work(self, b):
        out, at, part = None, 0, []
        while True:
            self.inbound()
            moved = False
            if (yield from b.look(10)) >> 3:
                byte, last, bad = yield from b.pop(); part.append(byte); moved = True
                if last: self.got.append((bytes(part), bad)); part = []
            yield True
            if out is None and not self.stop:
                out, at = ethernet.frame(self.rng, self.rng.choice(self.sizes)), 0; self.sent.append(out)
            if out is not None and (yield from b.look(15)) < 60:
                yield from b.push(out[at], at + 1 == len(out)); at += 1; moved = True
                if at == len(out): out = None
            yield True
            if not moved:
                for _ in range(10): yield True

    def check(self):
        tx = [x for x in ethernet.decode(self.line.log) if x[0] != "pulse"]
        assert [x[0] for x in tx] == [ethernet.wire(b) for b in self.sent], "transmit mismatch"
        assert self.got == [(ethernet.wire(b)[8:], 0) for b in self.want], "receive mismatch"
        gaps = [(b[1] - a[1] - a[2]) for a, b in zip(tx, tx[1:])]
        return len(tx), len(self.got), min(gaps) * ethernet.NS


def start(usb_on, seed=1, sizes=(60, 61, 300, 1514), ppm=100, jitter=12, usb_jitter=3, period=usb.BIT):
    rng = random.Random(seed)
    bus, line = usb.Bus(rng), ethernet.Line()
    board = Board(*((bus, line) if usb_on == 0 else (line, bus)))
    board.load(usb_on, usb.firmware(), usb.CFG)
    board.load(1 - usb_on, ethernet.firmware(), ethernet.CFG)
    board.start(usb_on)
    traffic = Traffic(board.port(1 - usb_on), line, seed, sizes, ppm, jitter)
    return UsbHost(board.port(usb_on), bus, rng, usb_jitter, period), traffic


def talk(h, transactions):
    """Enumerate, then random IN and OUT transfers, whatever the other channel does."""
    usb.enumerate_device(h, address=61)
    mcu, rng, up, down = usb.Controller(h.chip), random.Random(5), 1, 1
    assert h.setup(61, bytes(8)) == usb.ACK; mcu.take()
    for k in range(transactions):
        body = rng.randbytes(rng.randint(1, 8))
        if k & 1:
            mcu.answer(body); assert h.get(61) == ((usb.DATA0, usb.DATA1)[up], body); up ^= 1
        else:
            assert h.out(61, (usb.DATA0, usb.DATA1)[down], body) == usb.ACK
            assert mcu.take()[1:-2] == body; down ^= 1


def run(usb_on=0, transactions=40, **kw):
    """USB transfers during full-duplex Ethernet."""
    h, traffic = start(usb_on, **kw)
    talk(h, transactions)
    traffic.stop = True
    h.idle(100_000)
    sent, got, gap = traffic.check()
    assert h.bus.fights == 0
    h.chip.close()
    return dict(clocks=h.chip.t, usb_reply=(min(h.gaps), max(h.gaps)), frames_out=sent, frames_in=got, gap_ns=gap,
                bytes_out=sum(map(len, traffic.sent)), bytes_in=sum(map(len, traffic.want)))


if __name__ == "__main__":
    for n in (0, 1): print(run(n))
