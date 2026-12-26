"""Derive the 0x23 chip in src/ from the earlier 0x22 chip and the A1 store.

Every edit must match exactly once, so a change upstream fails loudly.
test/test_entry.py requires src/ to equal the result.
"""
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "reference/0x22"


def edit(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"expected one match, found {text.count(old)}: {old[:60]!r}")
    return text.replace(old, new)


def engine():
    t = (BASE / "src/m1_engine.v").read_text()
    t = edit(t, "    input wire [7:0] tx_payload_alt,\n", """    input wire [7:0] tx_payload_alt,
    input wire [15:0] events, input wire [23:0] frame_head,
    output wire frame_op, output wire [26:0] frame_word,
""")
    # One wait mechanism serves pins 0..7 and frame events 16..31.
    t = edit(t, "    reg [2:0] wait_pin;\n", "    reg [4:0] wait_pin;\n")
    t = edit(t, "    reg [2:0] wait_pin_next;\n", "    reg [4:0] wait_pin_next;\n")
    t = edit(t, "assign wait_pin_status = wait_pin;", "assign wait_pin_status = wait_pin[2:0];")
    t = edit(t, "wire latched_input = sampled_inputs[wait_pin];",
             "wire latched_input = wait_pin[4] ? events[wait_pin[3:0]] : sampled_inputs[wait_pin[2:0]];")
    t = edit(t, "wait_pin_next = 3'd0;", "wait_pin_next = 5'd0;")
    t = edit(t, "wait_pin_next = instruction[29:27];", "wait_pin_next = {2'b00, instruction[29:27]};")
    t = edit(t, "    reg phase_active;\n", """    // Frame family 100: 01 WAIT_EVENT, 10 MATCH, 11 FRAME
    wire event_word = !instruction[29] && (instruction[28:27] == 2'b01);
    wire match_word = !instruction[29] && (instruction[28:27] == 2'b10);
    wire frame_send_word = !instruction[29] && (instruction[28:27] == 2'b11);
    wire event_level = events[instruction[26:23]];
    wire [7:0] match_byte = (instruction[26:25] == 2'd0) ? frame_head[7:0] :
                            (instruction[26:25] == 2'd1) ? frame_head[15:8] :
                            (instruction[26:25] == 2'd2) ? frame_head[23:16] : tx_payload;
    wire [7:0] match_want = instruction[24] ? tx_payload_alt : instruction[7:0];
    wire match_hit = ((match_byte ^ match_want) & instruction[15:8]) == 8'd0;
    wire frame_run = rst_n && ena && (state == Run) && instruction_valid && (opcode == OpHalt);
    assign frame_op = frame_run && frame_send_word;
    assign frame_word = instruction[26:0];

    reg phase_active;
""")
    t = edit(t, "                                if (!instruction[29]) begin\n", """                                if (event_word) begin
                                    if (instruction[21])
                                        state_next = Faulted;
                                    else if (instruction[20])      // JUMP
                                        abort_to(instruction[19:12]);
                                    else if (event_level == instruction[22])
                                        advance_pc();
                                    else if (instruction[11:0] == 12'd0)
                                        abort_to(instruction[19:12]);
                                    else begin
                                        state_next = Waiting;
                                        wait_left_next = {4'd0, instruction[11:0]};
                                        wait_is_input_next = 1'b1;
                                        wait_pin_next = {1'b1, instruction[26:23]};
                                        wait_level_next = instruction[22];
                                        wait_timeout_skip_next = 1'b0;
                                        wait_timeout_jump_next = 1'b1;
                                        wait_failure_pc_next = instruction[19:12];
                                    end
                                end else if (match_word) begin
                                    if (match_hit) advance_pc();
                                    else abort_to(instruction[23:16]);
                                end else if (frame_send_word) begin
                                    advance_pc();
                                end else if (!instruction[29]) begin
""")
    return t


