# SPDX-License-Identifier: Apache-2.0
"""MicroPython side of the bench: pins, clock, PIO wave player and capture.

suite.py is appended to this file. Everything that names a register is here, and
sim.py offers the same hw_* functions on a model. System clock 120 MHz, FPGA clock
12 MHz = 10 system clocks, from a PIO machine.

GPIO16 clock, GPIO17..24 ui, GPIO32 stage, GPIO33..40 uo.
Chip uio2 = GPIO29, uio0 = GPIO30, uio1 = GPIO31. GPIO26..28 are never driven.
"""
import array
import binascii
import gc
import json
import machine
import micropython
import rp2
import sys
import time
import uctypes
from machine import Pin

SYSCLK = 120_000_000
START = 0x50202000              # PIO0 CTRL, set alias: enables state machines at the same clock


@rp2.asm_pio(set_init=rp2.PIO.OUT_LOW)
def fpga_clock():
    set(pins, 1)[4]
    set(pins, 0)[4]


@rp2.asm_pio(out_init=(rp2.PIO.OUT_LOW, rp2.PIO.OUT_HIGH), set_init=(rp2.PIO.OUT_LOW, rp2.PIO.OUT_HIGH),
             out_shiftdir=rp2.PIO.SHIFT_RIGHT, autopull=True, pull_thresh=32)
def usb_host():
    # A packet is a 32-bit header and one byte per cell: {6-bit time, D-, D+}.
    # Header: bit 0 wait for the device's end of packet first, 1..15 delay, 16..31 cells - 1.
    wrap_target()
    out(x, 1)
    jmp(not_x, "delay")
    label("poll")
    mov(isr, null)
    in_(pins, 2)
    mov(x, isr)
    jmp(x_dec, "poll")          # until both lines are low
    mov(isr, null)[31]
    in_(pins, 2)
    mov(x, isr)
    jmp(x_dec, "poll")          # still low 0.4 bits later
    wait(1, pin, 1)             # D- rises: the closing J starts
    label("delay")
    out(y, 15)
    label("count")
    jmp(y_dec, "count")
    out(x, 16)
    set(pindirs, 3)
    label("cell")
    out(pins, 2)
    out(y, 6)[31]
    label("hold")
    jmp(y_dec, "hold")
    jmp(x_dec, "cell")[8]       # a cell takes 43 + time clocks
    set(pindirs, 0)
    wrap()


@rp2.asm_pio(out_init=rp2.PIO.OUT_LOW, out_shiftdir=rp2.PIO.SHIFT_RIGHT, autopull=True, pull_thresh=32)
def wire():
    # One byte per level: {7-bit time, level}. It lasts 3 + time clocks.
    out(pins, 1)
    out(y, 7)
    label("hold")
    jmp(y_dec, "hold")


@rp2.asm_pio(in_shiftdir=rp2.PIO.SHIFT_RIGHT, autopush=True, push_thresh=32, fifo_join=rp2.PIO.JOIN_RX)
def sample_two():
    in_(pins, 2)[1]             # D+, D- every 2 clocks


@rp2.asm_pio(in_shiftdir=rp2.PIO.SHIFT_RIGHT, autopush=True, push_thresh=32, fifo_join=rp2.PIO.JOIN_RX)
def sample_four():
    in_(pins, 4)[5]             # GPIO28..31 every 6 clocks


PROGRAMS = (fpga_clock, usb_host, wire, sample_two, sample_four)


@micropython.viper
def ui_out(v: int):
    sio = ptr32(0xd0000000)
    sio[10] = (sio[4] ^ (v << 17)) & (255 << 17)


@micropython.viper
def pause(n: int):
    cyc = ptr32(0xe0001004)
    t = cyc[0]
    while cyc[0] - t < n:
        pass


@micropython.viper
def tick():
    sio = ptr32(0xd0000000)
    cyc = ptr32(0xe0001004)
    for level in range(2):
        t = cyc[0]
        while cyc[0] - t < 60:
            pass
        if level == 0:
            sio[6] = 1 << 16
        else:
            sio[8] = 1 << 16
    t = cyc[0]
    while cyc[0] - t < 60:
        pass


