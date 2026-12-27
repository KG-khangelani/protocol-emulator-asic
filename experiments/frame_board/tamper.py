"""Show that check.py can fail: change one thing at a time in a passing log of the full suite.

    python3 -m experiments.frame_board.tamper build/frame_board/sim-full/terminal.log.gz
"""
import base64
import copy
import gzip
import json
import sys

from experiments.frame_board import check, plan


def parse(text):
    blocks = []
    for line in text.replace("\r", "").splitlines():
        if line.startswith("FB "): blocks.append([json.loads(line[3:]), bytearray()])
        elif line.startswith("FD "): blocks[-1][1] += base64.b64decode(line[3:])
    return blocks


def write(blocks):
    return "\n".join("FB " + json.dumps(j) + ("\nFD " + base64.b64encode(d).decode() if d else "") for j, d in blocks)


def samples(block):
    bits = block[0]["bits"]
    return [v for b in block[1] for v in [b & (1 << bits) - 1] * ((b >> bits) + 1)]


def store(block, values):
    bits, out, i = block[0]["bits"], bytearray(), 0
    while i < len(values):
        n = 1
        while n < 1 << 8 - bits and i + n < len(values) and values[i + n] == values[i]: n += 1
        out.append(values[i] | n - 1 << bits); i += n
    block[0]["samples"], block[1] = len(values), out


def find(blocks, event, name=""):
    return next(b for b in blocks if b[0]["event"] == event and name in b[0].get("name", ""))


def frame_bytes(b): h = find(b, "frames", "1514")[0]; d = bytearray(base64.b64decode(h["rx"])); d[700] ^= 4; h["rx"] = base64.b64encode(d).decode()
def bad_as_good(b): find(b, "frames", "one bit wrong")[0]["marks"][0][1] = 1
def underrun(b): find(b, "frames", "1514")[0]["events"][1] |= 4
def identity(b): find(b, "load")[0]["identity"] = 0x22
def damage_missed(b): find(b, "load")[0]["bad"] = []
def controller_byte(b): find(b, "take")[0]["bytes"][0] ^= 1
def lost_capture(b): b.remove(find(b, "samples", "nominal/003"))
def cut_short(b): b.pop()


def on_frame(offset, count, flip):
    """Change samples of the transmit pair inside the 1,514-byte frame."""
    def change(b):
        block = find(b, "samples", "1514"); s = samples(block)
        edges, _ = check.pair([(n, v, 1) for n, v in enumerate(s)], 2, 3)
        at = check.manchester(edges, 30)[0][0]["start"] // 6 + offset
        for n in range(at, at + count): s[n] ^= flip
        store(block, s)
    return change


def on_usb(change_samples):
    """Change the first transaction, whose last packet is the device's reply."""
    def change(b):
        block = find(b, "samples", "usb nominal/000"); s = samples(block)
        ends = [n for n in range(1, len(s)) if s[n] and not s[n - 1]]      # the line leaves SE0
        store(block, change_samples(s, ends[-2], ends[-1]))
    return change


def late(s, host_end, _): return s[:host_end + 60] + [s[host_end + 60]] * 200 + s[host_end + 60:]
def early(s, host_end, _): return s[:host_end + 40] + s[host_end + 110:]
def reply_bit(s, _, end): return s[:end - 160] + [{1: 2, 2: 1}.get(v, v) for v in s[end - 160:end - 120]] + s[end - 120:]


CASES = {
    "chip identity 0x22": identity,
    "damaged program byte not noticed by the board": damage_missed,
    "a byte read by the controller changed": controller_byte,
    "a capture missing": lost_capture,
    "the end of the log missing": cut_short,
    "USB reply 5 bit times later": on_usb(late),
    "USB reply 1.75 bit times earlier": on_usb(early),
    "one bit of a USB reply inverted": on_usb(reply_bit),
    "one bit of a delivered Ethernet frame changed": frame_bytes,
    "bad Ethernet frame reported as good": bad_as_good,
    "transmit underrun reported": underrun,
    "one sent Ethernet bit inverted": on_frame(4000, 10, 0b1100),
    "TX- alone wrong for two samples in a frame": on_frame(3005, 2, 0b1000),
}


def main(plan=plan, cases=CASES):
    blocks, suite = parse(gzip.open(sys.argv[1], "rt").read()), plan.make("full")
    if check.judge(write(blocks), suite)["status"] != "PASS": raise SystemExit("needs a passing log")
    missed = 0
    for name, change in cases.items():
        b = copy.deepcopy(blocks); change(b); r = check.judge(write(b), suite)
        first = f"{r['failures'][0]['test']}: {r['failures'][0]['problems'][0][:70]}" if r["failures"] else "NOT CAUGHT"
        missed += r["status"] == "PASS"
        print(f"{name:47s} {first}")
    print(f"{len(cases) - missed} of {len(cases)} changes caught"); sys.exit(missed > 0)


if __name__ == "__main__":
    main()
