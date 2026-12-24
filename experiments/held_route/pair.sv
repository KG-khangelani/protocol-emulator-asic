// SPDX-License-Identifier: Apache-2.0
// Force one synchronous reset at entry. Check arbitrary subsequent words,
// validity, enables, resets, pin histories and both transmit payloads.
`default_nettype none
module pair (
    input wire clk, rst_n, ena, valid,
    input wire [31:0] word,
    input wire [7:0] pins, tx0, tx1
);
    reg started = 1'b0;
    wire reset_n = started && rst_n;
    wire [127:0] status [0:1];
    wire [7:0] prefetch [0:1];
    wire [10:0] hidden [0:1];
    wire supported = word[31:24] == 0 || word == 32'h80000000 ||
        (word[31:29] == 3'b011 && word[28:24] != 0 && word[23:8] == 0) ||
        (word[31:30] == 2'b11 && (word[24] || word[23:16] == 0)) ||
        (word[31:29] == 3'b101 && word[21:2] == 0 && word[27:25] != word[24:22]);
`ifdef SAME_WORD
    wire [31:0] golden = word;
`else
    // A reserved HALT encoding forces fault. Preserve order and RX index
    // so even the unstroked receive data must agree on a rejected word.
    wire [31:0] golden = supported ? word : (32'h80000001 | (word & 32'h11c00000));
`endif
    wire immediate, expired, aborted, rejected, committed;
    // An old burst with period 16384 also has the DRIVE selector bits.
    // Observe it on a real issue so a missing fetch cannot satisfy the cover.
    reg [31:0] last_issue;

    genvar i;
    generate for (i = 0; i < 2; i = i+1) begin : side
        wire [7:0] pc, value, oe, failure, first, last, remaining, outgoing, received, data;
        wire [1:0] state;
        wire [15:0] left, period;
        wire [2:0] pin, bits, tx, rx;
        wire waiting, level, skip, timed, loop, shifting, msb, burst, slot, write;
        wire jump, phase, prepared;
        wire [31:0] bus = i == 0 ? golden : word;
`define PORTS \
        .clk(clk), .rst_n(reset_n), .ena(ena), .instruction(bus), .instruction_valid(valid), \
        .sampled_inputs(pins), .tx_payload(tx0), .tx_payload_alt(tx1), \
        .pc(pc), .state(state), .wait_left(left), .gpio_value(value), .gpio_oe(oe), \
        .wait_is_input_status(waiting), .wait_pin_status(pin), .wait_level_status(level), \
        .wait_timeout_skip_status(skip), .wait_is_shift_status(timed), \
        .loop_active_status(loop), .loop_remaining_status(remaining), \
        .loop_start_status(first), .loop_end_status(last), .shift_active_status(shifting), \
        .shift_bits_done_status(bits), .shift_msb_first_status(msb), \
        .shift_tx_pin_status(tx), .shift_rx_pin_status(rx), .shift_tx_data_status(outgoing), \
        .shift_rx_data_status(received), .shift_burst_status(burst), .shift_period_status(period), \
        .shift_tx_slot_status(slot), .shift_result_write(write), .shift_result_data(data), \
        .prefetch_pc(prefetch[i]), .wait_timeout_jump(jump), .wait_failure_pc(failure), \
        .phase_active(phase), .phase_prepared(prepared)
        if (i == 0) begin : original
            reference_engine dut (`PORTS);
        end else begin : reduced
            candidate_engine dut (`PORTS);
            wire issue = reset_n && ena && state == 0;
            wire instant = issue && valid && word[31:30] == 3 && word[24] &&
                           word[15:0] == 0 && pins[word[29:27]] != word[26];
            wire pending = reset_n && ena && state == 1 && waiting &&
                           left == 1 && jump && pins[pin] != level;
            reg keep_now = 0, keep_later = 0, clear = 0, illegal = 0;
            reg [2:0] count;
            always @(posedge clk) begin
                last_issue <= issue && valid ? word : 0;
                count <= bits;
                keep_now <= shifting && loop && instant && word[25];
                keep_later <= shifting && loop && pending && skip;
                clear <= shifting && ((instant && !word[25]) || (pending && !skip));
                illegal <= issue && (!valid || !supported);
`ifndef CONTROL
                if (started) begin
                    if (issue && (!valid || !supported)) assert (!write);
                    if (illegal) assert (state == 3);
                    if (keep_now || keep_later)
                        assert (!loop && shifting && bits == count && state == 0);
                    if (clear) assert (!loop && !shifting && state == 0);
                end
`endif
            end
            assign immediate = keep_now && !loop && shifting && state == 0;
            assign expired = keep_later && !loop && shifting && state == 0;
            assign aborted = clear && !shifting && state == 0;
            assign rejected = illegal && state == 3 && last_issue == 32'hb6680000;
            assign committed = write;
        end
`undef PORTS
        // Include the receive bus even when its write strobe is low.
        assign status[i] = {pc, state, left, value, oe, waiting, pin, level, skip, timed,
                            loop, remaining, first, last, shifting, bits, msb, tx, rx,
                            outgoing, received, burst, period, slot, write, data};
        assign hidden[i] = {jump, failure, phase, prepared};

`ifndef CONTROL
        always @(posedge clk) if (started) begin
            assert (period == 0 && !timed && !burst && !slot && !phase && !prepared);
            if (state == 0) assert (!waiting && left == 0);
            if (state == 1) assert (waiting && left != 0);
        end
`endif
    end endgenerate

    always @(posedge clk) begin
        started <= 1'b1;
        if (started) begin
            // The negative controls must affect fetch, even if a state bit diverges earlier.
            assert (prefetch[0] == prefetch[1]);
`ifndef CONTROL
            assert (status[0] == status[1]);
            assert (hidden[0] == hidden[1]);
`endif
`ifdef WITNESSES
            cover (immediate);
            cover (expired);
            cover (aborted);
            cover (rejected);
            cover (committed);
`endif
        end
    end
endmodule
`default_nettype wire