@micropython.viper
def uo_twice() -> int:
    """UO, once two reads agree."""
    sio = ptr32(0xd0000000)
    a = (sio[2] >> 1) & 255
    while True:
        b = (sio[2] >> 1) & 255
        if a == b:
            return a
        a = b


def hw_ui(code):
    ui_out(code)
    pause(60)                   # 6 FPGA clocks


def hw_peek(code):
    ui_out(code)
    pause(30)
    return uo_twice()


def hw_write(sel, byte):
    """Loader write: stage the byte, then clock the selector."""
    machine.mem32[0xd000001c] = 1
    ui_out(byte)
    tick()
    machine.mem32[0xd0000024] = 1
    ui_out(sel)
    tick()


def hw_read(sel):
    ui_out(sel)
    tick()
    tick()
    return uo_twice()


def hw_flush(idle, leave):
    """Put the program's idle input levels on the chip's pins before it starts."""
    machine.mem32[0xd000001c] = 1
    ui_out(idle)
    tick()
    machine.mem32[0xd0000024] = 1
    ui_out(leave)
    for _ in range(3):
        tick()


class Bench:
    clock = host = None


def hw_pulls(up):
    """Release GPIO29..31. Each bit of `up` picks a pull-up, else a pull-down."""
    for i in range(3):
        Pin(29 + i, Pin.IN, Pin.PULL_UP if up >> i & 1 else Pin.PULL_DOWN)


def fifo_clear(pio, sm):
    reg = 0x50200000 + 0x100000 * pio + 0xd0 + 0x18 * sm
    for _ in range(2):
        machine.mem32[reg + 0x1000] = 1 << 31       # toggling FJOIN_RX empties both FIFOs


def hw_run(code):
    """Leave load mode while the clock is parked low, then start it."""
    ui_out(code)
    pause(60)
    Bench.clock = rp2.StateMachine(0, fpga_clock, freq=-1, set_base=Pin(16))
    Bench.clock.active(1)
    time.sleep_us(20)


def hw_stop():
    if Bench.clock:
        Bench.clock.active(0)
        Bench.clock = None
    Pin(16, Pin.OUT, value=0)
    machine.mem32[0xd000001c] = 1                   # stage high: the chip sees a register read
    ui_out(0xa7)
    tt.reset_project(True)
    for _ in range(4):
        tick()
    tt.reset_project(False)
    tick()
    machine.mem32[0xd0000024] = 1


def dma_wait(dma, us):
    start = time.ticks_us()
    while dma.active():
        if time.ticks_diff(time.ticks_us(), start) > us:
            return False
    return True


def hw_usb_open():
    Pin(30, Pin.IN, Pin.PULL_DOWN)
    Pin(31, Pin.IN, Pin.PULL_UP)
    Bench.host = rp2.StateMachine(1, usb_host, freq=-1, in_base=Pin(30), out_base=Pin(30), set_base=Pin(30))
    Bench.host.exec("set(pindirs, 0)")
    Bench.eye = rp2.StateMachine(2, sample_two, freq=-1, in_base=Pin(30))
    Bench.tx, Bench.rx = rp2.DMA(), rp2.DMA()


def hw_usb_close():
    if Bench.host:
        Bench.host.active(0)
        Bench.host.exec("set(pindirs, 0)")
        Bench.eye.active(0)
        Bench.tx.close()
        Bench.rx.close()
        Bench.host = None
    for p in (29, 30, 31):
        Pin(p, Pin.IN, Pin.PULL_DOWN)


