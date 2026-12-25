"""10 Mbit/s Manchester frames at 60 MHz: full duplex, streamed by the controller.

The line peer uses zlib for the check sequence and continuous time for edges.
"""
import random
import zlib

from experiments.frame_unit.chip import Asm, Chip, config

NS = 1e9 / 60_000_000


def firmware():
    a = Asm()
    a.set(3, 0, 0)
    a.label("top"); a.loop(255, "pulse")
    a.event("tx_level", 0, 0, "send"); a.wait(3760)
    a.label("pulse"); a.set(3, 1, 3); a.wait(4); a.set(3, 0, 0); a.goto("top")   # 100 ns link pulse
    a.label("send"); a.frame("host_clear", send=True, payload=True, crc=1)
    a.label("busy"); a.event("tx_busy", 0, 4095, "busy")
    a.event("under", 0, 0, "cut")
    a.label("gap"); a.wait(576); a.goto("top")                                  # 9.6 us gap
    # The controller was late. Send only link pulses until it has flushed and set the host flag.
    a.label("cut"); a.loop(255, "pulse2")
    a.event("host", 0, 0, "clear"); a.wait(3760)
    a.label("pulse2"); a.set(3, 1, 3); a.wait(4); a.set(3, 0, 0); a.goto("cut")
    a.label("clear"); a.frame("host_clear"); a.goto("gap")
    return a.build()


CFG = config(3, manchester=1, split=1, stream=1, preamble=0x55, count=7, sync=0xD5,
             a=(32, 0xEDB88320, 0xDEBB20E3))


def frame(rng, size):
    return bytes([0xFF] * 6 + [2, 0, 0, 0, 0, 1, 0x88, 0xB5]) + rng.randbytes(size - 14)


class Line:
    """Peer transmitter on UIO2, recorder on UIO0/1."""
    def __init__(self): self.edges, self.level, self.log, self.i = [], 0, [], 0

    def send(self, start_ns, raw, bit=100.0, jitter=0.0, rng=None, extra=0):
        """extra: dribble bits after the last whole byte."""
        t, e = start_ns, []
        for x, n in [(x, 8) for x in raw] + [(0x55, extra)]:
            for k in range(n):
                b = x >> k & 1
                e += [(t, 1 - b), (t + bit / 2, b)]; t += bit
        e += [(t, 1), (t + 3 * bit, 0)]
        self.edges += [(x + (rng.uniform(-jitter, jitter) if jitter else 0), v) for x, v in e]
        return t

    def __call__(self, t, drive):
        self.log.append(drive[0] & 3 if drive[1] & 3 == 3 else None)
        return self.at(t * NS)

    def half(self, t): return self.at((t - 0.5) * NS)

    def at(self, now):
        while self.i < len(self.edges) and self.edges[self.i][0] <= now:
            self.level = self.edges[self.i][1]; self.i += 1
        return self.level << 2


def wire(body): return b"\x55" * 7 + b"\xd5" + body + zlib.crc32(body).to_bytes(4, "little")


def decode(log):
    """Split driven stretches and decode them by time."""
    out, i = [], 0
    while i < len(log):
        if log[i] is None: i += 1; continue
        j = i
        while j < len(log) and log[j] is not None: j += 1
        s = log[i:j]; assert all(x in (1, 2) for x in s)
        if len(s) < 48: out.append(("pulse", i, len(s))); i = j; continue
        assert s[-18:] == [1] * 18
        s = s[:-18]; assert len(s) % 48 == 0, len(s)
        bits = []
        for k in range(0, len(s), 6):
            assert len(set(s[k:k + 3])) == 1 and len(set(s[k + 3:k + 6])) == 1 and s[k] != s[k + 3], (k, s[k:k+6])
            bits.append(s[k + 3] == 1)
        out.append((bytes(sum(b << n for n, b in enumerate(bits[k:k + 8])) for k in range(0, len(bits), 8)), i, j - i))
        i = j
    return out


def run(seed=1, sizes=(60, 1514), ppm=0.0, jitter=0.0):
    rng = random.Random(seed)
    line = Line(); c = Chip(line); c.load(firmware(), CFG)
    for _ in range(300): c.tick()
    sent, got, statuses, partial = [], [], [], []
    inbound = [frame(rng, n) for n in sizes]
    t = c.t * NS + 500
    for body in inbound:
        t = line.send(t, wire(body), 100.0 * (1 + ppm / 1e6), jitter, rng) + 9600
    end = t

    def drain():
        n = c.rx_count()
        for _ in range(n):
            bad = c.look(10) >> 1 & 1
            b, last = c.pop(); partial.append(b)
            if last:
                e = c.look(12)
                statuses.append((e >> 2 & 1, e >> 4 & 1, bad)); got.append(bytes(partial)); partial.clear()
        return n
    for body in [frame(rng, n) for n in sizes]:
        sent.append(body)
        for i, b in enumerate(body):
            while c.look(11) >> 3 >= 14: drain()
            c.push(b, last=i == len(body) - 1)
            if i % 4 == 3: drain()
    while c.t * NS < end or len([1 for x in line.log[-1000:] if x is not None]): 
        if not drain(): [c.tick() for _ in range(8)]
    tx = [x for x in decode(line.log) if x[0] != "pulse"]
    assert [x[0] for x in tx] == [wire(b) for b in sent], "transmit mismatch"
    assert got == [wire(b)[8:] for b in inbound], ("receive mismatch", [len(g) for g in got])
    assert statuses == [(1, 0, 0)] * len(inbound), statuses
    c.close()
    return dict(clocks=c.t, frames=len(tx) + len(got), bytes=sum(sizes) * 2)


if __name__ == "__main__":
    print(len(firmware()), "words")
    for kw in (dict(), dict(ppm=100, jitter=8), dict(ppm=-100, jitter=8, seed=3)):
        print(kw, run(**kw))
