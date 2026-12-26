"""Build the two-channel candidate (ID 0x24) from the 0x23 sources.

The engine is the 0x23 engine with four edits, each matched exactly once. The
store and data store follow the same rule. The channel, the top and the frame
unit are written out in this folder. Nothing under src/ is written.
"""
import argparse
from pathlib import Path

from experiments.frame_unit import rtl as frame
from experiments.frame_unit.rtl import ROOT, edit
from experiments.timed_choice.rtl import CHOICE, ISSUE

HERE = Path(__file__).parent


def engine():
    t = frame.engine()
    # Exact-time choice, as qualified in the timed-choice experiment (A3).
    t = edit(t, "                                if (!wait_pin_valid) begin", ISSUE)
    t = edit(t, "                    end else if (wait_is_input && (latched_input == wait_level)) begin", CHOICE)
    t = edit(t, "wait_pin_next = instruction[29:27];\n                                    wait_level_next = instruction[26];\n                                    wait_timeout_skip_next = 1'b1;",
             "wait_pin_next = {3'b000, instruction[29:27]};\n                                    wait_level_next = instruction[26];\n                                    wait_timeout_skip_next = 1'b1;")
    # Events 16..31 and the queue moves, in encodings that fault in 0x23.
    t = edit(t, "    input wire [15:0] events, input wire [23:0] frame_head,\n", "    input wire [31:0] events, input wire [23:0] frame_head,\n    input wire move_ok, output wire move_op,\n")
    t = edit(t, "    reg [4:0] wait_pin;\n", "    reg [5:0] wait_pin;\n")
    t = edit(t, "    reg [4:0] wait_pin_next;\n", "    reg [5:0] wait_pin_next;\n")
    t = edit(t, "wait_pin[4] ? events[wait_pin[3:0]]", "wait_pin[5] ? events[wait_pin[4:0]]")
    t = edit(t, "wait_pin_next = 5'd0;", "wait_pin_next = 6'd0;")
    t = edit(t, "wait_pin_next = {2'b00, instruction[29:27]};", "wait_pin_next = {3'b000, instruction[29:27]};")
    t = edit(t, "    wire event_level = events[instruction[26:23]];\n", """    wire [4:0] event_index = {instruction[21], instruction[26:23]};
    wire event_level = events[event_index];
    wire move_word = event_word && instruction[21] && !instruction[20];
    // Two takes, or a take and a give, in one word are not a move.
    wire move_bad = (instruction[26] && (instruction[25] || instruction[24])) || (instruction[25] && instruction[24]);
""")
    t = edit(t, "    assign frame_op = frame_run && frame_send_word;\n", "    assign frame_op = frame_run && frame_send_word;\n    assign move_op = frame_run && move_word && !move_bad;\n")
    t = edit(t, """                                    if (instruction[21])
                                        state_next = Faulted;
                                    else if (instruction[20])      // JUMP
                                        abort_to(instruction[19:12]);
""", """                                    if (move_word) begin
                                        if (move_bad) state_next = Faulted;
                                        else if (move_ok) advance_pc();
                                        else abort_to(instruction[19:12]);
                                    end else if (instruction[20] && !instruction[21])   // JUMP
                                        abort_to(instruction[19:12]);
""")
    return edit(t, "wait_pin_next = {1'b1, instruction[26:23]};", "wait_pin_next = {1'b1, event_index};")


def data_store():
    """A program may load TX0 or TX1 from a queue. Loader writes go last, as before."""
    t = frame.data_store()
    t = edit(t, "    input wire live_alt, input wire [7:0] live_byte,\n", "    input wire live_alt, input wire [7:0] live_byte,\n    input wire take, input wire take_alt, input wire [7:0] take_byte,\n")
    return edit(t, "            if (ena && live_alt)\n", "            if (ena && take && !take_alt)\n                tx_payload <= take_byte;\n            if (ena && take && take_alt)\n                tx_payload_alt <= take_byte;\n            if (ena && live_alt)\n")


def sources(channels=2, depth_bits=6):
    top = edit((HERE / "project.v").read_text(), "parameter integer CHANNELS = 2", f"parameter integer CHANNELS = {channels}")
    top = edit(top, "parameter integer AW = 6", f"parameter integer AW = {depth_bits}")
    return {
        "project.v": top, "channel.v": (HERE / "channel.v").read_text(),
        "m1_engine.v": engine(), "m1_data_store.v": data_store(),
        "m1_program_store.v": frame.store(), "m1_input_sync.v": frame.input_sync(),
        "frame_unit.v": (HERE / "frame_unit.v").read_text(),
    }


def write(out, **kw):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = sources(**kw)
    for name, text in files.items():
        (out / name).write_text(text)
    return sorted(files)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True)
    p.add_argument("--channels", type=int, default=2)
    a = p.parse_args()
    print(write(a.out, channels=a.channels))
