# ---------------------------------------------------------------- two_board/suite.py
# Steps that only the 0x24 chip knows. Like the first suite.py it judges nothing.


class Mcu(Mcu):
    ident, chain, leave = 0x24, 19, 0xe7
    place = None                                    # where the chip puts the next live byte
    open = False                                    # stopped by command 13

    def live_write(self, sel, byte):
        """sel is the code that load mode uses. Inside a bank the place moves on by itself."""
        if sel & 63 != self.place:
            self.place = sel & 63
            self.push(self.place, alt=True)
        self.push(byte)
        if self.place < 32:
            self.place = self.place + 1 & 31

    def live_read(self, sel):
        if sel & 32:
            return self.look(sel & 31)
        if sel & 63 != self.place:
            self.place = sel & 63
            self.push(self.place, alt=True)
        return self.look(0)


def live_step(mcu, step, cap):
    """["live", name, words, configuration, tx0, tx1, damage]: a new program by live commands alone."""
    _, name, words, cfg, tx0, tx1, damage = step
    before = hw_probe()
    mcu.command(13)
    after, mcu.place, mcu.open = hw_probe(), None, True
    good = mcu.fill(mcu.live_write, mcu.live_read, binascii.a2b_base64(words), binascii.a2b_base64(cfg), tx1, tx0, damage)
    emit(event="live", name=name, before=before, after=after, accepted=mcu.look(9))
    if good != (damage is None):
        raise ValueError("live load")
    return cap


def go_step(mcu, step, cap):
    """["go", words]: start the loaded program, with a USB host that captures `words`, or with the bus player."""
    hw_room("bus" if step[1] else "usb_host")
    if step[1]:
        hw_usb_open()
        cap = bytearray(step[1] * 4)
    else:
        hw_pulls(7)
    if mcu.open:
        mcu.open = False
        mcu.command(14)
    else:
        hw_run(0x6c)
    pause(60000)                                    # the lines rest for 0.5 ms
    return cap


def stream_step(mcu, step, cap):
    """["stream", name, wave, queue entries, bytes to read, words]: play a wave on chip uio2 and serve the queues."""
    _, name, wave, tx, n_rx, words = step
    cap = bytearray(words * 4)
    tx = array.array("H", binascii.a2b_base64(tx))
    emit_frames("stream", name, mcu, cap, hw_frames(binascii.a2b_base64(wave), tx, n_rx, mcu, cap, "bus", 7))


def pulse_step(mcu, step, cap):
    """["pulse", name, program, park, levels]: stop the clock at the level `park` while the program drives pins,
    pulse the reset, then move the clock by hand. Every row: pins, status, registers 7, 9, 11, 14, 15, 1, 4."""
    _, name, words, park, levels = step
    if not mcu.load(binascii.a2b_base64(words), bytes(19), 0xa5, tx1=0x5a, tx0=0xc3):
        raise ValueError("load")
    hw_run(0x6c)
    for b in (1, 2, 3):
        mcu.push(b)
    mcu.command(4)
    rows = []

    def row(what):
        rows.append([what] + hw_probe() + [hw_peek(0)] + [hw_peek(0x60 | r) for r in (7, 9, 11, 14, 15, 1, 4)])
    row("running")
    hw_park(park)
    row("clock stopped")
    hw_rst(1)
    row("reset low")
    hw_rst(0)
    row("reset high")
    for v in levels:
        hw_ui(0xe1)                                 # a loader write to TX0 on every edge
        hw_level(v)
        row("clock high" if v else "clock low")
    mcu.nib = mcu.com = mcu.pop = 0
    hw_run(0x6c)
    row("clock runs")
    emit(event="pulse", name=name, park=park, rows=rows)
    return cap


STEPS.update(live=live_step, go=go_step, stream=stream_step, pulse=pulse_step)
