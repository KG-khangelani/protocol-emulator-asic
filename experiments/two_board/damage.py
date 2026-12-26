"""Show that the bench can fail: single changes in a passing log, and faults in the simulated chip."""
import base64

from experiments.frame_board import check, sim, tamper
from experiments.frame_board.tamper import find, samples, store
from experiments.two_board import model, plan


def row(name, k, column, value):
    def change(b): find(b, "pulse", name)[0]["rows"][k][column] = value
    return change


def field(event, name, key, value):
    def change(b): find(b, event, name)[0][key] = value
    return change


def host(name, edit):
    """Change the bytes that the controller read from the chip."""
    def change(b):
        h = find(b, "stream", name)[0]; h["rx"] = base64.b64encode(edit(bytearray(base64.b64decode(h["rx"])))).decode()
    return change


def pin(name, number, edit):
    """Change one pin in the samples. edit gets its levels and the places where they change."""
    def change(b):
        block = find(b, "samples", name); s = samples(block); v = [x >> number & 1 for x in s]
        v = edit(v, [i for i in range(1, len(v)) if v[i] != v[i - 1]])
        store(block, [x & ~(1 << number) | y << number for x, y in zip(s, v)])
    return change


def flip(at, size):
    """Invert `size` samples from `at` samples after the first edge."""
    def edit(v, e): return [x ^ (e[0] + at <= i < e[0] + at + size) for i, x in enumerate(v)]
    return edit


def move(k, samples_later):
    """Move edges k and k + 1: a low pulse comes later."""
    def edit(v, e):
        a, b = e[k], e[k + 1]; return [int(not a + samples_later <= i < b + samples_later) if a <= i < b + samples_later else x for i, x in enumerate(v)]
    return edit


def shorten(k, by):
    def edit(v, e): return [1 if e[k + 1] - by <= i < e[k + 1] else x for i, x in enumerate(v)]
    return edit


def first_byte(b): b[0] ^= 1; return b
def lose_byte(b): del b[100]; return b


# At 250 kbit/s a bit has 80 samples, at 12 clocks per UART bit 20.
CASES = {
    **tamper.CASES,
    "pins still driven while reset is low": row("uio1 high", 2, 2, 0),
    "state changed without a clock edge": row("uio1 high", 3, 3, 0x60),
    "out of reset after one clock edge": row("uio0 and uio2 high", 4, 9, 0xA5),
    "command 13 did not release the pins": field("live", "one damaged byte", "after", [3, 3]),
    "a live program was not accepted": field("live", "USB device", "accepted", 0x20),
    "one bit of a sent character inverted": pin("sends 203", 3, flip(230, 20)),
    "a pause of one bit between sent characters": pin("sends 203", 3, lambda v, e: v[:e[0] + 390] + [1] * 20 + v[e[0] + 390:-20]),
    "a received character changed": host("receives 200", first_byte),
    "a byte lost in the queues": host("300 bytes", lose_byte),
    "no acknowledge bit": pin("receive five", 2, shorten(0, 200)),
    "acknowledge one bit late": pin("receive five", 2, move(0, 80)),
    "acknowledge 0.4 bit late": pin("receive five", 2, move(0, 32)),
    "error flag of five bits": pin("bit 20 of", 2, shorten(0, 80)),
    "error record changed": host("bit 20 of", first_byte),
    "one bit of a CAN frame on the bus inverted": pin("send five", 1, flip(2000, 80)),
}

# (file, text, replacement, suite that must fail)
FAULTS = {
    "a reset that needs a clock, as in 0x23": ("reset.v", "clean_n = clocked[1]", "clean_n = rst_n", "start"),
    "out of reset one edge early": ("reset.v", "clean_n = clocked[1]", "clean_n = clocked[0]", "start"),
    "command 13 does not stop the program": ("channel.v", "ready && !loading", "ready && !load_mode", "live"),
    "live loading stays on one byte": ("project.v", "live_address[4:0] + 5'd1", "live_address[4:0]", "live"),
    "end marks get lost": ("project.v", ".host_last(next_last)", ".host_last(1'b0)", "queue"),
    "CAN samples in the middle of a bit": ("frame_unit.v", "{4'd0, half} + quarter", "{4'd0, half}", "can"),
    "a CAN sender does not look at the bus": ("frame_unit.v", "bus_lost = c_sample", "bus_lost = 1'b0", "can"),
    "CAN stuffing errors go unseen": ("frame_unit.v", "stuff_bad = drop_bit", "stuff_bad = !can && drop_bit", "can"),
}


def faults(chip):
    missed = 0
    for name, (file, old, new, suite) in FAULTS.items():
        assert chip[file].count(old) >= 1, name
        s = plan.make(suite)
        try: r = check.judge(sim.run(s, sim.model({**chip, file: chip[file].replace(old, new)}), model.Hw), s)
        except ValueError as e: r = dict(status="FAIL", failures=[dict(test="run", problems=[f"the bench stopped: {e}"])], tests=[])
        bad = [f"{f['test']}: {f['problems'][0][:70]}" for f in r["failures"]]; missed += not bad
        print(f"{name:42s} {suite:6s} {len(bad)} failures. {bad[0] if bad else 'NOT CAUGHT'}")
    print(f"{len(FAULTS) - missed} of {len(FAULTS)} faults caught"); return missed
