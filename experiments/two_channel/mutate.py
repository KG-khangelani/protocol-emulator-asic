"""Break the two-channel chip on purpose, one fault at a time, and check that a proof or a test notices.

A fault counts as found only by a counterexample from reset (a task of prove.py that ends in
FAIL) or by a failing test. With a fault a task only searches the first clocks after reset, for
a proof that merely stops going through would not count. The tests
are those of test_two_channel*.py that `tests` names, with the whole 0x23 suite on the new chip and
the outside CAN controller. They run only when no proof has found the fault. Results are kept one
file per fault, so a stopped run goes on where it ended.
"""
import argparse
import functools
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from experiments.two_channel import chip, prove, rtl

ROOT = rtl.ROOT
F, C, T, E, D, S, M, R = ("frame_unit.v channel.v project.v m1_engine.v m1_data_store.v m1_input_sync.v m1_program_store.v reset.v").split()
# name, file, text, replacement. The engine and the data store are written by rtl.py.
CAN = [
    ("stuffing after six equal bits", F, "wire stuff_now = can ? (tones == 3'd5)", "wire stuff_now = can ? (tones == 3'd6)"),
    ("stuffed bit always zero", F, "stuff_now ? (can && !cur_bit)", "stuff_now ? 1'b0"),
    ("run of equal bits starts at zero", F, "(next_bit == cur_bit) ? tones + 3'd1 : 3'd1;", "(next_bit == cur_bit) ? tones + 3'd1 : 3'd0;"),
    ("CRC sent inverted", F, "wire crc_bit = can ? tcrc_a[0]", "wire crc_bit = can ? ~tcrc_a[0]"),
    ("low bit first", F, "wire data_bit = can ? tshift[7]", "wire data_bit = can ? tshift[0]"),
    ("filler bits sent", F, "(tbit == 5'd2) && data_bit;", "(tbit == 5'd2) && 1'b0;"),
    ("filler skipped in base frames", F, "(tbit == 5'd2) && data_bit;", "(tbit == 5'd2);"),
    ("start bit sent twice", F, "tbit <= 5'd5; tpre <= 3'd0;", "tbit <= 5'd4; tpre <= 3'd0;"),
    ("send after a short pause", F, "(quiet == 4'd11);\n    assign bus_lost", "(quiet >= 4'd3);\n    assign bus_lost"),
    ("send after ten idle bits", F, "(quiet == 4'd11);\n    assign bus_lost", "(quiet >= 4'd10);\n    assign bus_lost"),
    ("cannot join a start bit", F, "assign bus_start = hard_sync || ", "assign bus_start = "),
    ("lost arbitration ignored", F, "assign bus_lost = c_sample &&", "assign bus_lost = 1'b0 &&"),
    ("only a lost one lets go", F, "line_drive && (line_in[0] != cur_bit)", "line_drive && !line_in[0] && cur_bit"),
    ("lost arbitration not reported", F, "tstate <= TIdle; line_drive <= 1'b0; tx_under <= 1'b1;", "tstate <= TIdle; line_drive <= 1'b0;"),
    ("last bit driven one clock longer", F, "idle level\n                        tstate <= TIdle; line_drive <= 1'b0;", "idle level\n                        tstate <= TIdle;"),
    ("stuffed bit after the CRC missing", F, "if (stuff_now) begin          // a final", "if (stuff_now && !can) begin          // a final"),
    ("stuffed bit after the CRC has the wrong level", F, "line_out <= {cur_bit, !cur_bit}; end", "line_out <= {!cur_bit, cur_bit}; end"),
    ("CRC A starts at ones", F, "wire [31:0] init_a = can ? 32'd0 :", "wire [31:0] init_a ="),
    ("CRC B starts at ones", F, "wire [15:0] init_b = can ? 16'd0 :", "wire [15:0] init_b ="),
    ("waiting send survives a flush", F, "if (tx_cut || (!armed && tx_none)) begin", "if (!armed && tx_none) begin"),
    ("send with an empty queue waits for ever", F, "if (tx_cut || (!armed && tx_none)) begin", "if (tx_cut) begin"),
    ("bits sampled in the middle", F, "wire [11:0] spot = {4'd0, half} + quarter;", "wire [11:0] spot = {4'd0, half};"),
    ("no hard synchronization", F, "wire hard_sync = fall &&", "wire hard_sync = 1'b0 && fall &&"),
    ("sender follows its own edges", F, "wire own_edge = line_drive && !cur_bit;", "wire own_edge = 1'b0;"),
    ("late edges ignored", F, "wire late_edge = may_sync &&", "wire late_edge = 1'b0 && may_sync &&"),
    ("late edges correct without a limit", F, "(rcnt > quarter) ? rcnt + 12'd1 - quarter : 12'd1", "12'd1"),
    ("early edges ignored", F, "wire early = may_sync && (rcnt > spot);", "wire early = 1'b0;"),
    ("receiver keeps stuffed bits", F, "wire drop_bit = can ? in_frame && (rones == 3'd5)", "wire drop_bit = can ? 1'b0"),
    ("stuffing error ignored", F, "(can ? (raw == last_level) : raw)", "(can ? 1'b0 : raw)"),
    ("stuffing error does not end the frame", F, "(can && stuff_bad) || (bit_bad && in_frame)};", "(bit_bad && in_frame)};"),
    ("frame starts after seven quiet bits", F, "wire bus_free = quiet >= 4'd10;", "wire bus_free = quiet >= 4'd7;"),
    ("extended frames read as base frames", F, "&& (rbit == 3'd2) && raw;", "&& (rbit == 3'd2) && 1'b0;"),
    ("length field above eight taken as it is", F, "rnext[3] ? 4'd8 : rnext[3:0]", "rnext[3:0]"),
    ("remote frame expects data", F, "(c_part == CHead) && !rnext[6] && (rnext[3:0]", "(c_part == CHead) && (rnext[3:0]"),
    ("received CRC one bit short", F, "c_left <= 4'd15;", "c_left <= 4'd14;"),
    ("last stuffed bit not awaited", F, "(c_last && (run_next != 3'd5))", "c_last"),
    ("CRC result taken after a byte", F, "can ? c_end[0] : byte_was", "byte_was"),
    ("start bit not counted for stuffing", F, "rshift <= 8'd0; rones <= 3'd1;", "rshift <= 8'd0; rones <= 3'd0;"),
    ("quiet after six bits", F, "line_drive, quiet >= 4'd7}", "line_drive, quiet >= 4'd6}"),
    ("sending event while waiting for the bus", F, "!tx_none, line_drive, quiet", "!tx_none, tx_busy, quiet"),
    ("filler skipped one byte late", F, "(tpre == 3'd2) && (tbit == 5'd2)", "(tpre == 3'd3) && (tbit == 5'd2)"),
    ("base header one byte short", F, "c_part <= CHead; c_left <= 4'd3;", "c_part <= CHead; c_left <= 4'd2;"),
    ("extended header one byte short", F, "c_long <= 1'b1; c_left <= 4'd4;", "c_long <= 1'b1; c_left <= 4'd3;"),
    ("filler bits received as ones", F, "rshift <= {rnext[3:0], 4'd0};", "rshift <= {rnext[3:0], 4'hf};"),
    ("a long quiet time wraps", F, "(quiet == 4'd11) ? 4'd11 : quiet + 4'd1;", "quiet + 4'd1;"),
    ("both pins driven", C, "one_wire ? 2'b01 : 2'b11", "2'b11"),
]
QUEUES = [
    ("take from an empty queue", F, "assign take_tx_ok = !tx_none && !tx_busy;", "assign take_tx_ok = !tx_busy;"),
    ("take while sending", F, "assign take_tx_ok = !tx_none && !tx_busy;", "assign take_tx_ok = !tx_none;"),
    ("take in the clock of a host read", F, "assign take_rx_ok = rx_any && !host_pop;", "assign take_rx_ok = rx_any;"),
    ("give in the clock of a host write", F, "run && tx_room && !host_push;", "run && tx_room;"),
    ("a channel without a program takes bytes", F, "run && tx_room && !host_push;", "tx_room && !host_push;"),
    ("a full queue takes bytes", F, "run && tx_room && !host_push;", "run && !host_push;"),
    ("end mark from the other channel lost", F, "wire push_last = host_push ? host_last : peer_last;", "wire push_last = host_last;"),
    ("host byte in place of the other channel's", F, "wire [7:0] push_byte = host_push ? host_byte : peer_byte;", "wire [7:0] push_byte = host_byte;"),
    ("nothing passes between the channels", F, "host_push ? host_room : (peer_give && tx_room);", "host_push && host_room;"),
    ("an end byte enters a full transmit queue", F, "(host_last && (tx_count != Depth))", "host_last"),
    ("receive queue overwrites", F, "wire rx_full = ended ?", "wire rx_full = 1'b0 && ended ?"),
    ("end mark of a take from the receive queue lost", F, "        else if (ena && take_rx && take_rx_ok) took_last <= rx_front[8];\n", ""),
    ("a failed take changes the end mark", F, "else if (ena && take_tx && take_tx_ok) took_last", "else if (ena && take_tx) took_last"),
    ("given byte not visible", F, "if (rx_stream || put_give) rx_ok", "if (rx_stream) rx_ok"),
    ("a give uses the last place", F, "!rx_part && (rx_used < Depth - One)", "!rx_part && (rx_used != Depth)"),
    ("a give hides a received byte", F, "assign give_ok = !rx_offer &&", "assign give_ok ="),
    ("given byte loses its mark", F, "{1'b0, give_last, give_byte}", "{1'b0, 1'b0, give_byte}"),
    ("given byte marked bad", F, "{1'b0, give_last, give_byte}", "{give_last, give_last, give_byte}"),
    ("half full one byte late", F, "rx_used >= (Depth >> 1)", "rx_used > (Depth >> 1)"),
    ("event 18 sees only whole frames", F, "took_last, !tx_none,", "took_last, tx_frames != 0,"),
    ("frames from the other channel not counted", F, "((tx_push && push_last) ? One", "((tx_push && host_push && host_last) ? One"),
    ("a take gives no room back", F, "end else if (tx_take) tx_base", "end else if (unit_take) tx_base"),
    ("receiver cannot be turned off", F, "wire muted = (tx_busy && !split_pins) || rx_off;", "wire muted = tx_busy && !split_pins;"),
    ("CAN and receiver bits swapped", F, "wire can    = chain[0];", "wire can    = chain[1];"),
    ("a take reads the wrong queue", F, "assign take_byte = take_rx ? rx_front[7:0] : tx_front[7:0];", "assign take_byte = tx_front[7:0];"),
    ("a take leaves the received byte", F, "if ((host_pop || take_rx) && rx_any)", "if (host_pop && rx_any)"),
    ("bytes of an unfinished frame can be taken", F, "wire rx_any = rx_ok != rx_rd;", "wire rx_any = rx_wr != rx_rd;"),
    ("an empty queue shows an old byte", F, "assign rx_front = !rx_any ? 10'd0 :", "assign rx_front = 1'b0 ? 10'd0 :"),
    ("eight bytes wait means nine", F, "(tx_wait >= 8)", "(tx_wait >= 9)"),
]
LEGACY = [
    ("partial byte accepted", F, "wire odd_bits = !manchester &&", "wire odd_bits = 1'b0 &&"),
    ("overflow hidden from the CRC event", F, "good_a_held && !rx_lost, in_frame", "good_a_held, in_frame"),
    ("overflow not marked bad", F, "rx_err || rx_lost || odd_bits", "rx_err || odd_bits"),
    ("emptying does not end a send", F, "wire tx_stop = tx_none || tx_cut;", "wire tx_stop = tx_none;"),
    ("late edge loses the byte", F, "m_quiet && !(m_bit && in_frame)", "m_quiet"),
    ("receiver hears itself", F, "(tx_busy && !split_pins) || rx_off", "rx_off"),
    ("resend starts one byte late", F, "if (op_tx_rewind) tx_rd <= tx_base;", "if (op_tx_rewind) tx_rd <= tx_base + One;"),
    ("commit forgets the count of sent frames", F, "op_tx_commit ? tx_sent : ", "op_tx_commit ? One : "),
    ("drop acts on streamed bytes", F, "if (op_rx_drop && !rx_stream)", "if (op_rx_drop)"),
    ("extra bits spoil the CRC", F, "can ? c_end[0] : byte_was", "can ? c_end[0] : bit_strobe"),
    ("edge age ignored", F, "(half_in != prev) ? 12'd32 : 12'd0", "12'd0"),
    ("falling edge sample late", S, "always @(negedge clk) half_fall", "always @(posedge clk) half_fall"),
]
CHANNEL = [
    ("take fills the wrong register", C, ".take_alt(word[26])", ".take_alt(word[25])"),
    ("copy reads the queue", C, "= word[9] ? rx_result : queue_byte;", "= queue_byte;"),
    ("copy needs a waiting byte", C, "move_take ? (word[9] || (word[8] ?", "move_take ? ((word[8] ?"),
    ("copy also removes a byte", C, "(word[9:8] == 2'b00)", "!word[8]"),
    ("take looks at the wrong queue", C, "word[8] ? take_rx_ok : take_tx_ok", "word[8] ? take_tx_ok : take_rx_ok"),
    ("give sends the wrong register", C, "3'd3: give_byte = tx_payload;", "3'd3: give_byte = tx_payload_alt;"),
    ("give sends outputs, not inputs", C, "3'd2: give_byte = sampled_inputs;", "3'd2: give_byte = gpio_value;"),
    ("give sends the last byte for a constant", C, "3'd1: give_byte = word[7:0];", "3'd1: give_byte = rx_result;"),
    ("give reaches both channels", C, ".give(give && !word[10])", ".give(give)"),
    ("local give also reaches the other channel", C, "assign peer_give = give && word[10] && ena;", "assign peer_give = give && ena;"),
    ("give to the other channel looks at this queue", C, "word[10] ? peer_ok : give_ok", "give_ok"),
    ("parity counts moves that failed", C, "else if (move_op && move_ok) parity", "else if (move_op) parity"),
    ("parity ignores takes", C, "(^(move_take ? take_byte : give_byte))", "(!move_take && ^give_byte)"),
    ("every flag word clears the parity", C, "parity <= parity && !word[8];", "parity <= 1'b0;"),
    ("no flag word clears the parity", C, "parity <= parity && !word[8];", "parity <= parity;"),
    ("flags cannot be cleared", C, "(flags & ~word[3:0]) | word[7:4]", "flags | word[7:4]"),
    ("the other channel sees f4", C, "assign flag_out = flags[3];", "assign flag_out = flags[0];"),
    ("events 21 and 22 swapped", C, "host_flag3, peer_ok, peer_flag, more_events", "host_flag3, peer_flag, peer_ok, more_events"),
    ("host flag 3 cannot be cleared", C, "(command == 4'd12)) host_flag3", "(command == 4'd13)) host_flag3"),
    ("host flag 3 not shown", C, "{tx_shown, host_flag3,", "{tx_shown, 1'b0,"),
    ("receive count wraps", C, "(rx_count > 31) ? 5'd31 : rx_count[4:0]", "rx_count[4:0]"),
    ("transmit count wraps", C, "(tx_count > 31) ? 5'd31 : tx_count[4:0]", "tx_count[4:0]"),
    ("room ends one byte early", C, "tx_count <= ({1'b1", "tx_count < ({1'b1"),
    ("exact count not exact", C, "{{(7-AW){1'b0}}, tx_count}", "{3'd0, tx_shown}"),
    ("interface ID of the old chip", C, "8'h24", "8'h23"),
    ("the loader writes both channels", C, "wire write_here = load_write && chosen;", "wire write_here = load_write;"),
    ("a byte for TX1 is also queued", C, ".host_push(host_push && !host_alt)", ".host_push(host_push)"),
    ("loading does not reset the unit", C, ".run(engine_rst_n)", ".run(rst_n && ready)"),
    ("flags survive load mode", C, "if (!engine_rst_n) begin\n            flags", "if (!rst_n) begin\n            flags"),
    ("program pins win over the unit", C, "(gpio_value & ~unit_pins) | ({6'd0, line_out} & unit_pins)", "(gpio_value & gpio_oe) | ({6'd0, line_out} & unit_pins & ~gpio_oe)"),
]
TOP = [
    ("channel B hears pins unturned", T, ".pin_in({uio_in[3:0], uio_in[7:4]})", ".pin_in(uio_in)"),
    ("channel B enables pins unturned", T, "{b_oe[3:0], b_oe[7:4]}", "b_oe"),
    ("channel B wins", T, "wire [7:0] from_b = b_oe_here & ~a_oe;", "wire [7:0] from_b = b_oe_here;"),
    ("channel B cannot drive", T, "a_oe | b_oe_here;", "a_oe;"),
    ("a reset keeps the choice", T, "if (!clean_n) chosen_b <= 1'b0;\n        else if (ena) begin", "if (ena) begin"),
    ("the loader cannot choose", T, "chosen_b <= uio_in[0];", "chosen_b <= chosen_b;"),
    ("live choice does nothing", T, "(command == 4'd10)) chosen_b <= 1'b1;", "(command == 4'd10)) chosen_b <= 1'b0;"),
    ("a new choice keeps the marks", T, "(command == 4'd6) || (command == 4'd9) || (command == 4'd10)", "(command == 4'd6)"),
    ("the host needs two programs", T, "wire host_run = clean_n && !load_mode;", "wire host_run = clean_n && !load_mode && ready_a && ready_b;"),
    ("host bytes reach both queues", T, ".host_push(byte_new && !chosen_b && !live_a)", ".host_push(byte_new && !live_a)"),
    ("a read removes a byte from both", T, ".host_pop(pop_new && chosen_b)", ".host_pop(pop_new)"),
    ("commands reach both channels", T, ".host_command(command_new && !chosen_b)", ".host_command(command_new)"),
    ("B gets its own end mark", T, ".from_peer_last(a_last)", ".from_peer_last(b_last)"),
    ("B sees its own flag", T, ".peer_flag(a_flag)", ".peer_flag(b_flag)"),
    ("A sees its own room", T, ".peer_ok(b_ok)", ".peer_ok(a_ok)"),
    ("selector 14 not in run mode", T, "both_here ? both : chosen_b ? register_b", "chosen_b ? register_b"),
    ("selector 14 swaps the channels", T, "ready_b, summary_b, summary_a}", "ready_b, summary_a, summary_b}"),
    ("a new choice keeps half a byte", T, "next_last <= 1'b0; next_alt <= 1'b0; nibble_high <= 1'b0;\n                end", "next_last <= 1'b0; next_alt <= 1'b0;\n                end"),
    ("channel A cannot be chosen again", T, "(command == 4'd9)) chosen_b <= 1'b0;", "(command == 4'd9)) chosen_b <= chosen_b;"),
    ("the loader reads A only", T, "chosen_b ? loader_b : loader_a;", "loader_a;"),
    ("the host reads A only", T, "chosen_b ? register_b : register_a;", "register_a;"),
    ("A hears itself, not B", T, ".from_peer(b_give)", ".from_peer(a_give)"),
    ("status always of A", T, "chosen_b ? status_b : status_a;", "status_a;"),
]
ENGINE = [
    ("two takes in one word", E, "wire move_bad = ", "wire move_bad = 1'b0 && "),
    ("a word with two takes also moves", E, "move_word && !move_bad;", "move_word;"),
    ("a failed move does not jump", E, "else if (move_ok) advance_pc();", "else if (1'b1) advance_pc();"),
    ("moves while the chip is disabled", E, "wire frame_run = rst_n && ena &&", "wire frame_run = rst_n &&"),
    ("events above 15 alias at once", E, "wire [4:0] event_index = {instruction[21], ", "wire [4:0] event_index = {1'b0, "),
    ("events above 15 alias while waiting", E, "wait_pin_next = {1'b1, event_index};", "wait_pin_next = {2'b10, instruction[26:23]};"),
    ("events above 15 jump", E, "(instruction[20] && !instruction[21])", "(instruction[20])"),
    ("exact choice one clock early", E, "wait_left_next = {7'd0, instruction[7:0], 1'b1};", "wait_left_next = {7'd0, instruction[7:0], 1'b0};"),
    ("exact choice acts on the first match", E, "if (wait_left == 16'd1)\n                            abort_to((latched", "if ((wait_left == 16'd1) || (latched_input == wait_level))\n                            abort_to((latched"),
    ("exact choice swaps its targets", E, "(latched_input == wait_level) ? loop_start : wait_failure_pc", "(latched_input != wait_level) ? loop_start : wait_failure_pc"),
    ("exact choice reads another pin", E, "wait_pin_next = {3'b000, instruction[29:27]};\n                                    wait_level_next = instruction[26];\n                                    wait_timeout_skip_next = 1'b1;",
     "wait_pin_next = {4'b0000, instruction[28:27]};\n                                    wait_level_next = instruction[26];\n                                    wait_timeout_skip_next = 1'b1;"),
    ("a take fills both registers", D, "if (ena && take && take_alt)", "if (ena && take)"),
    ("a take beats a live write", D, "if (ena && live_alt)", "if (ena && live_alt && !(take && take_alt))"),
    ("a take while the chip is disabled", D, "if (ena && take && !take_alt)", "if (take && !take_alt)"),
]
BITS = [      # CAN: edges and wrong bits
    ("a second edge between two samples counts", F, "wire may_sync = fall && last_level && !synced;", "wire may_sync = fall && last_level;"),
    ("an edge after a low sample counts", F, "wire may_sync = fall && last_level && !synced;", "wire may_sync = fall && !synced;"),
    ("an early edge is not the one correction", F, "else if (hard_sync || early || late_edge) synced", "else if (hard_sync || late_edge) synced"),
    ("a late edge is not the one correction", F, "else if (hard_sync || early || late_edge) synced", "else if (hard_sync || early) synced"),
    ("only one correction in a frame", F, "if (c_sample) synced <= 1'b0;", "if (c_sample && !in_frame) synced <= 1'b0;"),
    ("a second edge before the start bit's sample restarts the clock", F, "wire hard_sync = fall && !synced && !in_frame", "wire hard_sync = fall && !in_frame"),
    ("the edge of a start bit is not the one correction", F, "else if (hard_sync || early || late_edge) synced", "else if (early || late_edge) synced"),
    ("a disturbed gap passes in silence", F, "if (bit_bad || gap_bad) begin", "if (bit_bad) begin"),
    ("a gap is watched before the program is ready", F, "&& (guard || op_rx_ack);", ";"),
    ("a gap is never watched", F, "&& (guard || op_rx_ack);", "&& guard;"),
    ("a gap is watched for one clock", F, "&& (guard || op_rx_ack);", "&& op_rx_ack;"),
    ("a disturbed gap is reported again and again", F, "guard <= !in_frame && !gap_bad &&", "guard <= !in_frame &&"),
    ("the gap is still watched after the next frame", F, "guard <= !in_frame && !gap_bad &&", "guard <= !gap_bad &&"),
    ("a bus that stays low is a disturbed gap", F, "&& !line_in[0] && (quiet != 4'd0);", "&& !line_in[0];"),
    ("a low bit that reads high is no error", F, "wire bit_bad = bus_lost && (!cur_bit || (", "wire bit_bad = bus_lost && (1'b0 || ("),
    ("a wrong high bit after the header is no error", F, "(!cur_bit || (in_frame && (c_part != CHead)))", "!cur_bit"),
    ("a lost arbitration is an error", F, "(!cur_bit || (in_frame && (c_part != CHead)))", "1'b1"),
    ("a wrong bit does not end the frame", F, "(can && stuff_bad) || (bit_bad && in_frame)};", "(can && stuff_bad)};"),
    ("a wrong start bit does not end the send", F, "if (!in_frame) rx_done <= 1'b1; end", "end"),
    ("a wrong bit raises no error", F, "begin rx_err <= 1'b1; if (!in_frame)", "begin if (!in_frame)"),
]
CUT = [       # NRZI frames that lost their end, and dropped ones
    ("a cut-off frame never ends", F, "wire gone = stuff && raw && (quiet == 4'd15);", "wire gone = 1'b0;"),
    ("a cut-off frame ends one bit early", F, "raw && (quiet == 4'd15);", "raw && (quiet == 4'd14);"),
    ("a frame without stuffing is cut off", F, "wire gone = stuff && raw &&", "wire gone = raw &&"),
    ("a change in the sixteenth bit does not count", F, "wire gone = stuff && raw &&", "wire gone = stuff &&"),
    ("a change does not end the quiet time", F, "quiet <= !raw ? 4'd0 : (quiet == 4'd15)", "quiet <= (quiet == 4'd15)"),
    ("a long quiet NRZI time wraps", F, "(quiet == 4'd15) ? 4'd15 : quiet + 4'd1;", "quiet + 4'd1;"),
    ("a drop leaves a good end", F, "(op_rx_drop && !rx_stream && in_frame && !ended && hold_valid)", "1'b0"),
    ("a drop outside a frame hides a good CRC", F, "!rx_stream && in_frame && !ended && hold_valid)", "!rx_stream && !ended)"),
    ("a drop before the first byte spoils the frame", F, "in_frame && !ended && hold_valid)", "in_frame && !ended)"),
    ("a drop in the clock of the end hides a good CRC", F, "in_frame && !ended && hold_valid)", "in_frame && hold_valid)"),
    ("a drop in stream mode spoils the frame", F, "(op_rx_drop && !rx_stream && in_frame && !ended", "(op_rx_drop && in_frame && !ended"),
]
PLACES = [    # last places, lost bytes, resend, gives inside a frame
    ("any byte takes the last place", F, "tx_room || (host_last && (tx_count != Depth));", "tx_count != Depth;"),
    ("the last place stays empty", F, "tx_room || (host_last && (tx_count != Depth));", "tx_room;"),
    ("a give to the last place is reported as done", F, "run && tx_room && !host_push;", "run && (tx_count != Depth) && !host_push;"),
    ("the last two places are kept", F, "wire tx_room = tx_count < Depth - One;", "wire tx_room = tx_count < Depth - One - One;"),
    ("a lost byte is not reported", F, "if (host_push && !host_room) tx_lost <= 1'b1;", ""),
    ("every byte is reported as lost", F, "if (host_push && !host_room) tx_lost", "if (host_push) tx_lost"),
    ("a give that finds no place is reported to the host", F, "if (host_push && !host_room) tx_lost", "if ((host_push && !host_room) || (peer_give && !tx_room)) tx_lost"),
    ("emptying the queue keeps the report", F, "tx_lost <= 1'b0;\n        end else if (ena) begin", "tx_lost <= rst_n && run && tx_lost;\n        end else if (ena) begin"),
    ("a stopped channel keeps the report", F, "tx_lost <= 1'b0;\n        end else if (ena) begin", "tx_lost <= rst_n && !run && tx_lost;\n        end else if (ena) begin"),
    ("a given byte splits a frame", F, "!rx_part && (rx_used < Depth - One)", "(rx_used < Depth - One)"),
    ("a give waits for the end of every frame", F, "!rx_part && (rx_used < Depth - One)", "1'b0"),
    ("a give shows a frame that is not decided", F, "!rx_offer && (rx_wr == rx_ok) &&", "!rx_offer &&"),
    ("a give waits after a drop until the frame ends", F, "if (ended || (op_rx_drop && !rx_stream)) rx_part", "if (ended) rx_part"),
    ("a drop in stream mode forgets the stored part", F, "if (ended || (op_rx_drop && !rx_stream)) rx_part", "if (ended || op_rx_drop) rx_part"),
    ("a give waits for ever after the first frame", F, "if (ended || (op_rx_drop && !rx_stream)) rx_part", "if (op_rx_drop && !rx_stream) rx_part"),
    ("a keep shows a part of a frame", F, "if (op_rx_commit && !rx_stream) rx_ok <= rx_end;", "if (op_rx_commit && !rx_stream) rx_ok <= rx_wr;"),
    ("the end of a frame is not noted", F, "if (rx_stream || put_give || ended) rx_end", "if (rx_stream || put_give) rx_end"),
    ("a given byte is not noted as whole", F, "if (rx_stream || put_give || ended) rx_end", "if (rx_stream || ended) rx_end"),
    ("a streamed byte is not noted as whole", F, "if (rx_stream || put_give || ended) rx_end", "if (put_give || ended) rx_end"),
    ("a drop leaves the end of what it took", F, "begin rx_wr <= rx_ok; rx_end <= rx_ok; end", "rx_wr <= rx_ok;"),
    ("a resend moves back while sending", F, "&& tx_hold && !tx_busy;", "&& tx_hold;"),
]
THIRD = [     # what the third attack found
    ("a forget acts while sending", F, "op && op_word[19] && !tx_busy;", "op && op_word[19];"),
    ("sent bytes that are kept still count as waiting", F, "(tx_wait >= 8)", "(tx_count >= 8)"),
    ("CRC skip knows only the header byte", F, "!(crc_skip && tx_first)", "!(crc_skip && (tstate == THead))"),
    ("CRC skip leaves out every byte", F, "!(crc_skip && tx_first)", "!crc_skip"),
    ("CRC skip works only once", F, "level <= idle_level; tx_first <= 1'b1;", "level <= idle_level;"),
    ("CRC skip also leaves out the byte after the header", F, "if ((tstate == THead) || (tstate == TPay)) tx_first", "if (tstate == TPay) tx_first"),
    ("a last stuffed Manchester bit is sent as a level", F, "else if (manchester) begin cur_bit <= 1'b0; line_out <= 2'b01; end", ""),
    ("a last stuffed Manchester bit has the wrong second half", F, "begin cur_bit <= 1'b0; line_out <= 2'b01; end", "begin line_out <= 2'b01; end"),
    ("an own send leaves a covered frame good", F, "if (in_frame && muted) rx_err <= 1'b1;", ""),
    ("a short frame matches with bytes of the last one", F, "rbit <= 3'd0; head <= 24'd0;", "rbit <= 3'd0;"),
    ("a missed frame leaves no mark", F, "{ended ? rx_bad : rx_missed, ended, hold}", "{ended && rx_bad, ended, hold}"),
    ("the mark stays for ever", F, "else if (rx_put && !ended) rx_missed <= 1'b0;", ""),
    ("a last byte takes the mark away unseen", F, "else if (rx_put && !ended) rx_missed", "else if (rx_put) rx_missed"),
    ("a missed frame leaves the mark also in keep mode", F, "rx_offer && rx_full && rx_stream) rx_missed", "rx_offer && rx_full) rx_missed"),
    ("a lost byte is taken for a missed frame", F, "if (ended && rx_offer && rx_full && rx_stream) rx_missed", "if (rx_offer && rx_full && rx_stream) rx_missed"),
]
LIVE = [      # loading through the commands, in the top
    ("the place does not move on", T, "else if (!live_address[5]) live_address[4:0] <= live_address[4:0] + 5'd1;", ""),
    ("the place moves on by two", T, "live_address[4:0] + 5'd1;", "live_address[4:0] + 5'd2;"),
    ("the place moves on behind the configuration", T, "else if (!live_address[5]) live_address[4:0]", "else live_address[4:0]"),
    ("the place leaves the bank", T, "live_address[4:0] <= live_address[4:0] + 5'd1;", "live_address <= live_address + 6'd1;"),
    ("the place has no register bit", T, "live_address <= {host_c[1:0], low_nibble};", "live_address <= {1'b0, host_c[0], low_nibble};"),
    ("the place itself is loaded as a byte", T, "wire live_write = byte_new && !next_alt && live_here;", "wire live_write = byte_new && live_here;"),
    ("a loaded byte has its halves swapped", T, "load_mode ? uio_in : {host_c[3:0], low_nibble};", "load_mode ? uio_in : {low_nibble, host_c[3:0]};"),
    ("load mode uses the live place", T, "load_mode ? byte_address : live_address[4:0];", "live_address[4:0];"),
    ("load mode uses the live register bit", T, "load_mode ? load_register : live_address[5];", "live_address[5];"),
    ("a loaded byte also reaches A", T, ".host_push(byte_new && !chosen_b && !live_a)", ".host_push(byte_new && !chosen_b)"),
    ("a loaded byte also reaches B", T, ".host_push(byte_new && chosen_b && !live_b)", ".host_push(byte_new && chosen_b)"),
    ("bytes for an open B go by the state of A", T, "wire live_here = chosen_b ? live_b : live_a;", "wire live_here = live_a;"),
    ("a running channel moves the place", T, "if (byte_new && live_here) begin", "if (byte_new) begin"),
    ("opening B opens A", T, "|| (command == 4'd14)) && !chosen_b) live_a", "|| (command == 4'd14))) live_a"),
    ("opening A opens B", T, "|| (command == 4'd14)) && chosen_b) live_b", "|| (command == 4'd14))) live_b"),
    ("command 14 does not start A", T, "live_a <= command == 4'd13;", "live_a <= 1'b1;"),
    ("command 13 does not open B", T, "live_b <= command == 4'd13;", "live_b <= 1'b0;"),
    ("command 15 does nothing", T, "if (command == 4'd15) begin live_a", "if (1'b0) begin live_a"),
    ("command 15 starts only A", T, "begin live_a <= 1'b0; live_b <= 1'b0; end\n            end", "begin live_a <= 1'b0; end\n            end"),
    ("command 15 starts only the chosen channel", T, "begin live_a <= 1'b0; live_b <= 1'b0; end\n            end", "begin if (chosen_b) live_b <= 1'b0; else live_a <= 1'b0; end\n            end"),
    ("command 12 also starts every open channel", T, "if (command == 4'd15) begin live_a", "if (command >= 4'd12 && command != 4'd13) begin live_a"),
    ("load mode leaves a channel open", T, "if (!host_run) begin\n            live_a", "if (!clean_n) begin\n            live_a"),
    ("opening keeps half a byte and the marks", T, " || (command == 4'd13)) begin", ") begin"),
    ("B opens and starts with A", T, ".live(live_b)", ".live(live_a)"),
    ("the host needs a program", T, "wire host_run = clean_n && !load_mode;", "wire host_run = clean_n && !load_mode && (ready_a || ready_b);"),
    ("the clock counter stops in load mode", T, "if (!clean_n) clocks <= 24'd0;", "if (!host_run) clocks <= 24'd0;"),
    ("the clock counter has sixteen bits", T, "clocks <= clocks + 24'd1;", "clocks <= {8'd0, clocks[15:0] + 16'd1};"),
    ("the clock counter counts by two", T, "clocks <= clocks + 24'd1;", "clocks <= clocks + 24'd2;"),
]
INSIDE = [    # the same in the channel, and the new sources of a give
    ("an open channel goes on", C, "rst_n && ready && !loading;", "rst_n && ready && !load_mode;"),
    ("an open channel runs without a program", C, "rst_n && ready && !loading;", "rst_n && !loading;"),
    ("the program store is closed for live loading", C, "wire store_selected = loading &&", "wire store_selected = load_mode &&"),
    ("length and bank are closed for live loading", C, "(!load_register || (load_address == 5'd0) || (load_address == 5'd5));", "(!load_register || (load_mode && ((load_address == 5'd0) || (load_address == 5'd5))));"),
    ("TX0 and TX1 are closed for live loading", C, ".register_select(loading && load_register)", ".register_select(load_mode && load_register)"),
    ("the configuration is closed for live loading", C, ".cfg_write(loading &&", ".cfg_write(load_mode &&"),
    ("a program byte also shifts the configuration", C, "write_here && load_register && (load_address == 5'd8)", "write_here && (load_address == 5'd8)"),
    ("a read uses the place of the loader", C, ".read_address(byte_address)", ".read_address(load_address)"),
    ("the loader uses the address of a read", C, ".byte_address(load_address), .data_in", ".byte_address(byte_address), .data_in"),
    ("the loader changes the register that is read", C, ".register_address(load_address)", ".register_address(byte_address)"),
    ("a loaded byte cannot be checked", C, "live ? program_data_out : 8'd0;", "8'd0;"),
    ("selector 0 shows the store of a running program", C, "live ? program_data_out : 8'd0;", "program_data_out;"),
    ("an open channel reads as running", C, "{state[1] || live, ", "{state[1], "),
    ("selector 9 hides an open channel", C, "{load_error, ready, live, parity, flags}", "{load_error, ready, 1'b0, parity, flags}"),
    ("selector 9 hides the program", C, "{load_error, ready, live, parity, flags}", "{load_error, 1'b1, live, parity, flags}"),
    ("selector 9 hides the flags", C, "{load_error, ready, live, parity, flags}", "{load_error, ready, live, parity, 4'd0}"),
    ("selector 15 hides a lost byte", C, "{tx_lost, tx_exact[6:0]}", "tx_exact"),
    ("the low clock byte is the middle one", C, "give_byte = clocks[7:0];", "give_byte = clocks[15:8];"),
    ("the high clock byte is the middle one", C, "give_byte = clocks[23:16];", "give_byte = clocks[15:8];"),
    ("a give of TX1 sends TX0", C, "default: give_byte = tx_payload_alt;", "default: give_byte = tx_payload;"),
    ("a give knows only four sources", C, "case ({word[9], word[23:22]})", "case ({1'b0, word[23:22]})"),
]
STORE = [
    ("a bank write keeps the loader error", M, "program_bank <= data_in[4:0];\n                    load_error <= 1'b0;", "program_bank <= data_in[4:0];"),
    ("an error blocks the bank write", M, "(!load_error || load_bank);", "!load_error;"),
    ("an error blocks nothing", M, "load_write && (!load_error || load_bank);", "load_write;"),
    ("a refused bank clears the error", M, "load_error <= 1'b1;", "load_error <= !load_bank;"),
    ("a refused bank is no error", M, "wire reject = load_bank ? (data_in >= 8'd32) :", "wire reject = load_bank ? 1'b0 :"),
    ("a length above the written words is taken", M, "(data_in <= initialized_count);", "(data_in <= initialized_count + 8'd1);"),
    ("a read follows the loader", D, "case (read_address)", "case (register_address)"),
]
WORDS = [     # waits, reserved bits, SET from TX0, named bursts
    ("a waiting take jumps", E, "move_waits = move_take ? instruction[11] :", "move_waits = move_take ? 1'b0 :"),
    ("a waiting give jumps", E, "instruction[11] : instruction[8];", "instruction[11] : 1'b0;"),
    ("a give waits by the wrong bit", E, "move_waits = move_take ? instruction[11] : instruction[8];", "move_waits = instruction[11];"),
    ("a wait leaves the loop", E, "else if (!move_waits) abort_to(instruction[19:12]);", "else abort_to(move_waits ? pc : instruction[19:12]);"),
    ("a take may have low bits", E, "(instruction[9:8] == 2'b11) || (instruction[7:0] != 8'd0)) :", "(instruction[9:8] == 2'b11)) :"),
    ("a take may have a give source", E, "move_give || (instruction[23:22] != 2'd0) ||", "move_give ||"),
    ("a take may have bit 10", E, "instruction[10] || (instruction[9:8]", "(instruction[9:8]"),
    ("a take may have two sources", E, "(instruction[9:8] == 2'b11) || (instruction[7:0]", "(instruction[7:0]"),
    ("a take with a give is a take", E, "(instruction[26] && instruction[25]) || move_give ||", "(instruction[26] && instruction[25]) ||"),
    ("a give may have low bits", E, "(!move_literal && (instruction[7:0] != 8'd0))", "1'b0"),
    ("a clock byte may have low bits", E, "{instruction[9], instruction[23:22]} == 3'b001", "instruction[23:22] == 2'b01"),
    ("a flag word may have a target", E, "(instruction[19:12] != 8'd0) || (instruction[11:9]", "(instruction[11:9]"),
    ("a flag word may have bits 11 to 9", E, "|| (instruction[11:9] != 3'd0));", ");"),
    ("a flag word may have a give source", E, "((instruction[23:22] != 2'd0) || (instruction[19:12]", "((instruction[19:12]"),
    ("events 29 to 31 are never true", E, "wire event_bad = event_index >= 5'd29;", "wire event_bad = 1'b0;"),
    ("event 28 faults", E, "event_index >= 5'd29;", "event_index >= 5'd28;"),
    ("SET sends the low half for the high", E, "instruction[25] ? tx_payload[7:4] :", "instruction[25] ? tx_payload[3:0] :"),
    ("SET sends the high half for the low", E, "instruction[24] ? tx_payload[3:0] :", "instruction[24] ? tx_payload[7:4] :"),
    ("SET with a half also changes pins 7 to 4", E, "(&instruction[25:24]) ? tx_payload[7:4]", "(|instruction[25:24]) ? tx_payload[7:4]"),
    ("SET of the whole byte leaves pins 7 to 4", E, "(&instruction[25:24]) ? tx_payload[7:4]", "1'b0 ? tx_payload[7:4]"),
    ("SET never looks at TX0", E, "(set_value & instruction[23:16]);", "(instruction[7:0] & instruction[23:16]);"),
    ("SET takes the enables from TX0", E, "(instruction[15:8] & instruction[23:16]);", "((instruction[24] ? tx_payload : instruction[15:8]) & instruction[23:16]);"),
    ("SET may have bit 26", E, "(instruction[29:26] == 4'b0)", "(instruction[29:27] == 3'b0)"),
    ("a named burst takes its turn", E, "(instruction[1] ? instruction[0] : shift_tx_slot)", "shift_tx_slot"),
    ("a named burst sends the other register", E, "(instruction[1] ? instruction[0] : shift_tx_slot)", "(instruction[1] ? !instruction[0] : shift_tx_slot)"),
    ("a burst without a name sends TX0", E, "(instruction[1] ? instruction[0] : shift_tx_slot)", "instruction[0]"),
    ("a burst may have bit 0 alone", E, " && (instruction[1] || !instruction[0]);", ";"),
    ("a burst may have bits 4 to 2", E, "(instruction[4:2] == 3'd0) && (instruction[1]", "(instruction[1]"),
]
RESET = [
    ("a low reset needs a clock", R, "@(posedge clk or negedge rst_n)", "@(posedge clk)"),
    ("the reset ends with rst_n", R, "clean_n = clocked[1];", "clean_n = rst_n;"),
    ("the reset lasts one clock", R, "clean_n = clocked[1];", "clean_n = clocked[0];"),
    ("the reset never ends", R, "clean_n = clocked[1];", "clean_n = 1'b0;"),
    ("the pins are driven in reset", T, "!clean_n ? 8'h00 : load_mode ?", "load_mode ?"),
    ("load mode reads drive the pins in reset", T, "!clean_n ? 8'h00 : load_mode ? (load_write ? 8'h00 : 8'hff) :", "load_mode ? (load_write ? 8'h00 : 8'hff) : !clean_n ? 8'h00 :"),
]
# Every group with the proofs that may find its faults, the most likely one first, and the tests that may.
GROUPS = [(CAN, None, "can"), (QUEUES, None, ""), (LEGACY, None, ""), (CHANNEL, None, ""), (TOP, None, ""), (ENGINE, None, ""),
          (BITS, ["can"], "can"), (CUT, ["serial", "queues"], ""), (PLACES, ["queues"], ""), (THIRD, ["serial", "queues"], ""), (LIVE, ["merge", "live"], ""),
          (INSIDE, ["channel", "live"], ""), (STORE, None, ""), (WORDS, ["new", "engine"], ""), (RESET, None, "")]
