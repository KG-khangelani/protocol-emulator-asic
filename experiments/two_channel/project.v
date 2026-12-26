/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Two equal channels. Channel A sees the bidirectional pins as they are.
// Channel B sees them turned by four, so its pin 0 is UIO4. Any program runs
// on either channel without a change. See docs/specs/two-channel.md.
module tt_um_khangelani_protocol_emulator #(
    parameter integer CHANNELS = 2, parameter integer AW = 6
) (
    input wire [7:0] ui_in, output wire [7:0] uo_out,
    input wire [7:0] uio_in, output wire [7:0] uio_out,
    output wire [7:0] uio_oe, input wire ena, input wire clk, input wire rst_n
);
    wire clean_n;            // every register below has a synchronous reset
    clean_reset start (.clk(clk), .rst_n(rst_n), .clean_n(clean_n));
    wire load_mode = ui_in[7];
    wire load_write = ui_in[6];
    wire load_register = ui_in[5];
    wire [4:0] byte_address = ui_in[4:0];
    wire runtime_read = !load_mode && load_write && load_register;
    reg chosen_b;
    wire [7:0] register_a, register_b, loader_a, loader_b, status_a, status_b;
    wire [2:0] summary_a, summary_b;
    wire ready_a, ready_b;

    // Live host commands. Codes 001 (nibble) and 010 (command) carry a toggle in
    // bit 4. A value is accepted once seen equal on two samples.
    reg [7:0] host_a, host_b, host_c;
    reg nibble_seen, command_seen, pop_seen, nibble_high, next_last, next_alt;
    reg [3:0] low_nibble;
    wire host_run = clean_n && !load_mode;
    wire host_stable = host_b == host_c;
    wire nibble_new = host_stable && (host_c[7:5] == 3'b001) && (host_c[4] != nibble_seen);
    wire command_new = host_stable && (host_c[7:5] == 3'b010) && (host_c[4] != command_seen);
    wire pop_new = host_stable && (host_c[7:4] == 4'b0111) && (host_c[3] != pop_seen);
    wire byte_new = nibble_new && nibble_high;
    wire [3:0] command = host_c[3:0];
    always @(posedge clk) begin
        if (!host_run) begin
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
                // Emptying a queue, changing channel and opening one for loading also
                // forget half a byte and both marks.
                if ((command == 4'd6) || (command == 4'd9) || (command == 4'd10) || (command == 4'd13)) begin
                    next_last <= 1'b0; next_alt <= 1'b0; nibble_high <= 1'b0;
                end
            end
            if (pop_new) pop_seen <= host_c[3];
        end
    end
    // The host talks to one channel at a time.
    always @(posedge clk)
        if (!clean_n) chosen_b <= 1'b0;
        else if (ena) begin
            if (load_mode && load_write && load_register && (byte_address == 5'd14)) chosen_b <= uio_in[0];
            else if (host_run && command_new && (command == 4'd9)) chosen_b <= 1'b0;
            else if (host_run && command_new && (command == 4'd10)) chosen_b <= 1'b1;
        end

    // Loading one channel through the same commands while the other one runs.
    // Command 13 stops the chosen channel and opens it. A byte with mark 2 then
    // picks where the next ones go, coded as ui_in[5:0] is in load mode. Command 14
    // starts the chosen channel, 15 starts both in the same clock.
    reg live_a, live_b;
    reg [5:0] live_address;
    wire live_here = chosen_b ? live_b : live_a;
    wire live_write = byte_new && !next_alt && live_here;
    always @(posedge clk)
        if (!host_run) begin
            live_a <= 1'b0; live_b <= 1'b0; live_address <= 6'd0;
        end else if (ena) begin
            if (command_new) begin
                if (((command == 4'd13) || (command == 4'd14)) && !chosen_b) live_a <= command == 4'd13;
                if (((command == 4'd13) || (command == 4'd14)) && chosen_b) live_b <= command == 4'd13;
                if (command == 4'd15) begin live_a <= 1'b0; live_b <= 1'b0; end
            end
            if (byte_new && live_here) begin
                if (next_alt) live_address <= {host_c[1:0], low_nibble};
                else if (!live_address[5]) live_address[4:0] <= live_address[4:0] + 5'd1;
            end
        end
    wire any_write = load_mode ? load_write : live_write;
    wire any_register = load_mode ? load_register : live_address[5];
    wire [4:0] any_address = load_mode ? byte_address : live_address[4:0];
    wire [7:0] any_data = load_mode ? uio_in : {host_c[3:0], low_nibble};
    reg [23:0] clocks;                // free, for time stamps
    always @(posedge clk)
        if (!clean_n) clocks <= 24'd0;
        else if (ena) clocks <= clocks + 24'd1;

    wire a_give, a_last, a_ok, a_flag, b_give, b_last, b_ok, b_flag;
    wire [7:0] a_byte, b_byte, a_out, a_oe, b_out, b_oe;
    channel #(.AW(AW)) a (
        .clk(clk), .rst_n(clean_n), .ena(ena), .load_mode(load_mode), .live(live_a), .load_write(any_write),
        .load_register(any_register), .load_address(any_address), .load_data(any_data), .chosen(!chosen_b),
        .byte_address(byte_address), .clocks(clocks),
        .register_out(register_a), .loader_out(loader_a), .status_out(status_a), .summary(summary_a), .ready(ready_a),
        .host_push(byte_new && !chosen_b && !live_a), .host_alt(next_alt), .host_last(next_last), .host_byte({host_c[3:0], low_nibble}),
        .host_pop(pop_new && !chosen_b), .host_command(command_new && !chosen_b), .command(command),
        .peer_give(a_give), .peer_last(a_last), .peer_byte(a_byte), .peer_ok(b_ok),
        .from_peer(b_give), .from_peer_last(b_last), .from_peer_byte(b_byte), .from_peer_ok(a_ok),
        .peer_flag(b_flag), .flag_out(a_flag),
        .pin_in(uio_in), .pin_out(a_out), .pin_oe(a_oe)
    );
    generate if (CHANNELS == 2) begin : two
        channel #(.AW(AW)) b (
            .clk(clk), .rst_n(clean_n), .ena(ena), .load_mode(load_mode), .live(live_b), .load_write(any_write),
            .load_register(any_register), .load_address(any_address), .load_data(any_data), .chosen(chosen_b),
            .byte_address(byte_address), .clocks(clocks),
            .register_out(register_b), .loader_out(loader_b), .status_out(status_b), .summary(summary_b), .ready(ready_b),
            .host_push(byte_new && chosen_b && !live_b), .host_alt(next_alt), .host_last(next_last), .host_byte({host_c[3:0], low_nibble}),
            .host_pop(pop_new && chosen_b), .host_command(command_new && chosen_b), .command(command),
            .peer_give(b_give), .peer_last(b_last), .peer_byte(b_byte), .peer_ok(a_ok),
            .from_peer(a_give), .from_peer_last(a_last), .from_peer_byte(a_byte), .from_peer_ok(b_ok),
            .peer_flag(a_flag), .flag_out(b_flag),
            .pin_in({uio_in[3:0], uio_in[7:4]}), .pin_out(b_out), .pin_oe(b_oe)
        );
    end else begin : one
        assign {register_b, loader_b, status_b, b_out, b_oe, b_byte} = 48'd0;
        assign {summary_b, ready_b, b_give, b_last, b_ok, b_flag} = 8'd0;
    end endgenerate

    // Channel A wins a pin that both drive.
    wire [7:0] b_out_here = {b_out[3:0], b_out[7:4]};
    wire [7:0] b_oe_here = {b_oe[3:0], b_oe[7:4]};
    wire [7:0] from_b = b_oe_here & ~a_oe;
    wire [7:0] both = {chosen_b, ready_b, summary_b, summary_a};
    wire both_here = byte_address == 5'd14;
    wire [7:0] register_out = both_here ? both : chosen_b ? register_b : register_a;
    wire [7:0] loader_out = (both_here && load_register) ? both : chosen_b ? loader_b : loader_a;
    assign uio_out = load_mode ? loader_out : (a_out & ~from_b) | (b_out_here & from_b);
    assign uio_oe = !clean_n ? 8'h00 : load_mode ? (load_write ? 8'h00 : 8'hff) : a_oe | b_oe_here;
    assign uo_out = runtime_read ? register_out : chosen_b ? status_b : status_a;
endmodule

`default_nettype wire
