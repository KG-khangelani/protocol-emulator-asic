"""Build the two-channel candidate (ID 0x24) from the 0x23 sources.

The engine, the store and the data store are the 0x23 ones with the edits below,
each matched exactly once. The channel, the top, the frame
unit and the reset are written out in this folder. Nothing under src/ is written.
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
    // One word moves one byte, and every unused bit must be zero.
    wire move_take = instruction[26] || instruction[25];
    wire move_give = instruction[24];
    wire move_literal = {instruction[9], instruction[23:22]} == 3'b001;
    wire move_bad = move_take ? ((instruction[26] && instruction[25]) || move_give || (instruction[23:22] != 2'd0) ||
                                 instruction[10] || (instruction[9:8] == 2'b11) || (instruction[7:0] != 8'd0)) :
                    move_give ? (!move_literal && (instruction[7:0] != 8'd0)) :
                                ((instruction[23:22] != 2'd0) || (instruction[19:12] != 8'd0) || (instruction[11:9] != 3'd0));
    // Stay on this word until the move works. Loop and shift state stay as they are.
    wire move_waits = move_take ? instruction[11] : instruction[8];
    wire event_bad = event_index >= 5'd29;
""")
    t = edit(t, "    assign frame_op = frame_run && frame_send_word;\n", "    assign frame_op = frame_run && frame_send_word;\n    assign move_op = frame_run && move_word && !move_bad;\n")
    t = edit(t, """                                    if (instruction[21])
                                        state_next = Faulted;
                                    else if (instruction[20])      // JUMP
                                        abort_to(instruction[19:12]);
""", """                                    if (move_word) begin
                                        if (move_bad) state_next = Faulted;
                                        else if (move_ok) advance_pc();
                                        else if (!move_waits) abort_to(instruction[19:12]);
                                    end else if (instruction[20] && !instruction[21])   // JUMP
                                        abort_to(instruction[19:12]);
                                    else if (event_bad)
                                        state_next = Faulted;
""")
    t = edit(t, "wait_pin_next = {1'b1, instruction[26:23]};", "wait_pin_next = {1'b1, event_index};")
    # SET bits 25:24: pin values from TX0. 01 its low half to pins 3..0, 10 its high half, 11 the whole byte.
    t = edit(t, "wire set_valid = (instruction[29:24] == 6'b0);", """wire set_valid = (instruction[29:26] == 4'b0);
    wire [7:0] set_value = {(&instruction[25:24]) ? tx_payload[7:4] : instruction[7:4],
                            instruction[24] ? tx_payload[3:0] : instruction[25] ? tx_payload[7:4] : instruction[3:0]};""")
    t = edit(t, "                                    gpio_value_next = (gpio_value & ~instruction[23:16]) |\n                                                  (instruction[7:0] & instruction[23:16]);",
             "                                    gpio_value_next = (gpio_value & ~instruction[23:16]) |\n                                                  (set_value & instruction[23:16]);")
    # SHIFT_BURST bit 1: send the register that bit 0 names, not the alternating one.
    t = edit(t, "(instruction[4:0] == 5'd0);", "(instruction[4:2] == 3'd0) && (instruction[1] || !instruction[0]);")
    return edit(t, "(instruction_shift_burst ? shift_tx_slot : instruction[1])",
                "(instruction_shift_burst ? (instruction[1] ? instruction[0] : shift_tx_slot) : instruction[1])")


def store():
    """A valid bank write also forgets an earlier loader error, so one bad write needs no chip reset."""
    t = frame.store()
    t = edit(t, "ena && load_mode && load_write && !load_error;", "ena && load_mode && load_write && (!load_error || load_bank);")
    return edit(t, "                    program_bank <= data_in[4:0];\n", "                    program_bank <= data_in[4:0];\n                    load_error <= 1'b0;\n")


def data_store():
    """A program may load TX0 or TX1 from a queue. Reads and loader writes have their own addresses.
    A take and a loader write never meet, because a channel that is being loaded is stopped."""
    t = frame.data_store()
    t = edit(t, "    input wire live_alt, input wire [7:0] live_byte,\n", "    input wire live_alt, input wire [7:0] live_byte,\n    input wire take, input wire take_alt, input wire [7:0] take_byte,\n")
    t = edit(t, "    input wire [4:0] register_address, input wire [7:0] data_in,\n", "    input wire [4:0] register_address, input wire [7:0] data_in,\n    input wire [4:0] read_address,\n")
    t = edit(t, "        case (register_address)\n", "        case (read_address)\n")
    return edit(t, "            if (ena && live_alt)\n", "            if (ena && take && !take_alt)\n                tx_payload <= take_byte;\n            if (ena && take && take_alt)\n                tx_payload_alt <= take_byte;\n            if (ena && live_alt)\n")


def sources(channels=2, depth_bits=6):
    top = edit((HERE / "project.v").read_text(), "parameter integer CHANNELS = 2", f"parameter integer CHANNELS = {channels}")
    top = edit(top, "parameter integer AW = 6", f"parameter integer AW = {depth_bits}")
    return {
        "project.v": top, "channel.v": (HERE / "channel.v").read_text(), "reset.v": (HERE / "reset.v").read_text(),
        "m1_engine.v": engine(), "m1_data_store.v": data_store(),
        "m1_program_store.v": store(), "m1_input_sync.v": frame.input_sync(),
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
