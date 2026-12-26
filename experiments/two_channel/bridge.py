"""A CAN to serial monitor that needs no controller once it is loaded.

Channel B is a CAN node that acknowledges every frame and hands its bytes to
channel A. Channel A sends them as 8N1 serial data and ends every frame with a
break of 12 bits. Both programs run at the same time.
"""
import random

from experiments.two_channel import can
from experiments.two_channel.chip import Asm, Board, config


def serial_out(bit):
    """UIO0 sends what the other channel gives. Takes alternate because a burst sends TX0, then TX1."""
    a = Asm(); a.set(1, 1, 1)
    for reg in (0, 1):
        a.label(f"byte{reg}"); a.take(reg, f"byte{reg}")
        a.set(1, 0, 1); a.wait(bit - 2)                             # start bit
        a.v1(f"SHIFT_BURST tx=0 rx=1 order=lsb period={bit}")
        a.set(1, 1, 1); a.wait(bit - 3)
        a.event("took_last", 1, 0, f"more{reg}")
        a.set(1, 0, 1); a.wait(12 * bit); a.set(1, 1, 1); a.wait(bit)
        a.label(f"more{reg}")
    a.goto("byte0")
    return a.build()


def monitor(rate):
    """The CAN node without a transmitter. Committed bytes go on to the other channel."""
    bit = can.CLOCK // rate
    a = Asm(); a.set(1, 1, 1)
    a.label("join"); a.event("quiet", 1, 4095, "join")
    a.label("next"); a.frame("drop", "ack")
    a.label("loop"); a.event("rx_done", 1, 40, "idle")
    a.event("rx_err", 0, 0, "late"); a.event("crc_b", 1, 0, "bad_crc")
    a.branch_at(2, 1, bit - 6, "delimiter", "late")
    a.label("delimiter"); a.wait(bit // 4 - 6); a.set(1, 0, 1); a.wait(bit - 2); a.set(1, 1, 1)
    can.ones(a, "r", 7, bit); a.event("crc_a", 1, 0, "next")
    a.frame("commit", "ack"); a.goto("loop")
    a.label("bad_crc"); a.branch_at(2, 1, bit - 6, "wait_ack", "late")
    a.label("wait_ack"); a.wait(2 * bit - 2)
    a.label("late"); a.wait(bit // 4 - can.LATE); a.set(1, 0, 1); a.wait(6 * bit - 1); a.set(1, 1, 1); a.goto("next")
    # Move one byte per turn. TX0 holds it until the other queue has room.
    a.label("idle"); a.event("f4", 1, 0, "fetch"); a.goto("hand")
    a.label("fetch"); a.take(0, "loop", received=True); a.mark(raise_=[4])
    a.label("hand"); a.event("took_last", 0, 0, "end")
    a.give("loop", "tx0", peer=True); a.mark(lower=[4]); a.goto("loop")
    a.label("end"); a.give("loop", "tx0", peer=True, last=True); a.mark(lower=[4]); a.goto("loop")
    return a.build()


def serial_frames(levels, bit):
    """Read the serial line by time: bytes, split at breaks."""
    out, part, i, n = [], [], 0, len(levels)
    while i < n:
        if levels[i]: i += 1; continue
        mid = [levels[int(i + (k + .5) * bit)] if i + (k + .5) * bit < n else 1 for k in range(12)]
        if not any(mid):
            out.append(bytes(part)); part = []
            while i < n and not levels[i]: i += 1
            continue
        assert mid[0] == 0 and mid[9] == 1, "framing"
        part.append(sum(b << k for k, b in enumerate(mid[1:9]))); i = int(i + 9.5 * bit)
    return out


def run(rate=1_000_000, bit=20, count=40, seed=1):
    rng = random.Random(seed)
    peers = [can.Node(can.CLOCK / rate * 1.002), can.Node(can.CLOCK / rate * 0.998)]
    bus, log = can.Bus(peers), []

    def serial(t, drive):
        log.append(drive[0] & 1 if drive[1] & 1 else 1); return 0
    board = Board(serial, bus.line("chip"))
    board.load(0, serial_out(bit), config(20, rx_off=1)); board.load(1, monitor(rate), can.cfg(rate))
    board.start(0)
    for k, p in enumerate(peers):
        p.queue += [can.random_frame(rng) for _ in range(count)]
    while any(p.queue for p in peers): board.tick()
    for _ in range(3000 * bit): board.tick()
    got = [can.unpack(f) for f in serial_frames(log, bit)]
    want = sorted(peers[0].sent + peers[1].sent)
    assert sorted(got) == want and len(want) == 2 * count, (len(got), len(want))
    assert not peers[0].errors and not peers[1].errors
    board.close()
    return dict(frames=len(got), clocks=board.t)


if __name__ == "__main__":
    print(len(serial_out(20)), "+", len(monitor(1_000_000)), "words", run())
