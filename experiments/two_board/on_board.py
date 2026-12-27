# ---------------------------------------------------------------- two_board/on_board.py
# Board side of what only the 0x24 bench needs. model.py offers the same hw_* functions.


@rp2.asm_pio(out_init=rp2.PIO.OUT_HIGH, set_init=rp2.PIO.OUT_HIGH, out_shiftdir=rp2.PIO.SHIFT_RIGHT,
             autopull=True, pull_thresh=32)
def bus():
    # A wired AND: chip uio2 = own level AND chip uio0. An entry has 16 bits:
    # {14-bit time, own level, wait until chip uio0 is low}. A low lasts 7 + 2 * time clocks, a high 8.
    wrap_target()
    label("next")
    out(x, 1)
    jmp(not_x, "go")
    wait(0, pin, 0)
    label("go")
    out(x, 1)
    out(y, 14)
    jmp(not_x, "low")
    label("high")
    mov(pins, pins)
    jmp(y_dec, "high")
    jmp("next")
    label("low")
    set(pins, 0)
    jmp(y_dec, "low")
    wrap()


PROGRAMS += (bus,)


def hw_room(name):
    """PIO0 holds 32 words, so the bus player and the USB host take turns."""
    try:
        rp2.PIO(0).remove_program(globals()[name])
    except Exception:
        pass                                        # it was not there


def hw_probe():
    """Levels of GPIO29..31 with pull-ups and then with pull-downs. A driven pin reads the same twice.
    The input buffers are off while the pins settle, for a chip whose inputs hold a released pin up."""
    out = []
    for up in (7, 0):
        hw_pulls(up)
        for n in (29, 30, 31):
            machine.mem32[0x4003b004 + 4 * n] = 64
        time.sleep_us(200)
        for n in (29, 30, 31):
            machine.mem32[0x4003a004 + 4 * n] = 64
        pause(60)
        out.append(machine.mem32[0xd0000004] >> 29 & 7)
    return out


def hw_park(level):
    """Stop the FPGA clock and hold it at a level."""
    Bench.clock.active(0)
    Bench.clock = None
    Pin(16, Pin.OUT, value=level)


def hw_level(level):
    machine.mem32[0xd0000018 if level else 0xd0000020] = 1 << 16
    pause(60)


def hw_rst(low):
    tt.reset_project(bool(low))
    pause(60)