def top():
    t = (BASE / "src/project.v").read_text()
    t = edit(t, "    wire [3:0] program_bank;\n", """    wire [4:0] program_bank;
    wire [7:0] initialized_count;
    wire load_error;
    wire [7:0] cfg_top;
    wire [15:0] events;
    wire [23:0] frame_head;
    wire frame_op;
    wire [26:0] frame_word;
    wire [1:0] line_out;
    wire line_drive;
    wire [9:0] rx_front;
    wire [4:0] rx_count;
    wire [4:0] tx_count;
    wire [1:0] half_inputs;
    wire byte_new;
    wire [7:0] host_byte;
    reg next_alt;
""")
    t = edit(t, "{4'd0, program_bank} :", "{3'd0, program_bank} :")
    t = edit(t, "8'h22 : register_data_out_raw;", """8'h23 :
                               (byte_address == 5'd8) ? cfg_top :
                               (byte_address == 5'd9) ? {load_error, 7'd0} :
                               (byte_address == 5'd10) ? {rx_count, rx_front[8], rx_front[9], events[10]} :
                               (byte_address == 5'd11) ? {tx_count, 1'b0, events[11], events[9]} :
                               (byte_address == 5'd12) ? events[7:0] :
                               (byte_address == 5'd13) ? events[15:8] :
                               (byte_address[4]) ? rx_front[7:0] : register_data_out_raw;""")
    t = edit(t, "        .program_bank(program_bank),\n", "        .program_bank(program_bank), .initialized_count(initialized_count),\n        .load_error(load_error),\n")
    t = edit(t, ".sampled_in(sampled_inputs)\n", ".sampled_in(sampled_inputs),\n        .half_in(half_inputs)\n")
    t = edit(t, "        .tx_payload_alt(tx_payload_alt),\n        .pc(pc)", """        .tx_payload_alt(tx_payload_alt),
        .events(events), .frame_head(frame_head),
        .frame_op(frame_op), .frame_word(frame_word),
        .pc(pc)""")
    t = edit(t, "    assign uio_out = load_mode ? loader_data_out : gpio_value;\n    assign uio_oe = load_mode ? (load_write ? 8'h00 : 8'hff) : gpio_oe;\n", """    // Host commands while running. Codes 001 (nibble) and 010 (command) carry
    // a toggle in bit 4. A value is accepted once seen equal on two samples.
    reg [7:0] host_a, host_b, host_c;
    reg nibble_seen, command_seen, pop_seen, nibble_high, next_last;
    reg [3:0] low_nibble;
    wire host_stable = host_b == host_c;
    wire nibble_new = host_stable && (host_c[7:5] == 3'b001) && (host_c[4] != nibble_seen);
    wire command_new = host_stable && (host_c[7:5] == 3'b010) && (host_c[4] != command_seen);
    wire pop_new = host_stable && (host_c[7:4] == 4'b0111) && (host_c[3] != pop_seen);
    assign byte_new = nibble_new && nibble_high;
    wire [3:0] command = host_c[3:0];
    always @(posedge clk) begin
        if (!engine_rst_n) begin
            host_a <= 8'd0; host_b <= 8'd0; host_c <= 8'd0;
            nibble_seen <= 1'b0; command_seen <= 1'b0; pop_seen <= 1'b0;
            nibble_high <= 1'b0; next_last <= 1'b0; next_alt <= 1'b0; low_nibble <= 4'd0;
        end else if (ena) begin
            host_a <= ui_in; host_b <= host_a; host_c <= host_b;
            if (nibble_new) begin
                nibble_seen <= host_c[4];
                nibble_high <= !nibble_high;
                if (!nibble_high) low_nibble <= host_c[3:0];
                else begin next_last <= 1'b0; next_alt <= 1'b0; end
            end
            if (command_new) begin
                command_seen <= host_c[4];
                if (command == 4'd1) next_last <= 1'b1;
                if (command == 4'd2) next_alt <= 1'b1;
                // Emptying the queue also forgets a half byte and both marks.
                if (command == 4'd6) begin
                    next_last <= 1'b0; next_alt <= 1'b0; nibble_high <= 1'b0;
                end
            end
            if (pop_new) pop_seen <= host_c[3];
        end
    end
    assign host_byte = {host_c[3:0], low_nibble};

    frame_unit frame (
        .clk(clk), .rst_n(rst_n), .ena(ena), .run(engine_rst_n),
        .cfg_write(load_mode && load_write && load_register && (byte_address == 5'd8)),
        .cfg_data(uio_in), .cfg_top(cfg_top),
        .line_same(sampled_inputs[1:0]), .line_split(sampled_inputs[3:2]),
        .line_half(half_inputs),
        .line_out(line_out), .line_drive(line_drive),
        .op(frame_op), .op_word(frame_word), .events(events), .head(frame_head),
        .host_push(byte_new && !next_alt), .host_last(next_last), .host_byte(host_byte),
        .host_pop(pop_new), .host_flush(command_new && (command == 4'd6)),
        .host_set(command_new && (command == 4'd4)),
        .host_clear(command_new && (command == 4'd5)),
        .host_set2(command_new && (command == 4'd7)),
        .host_clear2(command_new && (command == 4'd8)),
        .rx_front(rx_front), .rx_count(rx_count), .tx_count(tx_count)
    );

    assign uio_out = load_mode ? loader_data_out :
                     line_drive ? {gpio_value[7:2], line_out} : gpio_value;
    assign uio_oe = load_mode ? (load_write ? 8'h00 : 8'hff) :
                    line_drive ? {gpio_oe[7:2], 2'b11} : gpio_oe;
""")
    # The formal block of the old top describes the 0x22 register map.
    a, b = t.index("`ifdef FORMAL"), t.index("`endif") + len("`endif\n")
    t = t[:a] + t[b:]
    t = edit(t, "rx_result, rx_valid, shift_active_status,", "rx_result, rx_valid, initialized_count, shift_active_status,")
    # A live write to TX1 does not stop the program.
    t = edit(t, "        .data_in(uio_in), .shift_result_write", "        .live_alt(byte_new && next_alt), .live_byte(host_byte),\n        .data_in(uio_in), .shift_result_write")
    return t


