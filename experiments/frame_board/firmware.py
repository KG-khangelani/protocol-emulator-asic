"""Chip programs for the board test: the USB device at any even number of clocks per bit.

This is a copy of experiments/frame_unit/usb.py with its waits as parameters. At 40
clocks per bit it must give exactly the words of the original; usb_board() checks that.
"""
from pathlib import Path

from experiments.frame_unit import usb
from experiments.frame_unit.chip import Asm, config
from experiments.frame_unit.usb import ACK, DATA0, DATA1, IN, NAK, OUT, SETUP, STALL

# The seven looks for a bus reset. At 8 clocks per bit one look costs about 8 clocks
# besides its wait, so looks are 11...13 clocks apart: about 1.5 bits. Two J-to-K edges
# are at least 2 bits apart, so edges cannot imitate two looks in a row.
RESET_40 = (0, 61, 67, 53, 71, 59, 66)
RESET_8 = (0, 8, 10, 9, 8, 10, 9)
TURN_8 = 24          # clocks; with the fixed path the reply starts 3.1...3.7 bit times after a packet
ROOT = Path(__file__).resolve().parents[2]


def usb_firmware(bit=40, turn=160, looks=RESET_40):
    a = Asm()
    reply, long = 30 * bit, min(4095, 4095 * bit // 40)

    def addressed():
        a.event("crc_b", 1, 0, "drop"); a.match(1, None, "drop"); a.match(2, 0, "drop", 0x07)

    def turnaround():
        if turn: a.wait(turn)

    a.label("drop"); a.frame("drop", "ack")
    a.label("idle"); a.event("rx_done", 1, long, "quiet")
    a.label("packet"); a.event("rx_err", 0, 0, "drop")
    a.match(0, IN, "not_in"); addressed()
    a.frame("drop", "ack"); turnaround()
    a.event("rx_empty", 1, 0, "nak")
    a.event("host2", 0, 0, "stall")
    a.event("tx_ready", 1, 0, "no_data")
    a.event("f0", 0, 0, "in1")
    a.frame(send=True, head=DATA0, payload=True, crc=1); a.goto("sent")
    a.label("in1"); a.frame(send=True, head=DATA1, payload=True, crc=1)
    a.label("sent"); a.event("tx_busy", 0, long, "sent")
    a.event("in_frame", 1, reply, "resend"); a.event("rx_done", 1, reply, "resend")
    a.event("rx_err", 0, 0, "resend"); a.match(0, ACK, "resend")
    a.frame("drop", "ack", "tx_commit", flip=[0]); a.goto("idle")
    a.label("resend"); a.frame("tx_rewind"); a.goto("idle")

    a.label("no_data"); a.event("host", 1, 0, "nak")
    a.event("f0", 0, 0, "empty1")
    a.frame(send=True, head=DATA0, crc=1); a.goto("sent0")
    a.label("empty1"); a.frame(send=True, head=DATA1, crc=1)
    a.label("sent0"); a.event("tx_busy", 0, long, "sent0")
    a.event("in_frame", 1, reply, "idle"); a.event("rx_done", 1, reply, "idle")
    a.event("rx_err", 0, 0, "idle"); a.match(0, ACK, "idle")
    a.frame("drop", "ack", "host_clear", flip=[0]); a.goto("idle")

    a.label("stall"); a.frame(send=True, head=STALL); a.goto("finish")
    a.label("nak"); a.frame(send=True, head=NAK)
    a.label("finish"); a.event("tx_busy", 0, long, "finish"); a.goto("idle")

    def body(name):
        a.event("in_frame", 1, reply, "drop")
        a.event("rx_done", 1, long, name + "_long"); a.goto(name + "_got")
        a.label(name + "_long"); a.event("rx_done", 1, long, "drop")
        a.label(name + "_got"); a.event("rx_err", 0, 0, "drop")
        a.match(0, 0x43, "packet", 0x77)

    a.label("not_in"); a.match(0, SETUP, "not_setup"); addressed()
    a.frame("drop", "ack"); body("setup"); a.event("crc_a", 1, 0, "drop"); a.match(0, DATA0, "drop")
    a.frame("commit", "ack", "host_clear", raise_=[0, 1, 2], lower=[3]); a.goto("reply")

    a.label("not_setup"); a.match(0, OUT, "drop"); addressed()
    a.event("rx_empty", 1, 0, "full")
    a.frame("drop", "ack", lower=[2]); body("out"); a.event("crc_a", 1, 0, "drop")
    a.event("host2", 0, 0, "refuse")
    a.match(0, DATA0, "is1")
    a.event("f1", 0, 0, "repeat"); a.goto("keep")
    a.label("is1"); a.match(0, DATA1, "drop")
    a.event("f1", 1, 0, "repeat")
    a.label("keep"); a.frame("commit", "ack", flip=[1]); a.goto("reply")
    a.label("repeat"); a.frame("drop", "ack")
    a.label("reply"); turnaround(); a.frame(send=True, head=ACK); a.goto("finish")
    a.label("full"); a.frame("drop", "ack"); body("full")
    a.frame("drop", "ack"); turnaround(); a.goto("nak")
    a.label("refuse"); a.frame("drop", "ack"); turnaround(); a.goto("stall")

    a.label("quiet")
    for k, gap in enumerate(looks):
        if gap:
            a.event("rx_done", 1, gap, f"low{k}"); a.goto("packet")
        a.label(f"low{k}"); a.wait_pin(0, 0, 0, "idle"); a.wait_pin(1, 0, 0, "idle")
    a.frame("drop", "ack", raise_=[3], lower=[0, 1, 2]); a.goto("idle")
    return a.build(), dict(a.labels)


def usb_board():
    """Program and configuration for 1.5 Mbit/s from a 12 MHz clock."""
    assert usb_firmware()[0] == usb.firmware(), "the copy no longer matches the original"
    cfg = config(4, stuff=1, skip=1, hold=1, sync=0x80, a=(16, 0xA001, 0xB001), b=(5, 0x14, 0x06))
    assert cfg[1:] == usb.CFG[1:]
    return usb_firmware(8, TURN_8, RESET_8)[0], cfg