def hw_play(words, cap):
    """Send a transaction and capture both lines into cap. Returns the machine's rest state."""
    host, eye, tx, rx = Bench.host, Bench.eye, Bench.tx, Bench.rx
    host.active(0)
    fifo_clear(0, 1)
    host.restart()
    eye.restart()
    fifo_clear(0, 2)
    rx.config(read=eye, write=cap, count=len(cap) // 4, trigger=True,
              ctrl=rx.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=4 + 2))
    tx.config(read=words, write=host, count=len(words) // 4, trigger=True,
              ctrl=tx.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=1))
    machine.mem32[START] = 0b110                    # player and capture start together
    done = dma_wait(rx, 20000)
    eye.active(0)
    left = tx.active()
    host.active(0)
    tx.active(0)
    host.exec("set(pindirs, 0)")
    return done, left


def hw_bus_reset(ms):
    host = Bench.host
    host.active(0)
    host.exec("set(pins, 0)")
    host.exec("set(pindirs, 3)")
    time.sleep_ms(ms)
    low = machine.mem32[0xd0000004] >> 30 & 3
    host.exec("set(pins, 2)")
    pause(80)
    host.exec("set(pindirs, 0)")
    time.sleep_us(100)
    return [low, machine.mem32[0xd0000004] >> 30 & 3]


@micropython.asm_thumb
def duplex(r0, r1, r2, r3):
    """Feed the transmit queue and empty the receive queue, about 270 clocks for one byte each way.

    r0 SIO, r1 parameters, r2 next code to send, r3 next place for a received byte.
    Parameters: 0 end of codes, 1 end of received, 2 rounds left, 5 most bytes seen waiting, 6 least
    bytes queued after code [18], 8...10 results, 14 GPIO word to read the receive status, 15 the
    transmit status, 16 to read the front byte, 17 the pop toggle. A code word has bit 16 set where a
    byte starts. Bit 16 is the clock pin, which PIO owns.
    """
    ldr(r6, [r1, 64])
    label(LOOP)
    ldr(r4, [r1, 8])
    sub(r4, 1)
    beq(DONE)
    str(r4, [r1, 8])
    ldr(r4, [r1, 4])
    cmp(r3, r4)
    bcs(SEND)
    ldr(r4, [r1, 56])                   # receive status
    str(r4, [r0, 16])
    mov(r7, 5)
    label(WAIT1)
    sub(r7, 1)
    bne(WAIT1)
    label(AGAIN1)
    ldr(r4, [r0, 8])
    ldr(r5, [r0, 8])
    lsl(r4, r4, 23)
    lsl(r5, r5, 23)
    cmp(r4, r5)
    bne(AGAIN1)
    lsr(r4, r4, 24)
    lsr(r5, r4, 3)
    cmp(r5, 0)
    beq(SEND)
    str(r6, [r0, 16])                   # front byte
    ldr(r7, [r1, 20])
    cmp(r5, r7)
    bls(LESS)
    str(r5, [r1, 20])
    label(LESS)
    mov(r5, 6)
    and_(r4, r5)
    lsl(r4, r4, 7)                      # last in bit 9, bad in bit 8
    mov(r7, 4)
    label(WAIT2)
    sub(r7, 1)
    bne(WAIT2)
    ldr(r5, [r0, 8])
    lsl(r5, r5, 23)
    lsr(r5, r5, 24)
    orr(r4, r5)
    strh(r4, [r3, 0])
    add(r3, 2)
    ldr(r5, [r1, 68])
    eor(r6, r5)
    str(r6, [r0, 16])                   # pop
    mov(r7, 15)
    label(WAIT3)
    sub(r7, 1)
    bne(WAIT3)
    label(SEND)
    ldr(r4, [r1, 0])
    cmp(r2, r4)
    bcs(CHECK)
    ldr(r4, [r1, 60])                   # transmit status
    str(r4, [r0, 16])
    mov(r7, 5)
    label(WAIT4)
    sub(r7, 1)
    bne(WAIT4)
    label(AGAIN2)
    ldr(r4, [r0, 8])
    ldr(r5, [r0, 8])
    lsl(r4, r4, 23)
    lsl(r5, r5, 23)
    cmp(r4, r5)
    bne(AGAIN2)
    lsr(r4, r4, 27)
    ldr(r5, [r1, 72])
    cmp(r2, r5)
    bcc(EARLY)
    ldr(r5, [r1, 24])
    cmp(r4, r5)
    bcs(EARLY)
    str(r4, [r1, 24])
    label(EARLY)
    cmp(r4, 16)
    bcs(LOOP)
    ldr(r4, [r2, 0])
    label(PUSH)
    str(r4, [r0, 16])
    add(r2, 4)
    mov(r7, 15)
    label(WAIT5)
    sub(r7, 1)
    bne(WAIT5)
    ldr(r5, [r1, 0])
    cmp(r2, r5)
    bcs(LOOP)
    ldr(r4, [r2, 0])
    lsl(r5, r4, 15)
    bpl(PUSH)
    b(LOOP)
    label(CHECK)
    ldr(r4, [r1, 4])
    cmp(r3, r4)
    bcc(LOOP)
    label(DONE)
    str(r2, [r1, 32])
    str(r3, [r1, 36])
    str(r6, [r1, 40])