def data_store():
    t = (BASE / "src/m1_data_store.v").read_text()
    t = edit(t, "    input wire shift_result_write,", "    input wire live_alt, input wire [7:0] live_byte,\n    input wire shift_result_write,")
    t = edit(t, "            if (ena && register_select && register_write &&\n                (register_address == 5'd4)) begin",
             "            if (ena && live_alt)\n                tx_payload_alt <= live_byte;\n            if (ena && register_select && register_write &&\n                (register_address == 5'd4)) begin")
    return t


def store():
    """The A1 store. Write lanes and enables no longer wait for the next fetch address.

    A write happens only on a program access, whose address comes from the loader,
    so comparing the loader address alone gives the same result.
    """
    t = (ROOT / "experiments/dense_store/store.v").read_text()
    t = edit(t, "    wire [7:0] memory_address =", "    wire [7:0] load_address = {program_bank, byte_address[4:2]};\n    wire [7:0] memory_address =")
    t = edit(t, "    wire append = (memory_address == initialized_count) && (memory_address != 8'hff);\n",
             """    wire load_present = load_address < initialized_count;
    wire append = (load_address == initialized_count) && (load_address != 8'hff);
""")
    t = edit(t, "program_access && (present || append);", "program_access && (load_present || append);")
    t = edit(t, "write_mask = present ?", "write_mask = load_present ?")
    t = edit(t, "!length_valid : !(present || append);", "!length_valid : !(load_present || append);")
    t = edit(t, "if (memory_address == 8'd0)", "if (load_address == 8'd0)")
    return edit(t, "        {program_bank, byte_address[4:2]} : prefetch_pc;", "        load_address : prefetch_pc;")


def input_sync():
    """Also sample the two receive pins on the falling edge, for Manchester edge timing."""
    t = (BASE / "src/m1_input_sync.v").read_text()
    t = edit(t, "    output reg [7:0] sampled_in\n", "    output reg [7:0] sampled_in, output reg [1:0] half_in\n")
    t = edit(t, "    always @(posedge clk) begin\n", """    reg [1:0] half_fall;
    reg [1:0] half_rise;
    always @(negedge clk) half_fall <= {async_in[2], async_in[0]};
    always @(posedge clk) begin
        if (!rst_n) begin
            half_rise <= 2'd0;
            half_in <= 2'd0;
        end else begin
            half_rise <= half_fall;
            half_in <= half_rise;
        end
    end
    always @(posedge clk) begin
""")
    return t


def sources():
    return {
        "project.v": top(), "m1_engine.v": engine(), "m1_data_store.v": data_store(),
        "m1_program_store.v": store(),
        "m1_input_sync.v": input_sync(),
        "frame_unit.v": (ROOT / "experiments/frame_unit/frame_unit.v").read_text(),
    }


def write(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = sources()
    for name, text in files.items():
        (out / name).write_text(text)
    return sorted(files)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True)
    print(write(p.parse_args().out))
