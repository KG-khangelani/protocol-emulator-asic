/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// One channel: program store, timing engine, data registers and frame unit.
// Two of these make the chip. A channel knows eight pins, 0 to 7; the top
// decides which package pins they are.
module channel #(parameter integer AW = 6) (
    input wire clk, input wire rst_n, input wire ena,
    // Loader. `chosen` is high for the channel that the host talks to.
    // `live` loads this channel through the host commands while the other one runs.
    input wire load_mode, input wire live, input wire load_write, input wire load_register,
    input wire [4:0] load_address, input wire [7:0] load_data, input wire chosen,
    input wire [4:0] byte_address,
    output wire [7:0] register_out, output wire [7:0] loader_out,
    output wire [7:0] status_out, output wire [2:0] summary, output wire ready,
    // Decoded live host commands for this channel
    input wire host_push, input wire host_alt, input wire host_last, input wire [7:0] host_byte,
    input wire host_pop, input wire host_command, input wire [3:0] command,
    // Bytes and one flag to and from the other channel
    output wire peer_give, output wire peer_last, output wire [7:0] peer_byte, input wire peer_ok,
    input wire from_peer, input wire from_peer_last, input wire [7:0] from_peer_byte, output wire from_peer_ok,
    input wire peer_flag, output wire flag_out,
    input wire [23:0] clocks,
    // Pins
    input wire [7:0] pin_in, output wire [7:0] pin_out, output wire [7:0] pin_oe
);
    wire [7:0] pc;
    wire [7:0] prefetch_pc;
    wire [1:0] state;
    wire [7:0] gpio_value;
    wire [7:0] gpio_oe;
    wire [7:0] program_data_out;
    wire [7:0] data_register_out;
    wire [4:0] program_bank;
    wire load_error;
    wire [31:0] instruction;
    wire instruction_valid;
    wire [7:0] sampled_inputs;
    wire [1:0] half_inputs;
    wire [7:0] tx_payload;
    wire [7:0] tx_payload_alt;
    wire [7:0] rx_result;
    wire shift_result_write;
    wire [7:0] shift_result_data;
    wire loading = load_mode || live;
    wire engine_rst_n = rst_n && ready && !loading;
    wire store_selected = loading && (!load_register || (load_address == 5'd0) || (load_address == 5'd5));
    wire write_here = load_write && chosen;

    m1_program_store store (
        .clk(clk), .rst_n(rst_n), .ena(ena),
        .load_mode(store_selected), .load_write(write_here),
        .load_length(load_register), .load_bank(load_register && (load_address == 5'd5)),
        .program_bank(program_bank), .initialized_count(), .load_error(load_error),
        .byte_address(load_address), .data_in(load_data), .pc(pc), .prefetch_pc(prefetch_pc),
        .data_out(program_data_out), .program_length(),
        .program_ready(ready), .instruction(instruction), .instruction_valid(instruction_valid)
    );

    // Queue moves. Word: 26:25 take into TX1 or TX0, 9 take the last shifted-in
    // byte, 8 take from the receive queue, 11 wait; 24 give, {9, 23:22} source,
    // 11 last, 10 to the other channel, 8 wait; with neither, 7:4 set and 3:0
    // clear flags f7..f4 and 8 clears the parity.
    wire move_op;
    wire frame_op;
    wire [26:0] word;
    wire move_take = word[26] || word[25];
    wire move_give = word[24];
    wire take_tx_ok;
    wire take_rx_ok;
    wire give_ok;
    wire [7:0] queue_byte;
    wire [7:0] take_byte = word[9] ? rx_result : queue_byte;
    wire move_ok = move_take ? (word[9] || (word[8] ? take_rx_ok : take_tx_ok)) :
                   move_give ? (word[10] ? peer_ok : give_ok) : 1'b1;
    wire take = move_op && move_take;
    wire give = move_op && move_give;
    reg [7:0] give_byte;
    // verilog_lint: waive always-comb
    always @(*)
        case ({word[9], word[23:22]})
            3'd0: give_byte = rx_result;
            3'd1: give_byte = word[7:0];
            3'd2: give_byte = sampled_inputs;
            3'd3: give_byte = tx_payload;
            3'd4: give_byte = clocks[7:0];
            3'd5: give_byte = clocks[15:8];
            3'd6: give_byte = clocks[23:16];
            default: give_byte = tx_payload_alt;
        endcase
    assign peer_give = give && word[10] && ena;
    assign peer_last = word[11];
    assign peer_byte = give_byte;
    reg [3:0] flags;                  // f7..f4
    reg host_flag3;
    reg parity;                       // of all bytes taken and given since it was cleared
    always @(posedge clk)
        if (!engine_rst_n) begin
            flags <= 4'd0;
            host_flag3 <= 1'b0;
            parity <= 1'b0;
        end else if (ena) begin
            if (move_op && !move_take && !move_give) parity <= parity && !word[8];
            else if (move_op && move_ok) parity <= parity ^ (^(move_take ? take_byte : give_byte));
            if (move_op && !move_take && !move_give) flags <= (flags & ~word[3:0]) | word[7:4];
            if (host_command && (command == 4'd11)) host_flag3 <= 1'b1;
            else if (host_command && (command == 4'd12)) host_flag3 <= 1'b0;
        end
    assign flag_out = flags[3];

    m1_data_store data_store (
        .clk(clk), .rst_n(rst_n), .ena(ena),
        .register_select(loading && load_register), .register_write(write_here),
        .register_address(load_address), .read_address(byte_address),
        .live_alt(host_push && host_alt), .live_byte(host_byte),
        .take(take && move_ok), .take_alt(word[26]), .take_byte(take_byte),
        .data_in(load_data), .shift_result_write(shift_result_write),
        .shift_result_data(shift_result_data), .data_out(data_register_out),
        .tx_payload(tx_payload), .tx_payload_alt(tx_payload_alt),
        .rx_result(rx_result), .rx_valid()
    );

    m1_input_sync input_sync (
        .clk(clk), .rst_n(rst_n), .async_in(pin_in), .sampled_in(sampled_inputs), .half_in(half_inputs)
    );

    wire [15:0] unit_events;
    wire [4:0] more_events;
    wire [23:0] frame_head;
    wire [31:0] events = {3'd0, parity, flags, host_flag3, peer_ok, peer_flag, more_events, unit_events};
    m1_engine engine (
        .clk(clk), .rst_n(engine_rst_n), .ena(ena),
        .instruction(instruction), .instruction_valid(instruction_valid),
        .sampled_inputs(sampled_inputs), .tx_payload(tx_payload), .tx_payload_alt(tx_payload_alt),
        .events(events), .frame_head(frame_head), .move_ok(move_ok), .move_op(move_op),
        .frame_op(frame_op), .frame_word(word),
        .pc(pc), .prefetch_pc(prefetch_pc), .state(state), .wait_left(),
        .gpio_value(gpio_value), .gpio_oe(gpio_oe),
        .wait_is_input_status(), .wait_pin_status(), .wait_level_status(),
        .wait_timeout_skip_status(), .wait_is_shift_status(), .loop_active_status(),
        .loop_remaining_status(), .loop_start_status(), .loop_end_status(),
        .shift_active_status(), .shift_bits_done_status(), .shift_msb_first_status(),
        .shift_tx_pin_status(), .shift_rx_pin_status(), .shift_tx_data_status(),
        .shift_rx_data_status(), .shift_burst_status(), .shift_period_status(),
        .shift_tx_slot_status(),
        .shift_result_write(shift_result_write), .shift_result_data(shift_result_data)
    );

    wire [7:0] cfg_top;
    wire [1:0] line_out;
    wire line_drive;
    wire one_wire;
    wire [9:0] rx_front;
    wire [AW:0] rx_count;
    wire [AW:0] tx_count;
    wire tx_lost;
    frame_unit #(.AW(AW)) frame (
        .clk(clk), .rst_n(rst_n), .ena(ena), .run(engine_rst_n),
        .cfg_write(loading && write_here && load_register && (load_address == 5'd8)),
        .cfg_data(load_data), .cfg_top(cfg_top),
        .line_same(sampled_inputs[1:0]), .line_split(sampled_inputs[3:2]), .line_half(half_inputs),
        .line_out(line_out), .line_drive(line_drive), .one_wire(one_wire),
        .op(frame_op), .op_word(word), .events(unit_events), .more_events(more_events), .head(frame_head),
        .take_tx(take && (word[9:8] == 2'b00)), .take_rx(take && (word[9:8] == 2'b01)), .take_byte(queue_byte),
        .take_tx_ok(take_tx_ok), .take_rx_ok(take_rx_ok),
        .give(give && !word[10]), .give_last(word[11]), .give_byte(give_byte), .give_ok(give_ok),
        .peer_give(from_peer), .peer_last(from_peer_last), .peer_byte(from_peer_byte), .peer_ok(from_peer_ok),
        .host_push(host_push && !host_alt), .host_last(host_last), .host_byte(host_byte),
        .host_pop(host_pop), .host_flush(host_command && (command == 4'd6)),
        .host_set(host_command && (command == 4'd4)), .host_clear(host_command && (command == 4'd5)),
        .host_set2(host_command && (command == 4'd7)), .host_clear2(host_command && (command == 4'd8)),
        .rx_front(rx_front), .rx_count(rx_count), .tx_count(tx_count), .tx_lost(tx_lost)
    );
    wire [1:0] line_oe = one_wire ? 2'b01 : 2'b11;
    wire [7:0] unit_pins = line_drive ? {6'd0, line_oe} : 8'd0;
    assign pin_out = (gpio_value & ~unit_pins) | ({6'd0, line_out} & unit_pins);
    assign pin_oe = gpio_oe | unit_pins;

    // A count that does not fit five bits reads as 31.
    wire [4:0] rx_shown = (rx_count > 31) ? 5'd31 : rx_count[4:0];
    wire [4:0] tx_shown = (tx_count > 31) ? 5'd31 : tx_count[4:0];
    wire [7:0] tx_exact = {{(7-AW){1'b0}}, tx_count};
    reg [7:0] value;
    // verilog_lint: waive always-comb
    always @(*) begin
        case (byte_address)
            5'd0: value = live ? program_data_out : 8'd0;     // to check a live load
            5'd5: value = {3'd0, program_bank};
            5'd6: value = pc;
            5'd7: value = 8'h24;
            5'd8: value = cfg_top;
            5'd9: value = {load_error, ready, live, parity, flags};
            5'd10: value = {rx_shown, rx_front[8], rx_front[9], unit_events[10]};
            5'd11: value = {tx_shown, host_flag3, unit_events[11], unit_events[9]};
            5'd12: value = unit_events[7:0];
            5'd13: value = unit_events[15:8];
            5'd15: value = {tx_lost, tx_exact[6:0]};
            default: value = byte_address[4] ? rx_front[7:0] : data_register_out;
        endcase
    end
    assign register_out = value;
    assign loader_out = (load_register && (byte_address != 5'd0)) ? value : program_data_out;
    assign status_out = {state, ready, pc[4:0]};
    assign summary = {state[1] || live, tx_count <= ({1'b1, {AW{1'b0}}} >> 1), rx_count != 0};
endmodule

`default_nettype wire