def ui_codes(tx, base, mcu):
    """The transmit bytes as ready GPIO words: two nibbles each, before the last byte of a frame
    the mark."""
    out = array.array("I", [])
    for v in tx:
        first = 1 << 16
        if v & 256:
            mcu.com ^= 16
            out.append(base | (0x41 | mcu.com) << 17 | first)
            first = 0
        out.append(base | (0x30 ^ mcu.nib | v & 15) << 17 | first)
        out.append(base | (0x20 | mcu.nib | v >> 4 & 15) << 17)
    return out


def hw_frames(wave, tx, n_rx, mcu, cap, player="wire", rest=0b100):
    """Play a wave on chip uio2 while duplex() serves the queues. cap samples GPIO28..31.
    player: the PIO program for the wave. rest: pulls of GPIO29..31 during the test."""
    hw_pulls(rest)
    base = machine.mem32[0xd0000010] & 0xffffffff & ~(511 << 16)
    codes = ui_codes(tx, base, mcu)
    codes.append(0)
    rx = array.array("H", bytes(2 * n_rx + 2))
    c, r, size = uctypes.addressof(codes), uctypes.addressof(rx), 4 * (len(codes) - 1)
    p = array.array("I", [c + size, r + 2 * n_rx, 200000, 0, 0, 0, 99, 0, 0, 0, 0, 0, 0, 0, base | 0x6a << 17,
                          base | 0x6b << 17, base | (0x70 | mcu.pop) << 17, 8 << 17, c + 64])
    pins = {} if player == "wire" else dict(in_base=Pin(30), set_base=Pin(29))
    sm = rp2.StateMachine(1, globals()[player], freq=-1, out_base=Pin(29), **pins)
    eye = rp2.StateMachine(2, sample_four, freq=-1, in_base=Pin(28))
    a, b = rp2.DMA(), rp2.DMA()
    try:
        fifo_clear(0, 1)
        fifo_clear(0, 2)
        b.config(read=eye, write=cap, count=len(cap) // 4, trigger=True,
                 ctrl=b.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=4 + 2))
        if len(wave):
            a.config(read=wave, write=sm, count=len(wave) // 4, trigger=True,
                     ctrl=a.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=1))
        gc.collect()
        machine.mem32[START] = 0b110
        begin = machine.mem32[0xe0001004]
        duplex(0xd0000000, p, codes, rx)
        clocks = machine.mem32[0xe0001004] - begin & 0xffffffff
        done = dma_wait(b, 100000)
        mcu.pop = p[10] >> 17 & 8
        n = (p[9] - r) // 2
        return rx[:n], p[8] - c == size, done, p[5], p[6], 200000 - p[2], clocks
    finally:
        sm.active(0)
        eye.active(0)
        for d in (a, b):
            d.active(0)
            d.close()
        hw_pulls(0 if player == "wire" else rest)