NEW = [m[0] for g, _, _ in GROUPS[6:] for m in g]        # faults of the second version's logic
MUTANTS = [m for g, _, _ in GROUPS for m in g]
PROOFS = {F: ["queues", "serial"], C: ["channel", "live"], T: ["merge"], E: ["new", "engine"], D: ["data"], M: ["store", "live"], S: [], R: ["reset"]}
DEPTH = dict(queues=11, serial=8, new=7, channel=9, merge=12, live=10, store=6, can=14, engine=7, data=6, reset=12)      # deep enough for most counterexamples from reset
UNCHANGED = "unchanged design"
LIMIT = 300                                             # processor seconds for one test; the slowest needs about 60


def group(index):
    """Proofs and tests for one fault."""
    for faults, proofs, kind in GROUPS:
        if index < len(faults): break
        index -= len(faults)
    return proofs or (["can"] if kind and faults[index][1] == F else PROOFS[faults[index][1]]), kind


def slug(name): return re.sub(r"\W+", "-", name)


class Limited(unittest.TestResult):
    """Stop at the first failure. A test that does not end is a failure too."""
    def __init__(self):
        super().__init__(); self.failfast = True

    def startTest(self, test):
        super().startTest(test); signal.setitimer(signal.ITIMER_VIRTUAL, LIMIT)

    def stopTest(self, test):
        signal.setitimer(signal.ITIMER_VIRTUAL, 0); super().stopTest(test)


