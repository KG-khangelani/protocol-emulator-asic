# ---------------------------------------------------------------- suite.py
# Runs the script made by plan.py. The same text runs on the board and in sim.py,
# so it uses only the hw_* functions. It judges nothing but its own loader readback.


def emit(**fields):
    print("FB " + json.dumps(fields))


def b64(data):
    return binascii.b2a_base64(data).decode().strip()


def blob(name, cap, bits, **fields):
    """Raw samples as run lengths, piece by piece."""
    piece, out = 2048, bytearray(2048 * 8 // bits + 1)
    fields.update(event="samples", name=name, bits=bits, samples=len(cap) * 8 // bits)
    emit(**fields)
    view = memoryview(cap)
    for at in range(0, len(cap), piece):
        part = view[at:min(at + piece, len(cap))]
        n = runs(part, len(part) * 8 // bits, bits, out)
        for i in range(0, n, 768):
            print("FD " + b64(out[i:min(n, i + 768)]))


class Mcu:
    """The microcontroller next to the chip: loads it, feeds it and reads it."""
    nib = com = pop = 0
    ident, chain, leave = 0x23, 18, 0xa7            # interface ID, configuration bytes, last access in load mode

    def __init__(self):
        self.taken = 0

    def load(self, words, cfg, idle, tx1=0, tx0=0, damage=None):
        """Write everything, read everything back. damage: (byte index, xor mask) for one write.
        idle: the input levels the program starts with."""
        hw_stop()
        if not self.fill(hw_write, hw_read, words, cfg, tx1, tx0, damage):
            return False
        hw_flush(idle, self.leave)
        self.nib = self.com = self.pop = 0
        return True

    def fill(self, write, read, words, cfg, tx1, tx0, damage):
        ident = read(0xa7)
        for i in range(len(words)):
            if i % 32 == 0:
                write(0xe5, i // 32)
            b = words[i]
            if damage and damage[0] == i:
                b ^= damage[1]
            write(0xc0 | i % 32, b)
        back, bad = bytearray(len(words)), []
        for i in range(len(words)):
            if i % 32 == 0:
                write(0xe5, i // 32)
            back[i] = read(0x80 | i % 32)
            if back[i] != words[i]:
                bad.append([i, words[i], back[i]])
        chain = bytearray(len(cfg))
        for b in cfg:
            write(0xe8, b)
        for i in range(len(cfg)):
            chain[i] = read(0xa8)
            write(0xe8, chain[i])
            if chain[i] != cfg[i]:
                bad.append([1000 + i, cfg[i], chain[i]])
        write(0xe1, tx0)
        write(0xe4, tx1)
        extra = [read(0xa1), read(0xa4)]
        emit(event="load", identity=ident, words=len(words) // 4, image=b64(back), config=b64(chain),
             tx=extra, error=read(0xa9), bad=bad, damage=damage)
        if bad or extra != [tx0, tx1]:
            return False
        write(0xe0, len(words) // 4)
        return ident == self.ident

    def command(self, code):
        self.com ^= 16
        hw_ui(0x40 | self.com | code)

    def push(self, byte, last=False, alt=False):
        if last:
            self.command(1)
        if alt:
            self.command(2)
        for n in (byte & 15, byte >> 4):
            self.nib ^= 16
            hw_ui(0x20 | self.nib | n)

    def look(self, reg):
        return hw_peek(0x60 | reg | (self.pop if reg & 16 else 0))

    def event(self, i):
        return self.look(12 + (i >> 3)) >> (i & 7) & 1

    def pull(self):
        b, last = self.look(16), self.look(10) >> 2 & 1
        self.pop ^= 8
        hw_ui(0x70 | self.pop)
        return b, last

    def clean(self):
        for c in (6, 5, 8):
            self.command(c)

    def take(self):
        """One packet. Before the last byte of a SETUP old replies are dropped (event 14)."""
        out = []
        while self.look(10) >> 3:
            if self.event(14) and self.look(10) >> 2 & 1:
                self.clean()
            b, last = self.pull()
            out.append(b)
            if last:
                break
        return out


def usb_step(mcu, step, cap):
    op = step[0]
    if op == "play":
        done, left = hw_play(binascii.a2b_base64(step[2]), cap)
        blob(step[1], cap, 2, done=done, left=left)
    elif op == "take":
        emit(event="take", name=step[1], bytes=mcu.take(), left=mcu.look(10) >> 3, setup=mcu.event(14))
    elif op == "answer":
        body = step[1]
        for i in range(len(body)):
            mcu.push(body[i], last=i == len(body) - 1)
        if not body:
            mcu.command(4)
    elif op == "stall":
        mcu.command(7 if step[1] else 8)
    elif op == "address":
        mcu.push(step[1], alt=True)
    elif op == "reset":
        before = mcu.event(15)
        lines = hw_bus_reset(step[1])
        emit(event="bus_reset", ms=step[1], lines=lines, before=before, after=mcu.event(15), tx1=mcu.look(4))
    elif op == "reset_done":
        mcu.clean()
        mcu.push(0, alt=True)
        while mcu.look(10) >> 3:
            mcu.pull()
    else:
        raise ValueError(op)


def manchester(frames, half, ppm, jitter, seed, gap):
    """One byte per half bit for the wire player: preamble, body, check bytes, 3-cell idle.
    The peer's bits are ppm longer. Every edge moves by up to jitter clocks at random."""
    out = bytearray()
    clock = edge = rest = 0

    def level(v, n):
        nonlocal clock, edge, rest, seed
        for _ in range(n):
            clock += half
            rest += half * ppm
            if rest >= 1000000:
                rest -= 1000000
                clock += 1
            elif rest <= -1000000:
                rest += 1000000
                clock -= 1
            seed = (seed * 75 + 74) % 65537
            end = clock + (seed % (2 * jitter + 1) - jitter if jitter else 0)
            out.append((end - edge - 3) << 1 | v)
            edge = end
    level(0, 40)
    for f in frames:
        for x in f:
            for k in range(8):
                b = x >> k & 1
                level(1 - b, 1)
                level(b, 1)
        level(1, 6)
        level(0, 2 * gap)
    while len(out) & 3:
        level(0, 1)
    return out


def emit_frames(event, name, mcu, cap, result, **more):
    rx, sent, done, most, least, rounds, clocks = result
    emit(event=event, name=name, all_queued=sent, done=done, most=most, least=least, rounds=rounds, clocks=clocks,
         left=mcu.look(10) >> 3, events=[mcu.look(12), mcu.look(13)],
         rx=b64(bytes([v & 255 for v in rx])),
         marks=[[i, rx[i] >> 9 | (rx[i] >> 7 & 2)] for i in range(len(rx)) if rx[i] >> 8], **more)
    blob(name, cap, 4)


def ether_step(mcu, step):
    """["frames", name, inbound frames, outbound frames, half, ppm, jitter, seed, gap, words]"""
    _, name, inbound, outbound, half, ppm, jitter, seed, gap, words = step
    inbound = [binascii.a2b_base64(f) for f in inbound]
    outbound = [binascii.a2b_base64(f) for f in outbound]
    late = mcu.event(10)
    if late:                                        # what the specification asks for after an underrun
        mcu.command(6)
        mcu.command(4)
        while mcu.look(10) >> 3:
            mcu.pull()
        pause(1200000)
    wave = manchester(inbound, half, ppm, jitter, seed, gap) if inbound else b""
    tx = array.array("H", [])
    for f in outbound:
        for i in range(len(f)):
            tx.append(f[i] | (256 if i == len(f) - 1 else 0))
    cap = bytearray(words * 4)
    result = hw_frames(wave, tx, sum([len(f) - 8 for f in inbound]), mcu, cap)
    del wave
    emit_frames("frames", name, mcu, cap, result, recovered=late)


def serial_step(mcu, step):
    """["serial", name, words, tx0, tx1, idle, levels, samples]: an unchanged v1 program."""
    _, name, words, tx0, tx1, idle, levels, n = step
    if not mcu.load(binascii.a2b_base64(words), bytes(mcu.chain), idle, tx1=tx1, tx0=tx0):
        raise ValueError("load")
    wave = bytearray()
    for v, length in levels:                        # each byte lasts at most 130 clocks
        while length:
            d = length if length <= 130 else min(130, length - 3)
            wave.append((d - 3) << 1 | v)
            length -= d
    while len(wave) & 3:
        wave.append(1 | 60 << 1)
    seen = []

    def poll():
        now = [hw_peek(0), hw_peek(0x63), hw_peek(0x62)]
        if not seen or seen[-1] != now:
            seen.append(now)
    cap = bytearray(n * 4)
    hw_serial(0, wave, cap, poll)
    emit(event="serial", name=name, seen=seen[-40:])
    blob(name, cap, 4)


STEPS = {}                                          # a later chip's own steps: f(mcu, step, cap) returns cap


def run_script():
    mcu, cap = Mcu(), None
    for step in SCRIPT:
        op = step[0]
        if op == "load":
            ok = mcu.load(binascii.a2b_base64(step[1]), binascii.a2b_base64(step[2]), step[4], damage=step[3])
            if ok != (step[3] is None):
                raise ValueError("unexpected load result")
        elif op == "usb":
            hw_usb_open()
            hw_run(0x6c)
            cap = bytearray(step[1] * 4)
        elif op == "usb_end":
            hw_stop()
            hw_usb_close()
            cap = None
        elif op == "ether":
            hw_run(0x6c)
        elif op == "stop":
            hw_stop()
        elif op == "frames":
            ether_step(mcu, step)
        elif op == "serial":
            serial_step(mcu, step)
        elif op == "note":
            emit(event="note", name=step[1])
        elif op in STEPS:
            cap = STEPS[op](mcu, step, cap)
        else:
            usb_step(mcu, step, cap)
        gc.collect()