def hw_serial(code, wave, cap, poll):
    """Start the chip, play a wave on chip uio1 and capture GPIO28..31. poll() runs meanwhile."""
    Pin(30, Pin.IN, Pin.PULL_DOWN)
    ui_out(code)
    clock = rp2.StateMachine(0, fpga_clock, freq=-1, set_base=Pin(16))
    eye = rp2.StateMachine(2, sample_four, freq=-1, in_base=Pin(28))
    a, b = rp2.DMA(), rp2.DMA()
    fifo_clear(0, 1)
    fifo_clear(0, 2)
    sm = None
    if len(wave):
        sm = rp2.StateMachine(1, wire, freq=-1, out_base=Pin(31))
        sm.put(0x01010101)                          # high until the wave starts
        sm.active(1)
        a.config(read=wave, write=sm, count=len(wave) // 4, trigger=False,
                 ctrl=a.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=1))
    b.config(read=eye, write=cap, count=len(cap) // 4, trigger=True,
             ctrl=b.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=4 + 2))
    gc.collect()
    Bench.clock = clock
    try:
        eye.active(1)
        clock.active(1)
        if sm:
            a.active(1)
        start = time.ticks_us()
        while b.active() and time.ticks_diff(time.ticks_us(), start) < 50000:
            poll()
        poll()
    finally:
        eye.active(0)
        if sm:
            sm.active(0)
        for d in (a, b):
            d.active(0)
            d.close()
        for q in (30, 31):
            Pin(q, Pin.IN, Pin.PULL_DOWN)


@micropython.viper
def runs(cap: ptr8, samples: int, bits: int, out: ptr8) -> int:
    """Lossless run lengths of the packed samples: {run - 1, value} in one byte."""
    n = 0
    most = 256 >> bits
    mask = (1 << bits) - 1
    shift = 3 - (bits >> 1)                         # samples per byte: 4 or 2
    last = cap[0] & mask
    run = 0
    for i in range(samples):
        v = (cap[i >> shift] >> ((i & ((1 << shift) - 1)) * bits)) & mask
        if v == last and run < most:
            run += 1
        else:
            out[n] = ((run - 1) << bits) | last
            n += 1
            last = v
            run = 1
    out[n] = ((run - 1) << bits) | last
    return n + 1


def main():
    global tt
    from ttboard.demoboard import DemoBoard
    from ttboard.mode import RPMode
    from ttboard.util.platform import rp2350 as io
    tt = DemoBoard.get()
    mem = machine.mem32
    old_freq, old_mode = machine.freq(), tt.mode
    busy = [n for n in range(12) if rp2.StateMachine(n).active()]
    assert not busy, busy
    emit(event="start", cpu_hz=old_freq, mode=tt.mode_str, version=sys.implementation[1],
         machine=sys.implementation._machine, chip_id=mem[0x40000000] & 0xffffffff,
         pio=[list(p[0]) for p in PROGRAMS])
    dwt = mem[0xe000edfc], mem[0xe0001000]
    try:
        machine.freq(SYSCLK)
        mem[0xe000edfc] = dwt[0] | 1 << 24
        mem[0xe0001000] = dwt[1] | 1
        tt.clock_project_stop()
        io.write_uio_outputenable(0)
        tt.mode = RPMode.ASIC_RP_CONTROL
        io.write_uio_outputenable(0)
        for p in (25, 26, 27, 28, 29, 30, 31):
            Pin(p, Pin.IN, None if p < 29 else Pin.PULL_DOWN)
        Pin(16, Pin.OUT, value=0)
        Pin(32, Pin.OUT, value=0)
        hw_stop()
        run_script()
    finally:
        hw_usb_close()
        try:
            hw_stop()
        finally:
            Pin(32, Pin.IN, Pin.PULL_DOWN)
            Pin(16, Pin.OUT, value=0)
            for p in PROGRAMS:
                try:
                    rp2.PIO(0).remove_program(p)
                except Exception:
                    pass
            mem[0xe0001000] = dwt[1]
            mem[0xe000edfc] = dwt[0]
            machine.freq(old_freq)
            io.write_uio_outputenable(0)
            tt.mode = old_mode
    emit(event="end", cpu_hz=machine.freq(), mode=tt.mode_str, host_uio_oe=io.read_uio_outputenable(),
         active=[n for n in range(12) if rp2.StateMachine(n).active()])
