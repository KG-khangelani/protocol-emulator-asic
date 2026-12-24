// SPDX-License-Identifier: Apache-2.0
// All traces start with a reset. Subsequent steps are enabled, as in
// the active part of the public requester. The instruction stream, valid
// bit and both payloads can vary arbitrarily even within one request.
`default_nettype none
module exclude(input wire clk, valid, input wire [31:0] word,
               input wire [15:0] payload, input wire [7:0] pins);
    reg started = 0;
    wire [1:0] state;
    wire [7:0] value, oe, rx, data, result;
    wire [2:0] bits, pin;
    wire [15:0] period;
    wire active, phase, prepared, msb, write, committed;
    wire serial = word[31:29] == 3'b101;
    wire burst_code = serial && word[21];
    wire issue = state == 0 && valid;
    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1), .instruction(word), .instruction_valid(valid),
        .tx_payload(payload[7:0]), .tx_payload_alt(payload[15:8]), .sampled_inputs(pins),
        .state(state), .gpio_value(value), .gpio_oe(oe), .shift_result_write(write),
        .shift_result_data(data), .shift_active_status(active), .shift_bits_done_status(bits),
        .shift_rx_pin_status(pin), .shift_rx_data_status(rx), .shift_period_status(period),
        .shift_msb_first_status(msb), .phase_active(phase), .phase_prepared(prepared)
    );
    m1_data_store regs (
        .clk(clk), .rst_n(started), .ena(1'b1), .register_select(1'b0),
        .register_write(1'b0), .register_address(5'b0), .data_in(8'b0),
        .shift_result_write(write), .shift_result_data(data), .rx_valid(committed),
        .rx_result(result)
    );
    always @(posedge clk) started <= 1;

`ifdef DONE
    // If the final drive of DONE also writes RX, a valid RX value of
    // 0xa5 requires a final one in either order. Only CS is high then.
    // A single select interval cannot supply the prefix 1010 on CS.
    reg low = 0, closed = 0, candidate = 0;
    reg terminal = 0;
    wire [7:0] ordered = msb ? rx : {rx[0],rx[1],rx[2],rx[3],rx[4],rx[5],rx[6],rx[7]};
    wire set_word = issue && word[31:24] == 0;
    always @(posedge clk) if (started) begin
        // Connect the observation one clock before HALT to the real
        // terminal transition. No write can coincide with that HALT.
        terminal <= issue && word == 32'h80000000 && !active && !write;
        if ($past(started) && $past(state) != 2 && state == 2)
            assert (terminal);
        if ($past(started) && $past(state) == 3) assert (state == 3);
        if (!pins[2]) low <= 1;
        if (low && pins[2]) closed <= 1;
        if (closed) assume (pins[2]);
        candidate <= !value[4] && pins == 4
`ifndef CONTROL
                     && !set_word
`endif
                     ;
        // An immediate HALT needs RUN and a completed shift. It performs
        // no RX write, so the result must already be the requested byte.
        if (candidate && value[4] && state == 0 && !active)
            assert (!(committed && result == 8'ha5));
        if (active && pin == 2) begin
            if (bits == 2 && ordered[1:0] == 2'b10) assert (low);
            if (bits == 3 && ordered[2:0] == 3'b101) assert (closed);
            if (bits == 4) assert (ordered[3:0] != 4'b1010);
            if (bits == 5) assert (ordered[4:0] != 5'b10100);
            if (bits == 6) assert (ordered[5:0] != 6'b101001);
            if (bits == 7) assert (ordered[6:0] != 7'b1010010);
        end
    end
`elsif BURST
    // A bad encoding or a conflicting operation may instead fault.
    // The first issue fixes the enables. Count subsequent fetch slots
    // lost by even the fastest legal burst, including its last wait.
`ifdef CONTROL
    localparam [4:0] Lost = 16;
`else
    localparam [4:0] Lost = 15;
`endif
    reg [4:0] left = 0;
    reg [7:0] fixed;
    reg starting = 0;
    always @(posedge clk) if (started) begin
        assert (left <= Lost);
        starting <= issue && burst_code;
        if (starting) fixed <= oe;
        if (issue && burst_code) left <= Lost;
        else if (left != 0) left <= left - 1'b1;
        if (left != 0 && state != 3) begin
            assert (state == 1 && period >= 2);
            if (!starting) assert (oe == fixed);
        end
        // Compare the enables *after* the final waiting step too.
        if (left == 0 && !starting && $past(started) && $past(left) == 1 && state != 3)
            assert (oe == fixed);
    end
`else
    // With no possible burst, no manual STEP, and at most one of
    // DRIVE and SAMPLE, test the actual RX write and valid bit.
    (* anyconst *) reg drive;
    always @(posedge clk) if (started) begin
        if (issue && serial) begin
            assume (!word[21]);
`ifndef CONTROL
            assume (word[20:19] == (drive ? 2'b01 : 2'b10));
`else
            assume (word[20:19] == 2'b01 || word[20:19] == 2'b10);
`endif
        end
        assert (!write && !committed);
`ifndef CONTROL
        assert (period == 0 && bits == 0 && (!active || drive));
        assert (active == phase && phase == prepared);
`endif
    end
`endif
endmodule
`default_nettype wire