def tests(kind):
    """Test groups, the most likely one first."""
    import test_two_channel
    import test_two_channel_additions as additions
    import test_two_channel_can_core as core
    import test_two_channel_faults as extra
    import test_two_channel_legacy as legacy
    import test_two_channel_moves as moves
    import test_two_channel_noise as noise
    import test_two_channel_start as start
    import test_two_channel_third as third
    load = unittest.defaultTestLoader
    groups = dict(extra=extra, noise=noise, start=start, send=third.Send, receive=third.Receive, unit=moves.CanUnit, moves=moves, live=additions.Live, words=additions.Words, queue=additions.Queue,
                  can=test_two_channel, damage=core.Damage, cut=additions.CutOff, deep=legacy.DeepB, short=legacy.ShortA)
    order = "unit extra noise can damage moves" if kind == "can" else "extra noise send receive start words queue live moves deep short cut can"
    return [(load.loadTestsFromTestCase if isinstance(groups[n], type) else load.loadTestsFromModule)(groups[n]) for n in order.split()]


def one(name, out, only_proofs, only_tests):
    """Runs in its own process."""
    index = next((i for i, m in enumerate(MUTANTS) if m[0] == name), -1)
    assert index >= 0 or name == UNCHANGED, name
    name, file, old, new = MUTANTS[index] if index >= 0 else (UNCHANGED, F, "", "")
    good = rtl.sources
    assert index < 0 or good()[file].count(old) == 1, (name, good()[file].count(old))

    def bad(*a, **kw):
        s = good(*a, **kw)
        if index >= 0: s[file] = s[file].replace(old, new)
        return s
    rtl.sources = bad
    folder = out / slug(name)
    shutil.rmtree(folder, ignore_errors=True)
    found, unclear, why = [], [], []
    proofs, kind = group(index) if index >= 0 else (list(prove.TASKS), "can")
    for task in proofs if not only_tests else []:
        status = prove.run(task, folder, mode="bmc", depth=DEPTH[task], trace=False)[1] if index >= 0 else prove.run(task, folder)[1]
        if status == "FAIL": found.append(f"proof:{task}"); break          # a counterexample from reset
        if status != "PASS": unclear.append(f"proof:{task}:{status}")      # no verdict, not a find
    if not found and only_proofs: return shutil.rmtree(folder, ignore_errors=True)
    if not found:
        build = chip.build

        @functools.cache
        def compiled(channels=2, depth_bits=6, **kw):
            try: return build(channels, depth_bits, out=str(folder / "chips"), **kw)
            except subprocess.CalledProcessError as e:                     # a fault that does not compile is no fault
                print(e.stderr.decode()[-2000:], flush=True); os._exit(3)
        chip.build = compiled

        def late(*_): raise TimeoutError("the test does not end")
        signal.signal(signal.SIGVTALRM, late)
        sys.path.insert(0, str(ROOT / "test"))
        for tried in tests(kind) + (tests("") if index < 0 else []):
            result = Limited(); tried.run(result)
            bad_ones = result.failures + result.errors
            found += [f"test:{getattr(t, 'test_case', t).id()}" for t, _ in bad_ones]
            # The kind of failure is kept, so that a fault of the machine cannot pass as a find.
            why += [(["?"] + re.findall(r"^\w[\w.]*(?:Error|Exception|Exit)\b.*", text, re.M))[-1][:200] for _, text in bad_ones]
            if found: break
    shutil.rmtree(folder, ignore_errors=True)
    (out / f"{slug(name)}.json").write_text(json.dumps(dict(name=name, file=file, found=found, why=why, unclear=unclear)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--one", help="the full name of a fault; used by the run itself")
    p.add_argument("--only", nargs="*", help="part of a fault's name")
    p.add_argument("--part", nargs=2, type=int, metavar=("K", "N"), help="every Nth fault, from number K on")
    p.add_argument("--new", action="store_true", help="only the faults in the logic of the second version")
    p.add_argument("--proofs", action="store_true", help="no tests: faults that no proof finds stay open and are not recorded")
    p.add_argument("--tests", action="store_true", help="no proofs: for the faults that a run with --proofs into the same folder left open")
    p.add_argument("--control", action="store_true", help="also check that the unchanged design passes everything")
    a = p.parse_args()
    out = a.out.resolve()
    if a.one is not None: return one(a.one, out, a.proofs, a.tests)
    out.mkdir(parents=True, exist_ok=True)

    def launch(name):
        f = out / f"{slug(name)}.json"
        if not f.exists():
            log = subprocess.run([sys.executable, "-m", "experiments.two_channel.mutate", "--one", name, "--out", str(out)]
                                 + ["--proofs"] * a.proofs + ["--tests"] * a.tests,
                                 cwd=ROOT, capture_output=True, text=True)
            if not f.exists(): (out / f"{slug(name)}.log").write_text(log.stdout + log.stderr)
        r = json.loads(f.read_text()) if f.exists() else dict(name=name, found=None, unclear=[])
        verdict = "FOUND " if r["found"] else "MISSED" if r["found"] == [] else "ERROR "
        print(f"{verdict} {name} {r['found']} {r['unclear']}\n", end="", flush=True)  # one write, two threads print
        return r
    if a.control:
        r = launch(UNCHANGED)
        if r["found"] != [] or r["unclear"]: raise SystemExit("the unchanged design does not pass")
    chosen = [m[0] for m in MUTANTS if (not a.only or any(x in m[0] for x in a.only)) and (not a.new or m[0] in NEW)]
    if a.part: chosen = chosen[a.part[0]::a.part[1]]
    with ThreadPoolExecutor(a.jobs) as pool: rows = list(pool.map(launch, chosen))
    (out / "report.json").write_text(json.dumps(rows, indent=1) + "\n")
    alive = [r["name"] for r in rows if not r["found"]]
    print(len(rows) - len(alive), "of", len(rows), "found; not found:", alive)
    raise SystemExit(bool(alive))


if __name__ == "__main__":
    main()
