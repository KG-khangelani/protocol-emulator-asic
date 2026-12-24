// SPDX-License-Identifier: Apache-2.0
// All pins are synchronized. Nothing in the peer observes the ROM or DUT.
`default_nettype none
module bridge(input wire clk, input wire [7:0] external, input wire [8:0] fresh,
              input wire extend, interrupt, free_bit);
    reg started = 0;
    always @(posedge clk) started <= 1;
`ifdef DIRECTED
    wire [7:0] tx0 = 8'ha5, tx1 = 8'h3c;
`else
    (* anyconst *) reg [7:0] tx0, tx1;
`endif
    reg [31:0] instruction;
    wire [7:0] pc, value, oe, failure, first, last, remaining, tx, rx, data;
    wire [1:0] state;
    wire [15:0] left, period;
    wire [2:0] pin, bits, tx_pin, rx_pin;
    wire input_wait, level, skip, jump, loop, active, phase, prepared, msb, write;
    wire [7:0] pins;
    `include "image.vh"
    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1), .sampled_inputs(pins),
        .instruction(instruction), .instruction_valid(pc < Length),
        .tx_payload(tx0), .tx_payload_alt(tx1),
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe),
        .wait_left(left), .wait_is_input_status(input_wait),
        .wait_pin_status(pin), .wait_level_status(level),
        .wait_timeout_skip_status(skip), .wait_timeout_jump(jump), .wait_failure_pc(failure),
        .loop_active_status(loop), .loop_start_status(first), .loop_end_status(last),
        .loop_remaining_status(remaining), .shift_active_status(active),
        .phase_active(phase), .phase_prepared(prepared), .shift_period_status(period),
        .shift_bits_done_status(bits), .shift_msb_first_status(msb),
        .shift_tx_pin_status(tx_pin), .shift_rx_pin_status(rx_pin),
        .shift_tx_data_status(tx), .shift_rx_data_status(rx),
        .shift_result_write(write), .shift_result_data(data)
    );

    always @(posedge clk) if (started) begin
        assert (pc < Length && state != 3);
        assert (!(|((value | oe) & 8'h87)) && !(|(value & ~oe)));
    end

`ifdef INDUCTION
    // The two service copies have the same loop offsets. All relationships
    // to hidden engine state are assertions for both base and induction.
    wire [7:0] base = pc >= 82 ? 82 : 24;
    wire [7:0] offset = pc - base;
    always @(posedge clk) if (started) begin
        assert (period == 0 && phase == active);
        if (state == 1) begin
            assert (left > 0 && left <= instruction[15:0]);
            if (input_wait) begin
                assert (instruction[31:30] == 3 && !skip && jump);
                assert (pin == instruction[29:27] && level == instruction[26]);
                assert (failure == instruction[23:16]);
            end else assert (instruction[31:16] == 16'h4000);
        end
        // The framing-error handler clears the pins before the potentially
        // unbounded break wait. Exclude stale READY throughout that wait.
        if (pc >= 123) assert (oe == 0);
        if (state == 2) assert (instruction == 32'h80000000 && oe == 0);
        assert (loop == (offset >= 3 && offset < 27));
        assert (prepared == (offset >= 4 && offset <= 15));
        if (loop) begin
            assert (first == base+3 && last == base+27 && remaining > 0 && remaining <= 8);
            assert (bits == (offset <= 15 ? 8-remaining : (9-remaining) % 8));
            assert (active == ((offset == 3 && remaining < 8) || prepared ||
                              (offset > 15 && remaining > 1)));
            if (active) assert (msb && tx_pin == 3 && rx_pin == 1);
        end else assert (!active && bits == 0);
        if (oe[3]) assert (offset == 0 || (offset == 3 && remaining < 8) ||
                           (offset >= 4 && offset <= 27) || offset == 33 || offset == 34);
    end
`endif

`ifdef SAFETY
    // A stalled service may remain in the error handler until deselection.
`ifdef DIRECTED
    // Cover only. After serial zero and six idle clocks, either deselect
    // at age 7 or raise SCK one tick early and leave it high.
    reg [7:0] tick = 0;
    (* anyconst *) reg deselect;
    always @(posedge clk) if (started) tick <= tick + 1'b1;
    assign pins = {tick < 6 || tick >= 166, 4'b0, tick < 188 || (deselect && tick >= 195),
                   1'b0, !deselect && tick >= 202};
`else
    assign pins = external;
`endif
    reg [3:0] high = 0;
    reg [4:0] stationary = 0;
    reg old_level;
    always @(posedge clk) if (started) begin
        high <= {high[2:0], pins[2]};
        old_level <= pins[0];
        if (pins[2]) stationary <= 0;
        else if (!stationary || old_level != pins[0]) stationary <= 1;
        else if (stationary < 20) stationary <= stationary + 1'b1;
        if (&high || stationary == 20) assert (!oe[3]);
        cover (&high[2:0] && oe[3]);
        cover (stationary == 19 && oe[3]);
    end
`else
    // A clean serial frame, a fixed six-tick gap, any number of parked
    // interruptions and a successful SPI transfer. Next start after at
    // least ten high-CS samples, including the four Finish samples.
    localparam [2:0] Idle=0, Serial=1, Gap=2, Active=3, Abort=4, Finish=5;
    reg [2:0] mode = Idle;
    reg [3:0] age = 0, pos = 0;
    reg [4:0] half = 0;
    reg [8:0] symbol;
    reg [7:0] request;
    reg parked;
    wire odd = half[0];
    wire trailer = half == 16;
    wire [10:0] packet = {1'b1, symbol, 1'b0};
    wire serial_in = mode == Serial ? packet[pos] : 1'b1;
    wire even = ~^symbol;
    wire [7:0] reply = even ? tx0 : tx1;
`ifdef DIRECTED
    // Deliberately abandon a second attempt at the final SAMPLE. A fresh
    // request must overwrite that result. Then choose the opposite slot.
    reg [1:0] retries = 0;
    reg serviced = 0;
    wire [8:0] next_symbol = serviced ? 9'd1 : 9'd0;
    wire [7:0] next_rx = serviced ? 8'h69 : retries == 2 ? 8'hef : 8'h12;
    wire hold = 0, wide = odd, noise = 0;
    wire stop_early = (retries == 0 && half == 0 && age == 5) ||
                      (retries == 1 && half == 15 && age == 2);
`else
    wire [8:0] next_symbol = fresh;
    wire [7:0] next_rx = external;
    wire hold = extend, wide = extend, noise = free_bit, stop_early = interrupt;
`endif
    wire cut = mode == Active && stop_early && (half != 0 || age >= 5) &&
               (!trailer || age == 0);
    wire selected = mode == Active && !cut;
    wire old_sck = age == 0 ? !odd : odd;
    wire sck = cut ? old_sck : mode == Abort ? (age < 4 && parked) : selected && odd;
    wire mosi = selected && !trailer && odd && age == 2 ? request[7-half[4:1]] : noise;
    assign pins = {serial_in, 4'b0, !selected, mosi, sck};
    always @(posedge clk) if (started) begin
        case (mode)
            Idle: if (age == 5) begin
                if (!hold) begin mode <= Serial; pos <= 0; age <= 0; symbol <= next_symbol; end
            end else age <= age + 1'b1;
            Serial: if (age == 15) begin
                age <= 0;
                if (pos == 10) mode <= Gap;
                else pos <= pos + 1'b1;
            end else age <= age + 1'b1;
            Gap, Abort: if (age == (mode == Gap ? 5 : 7)) begin
                mode <= Active; age <= 0; half <= 0; request <= next_rx;
            end else age <= age + 1'b1;
            Active: if (cut) begin
                parked <= old_sck; mode <= Abort; age <= 1;
            end else if (age == 15 || (!trailer && age == 14 && !wide)) begin
                age <= 0;
                if (trailer) mode <= Finish;
                else half <= half + 1'b1;
            end else age <= age + 1'b1;
            Finish: if (age == 3) begin mode <= Idle; age <= 0; end
                    else age <= age + 1'b1;
            default: assert (0);
        endcase
    end

    // Observe the actual runtime RX selector. TX is supplied separately
    // above as two arbitrary stable bytes, with no writes during service.
    wire valid;
    wire [7:0] result;
    m1_data_store regs(
        .clk(clk), .rst_n(started), .ena(1'b1), .register_select(1'b1),
        .register_write(1'b0), .register_address(5'd2), .data_in(8'd0),
        .shift_result_write(write), .shift_result_data(data), .data_out(result), .rx_valid(valid)
    );
    wire [3:0] sent = trailer ? 8 : half[4:1] + (odd || age >= 3);
    wire [3:0] sampled = trailer ? 8 : half[4:1] + (odd && age >= 3);
    wire drives = sent != 0 && !(trailer && age >= 3);
    wire ready = mode == Gap || (mode == Serial && pos == 10 && age >= 11) ||
                 (mode == Finish && age < 2);
    wire done = mode == Finish && age == 2;
    wire [7:0] flag = ready ? 16 : done ? 32 : 0;
    always @(posedge clk) if (started) begin
        assert (state < 2);
        if (mode == Active) begin
            assert (oe == (drives ? 24 : 16));
            assert (value == (drives && reply[8-sent] ? 24 : 16));
            assert (write == (half == 15 && age == 2));
            if (write && !cut) assert (data == request);
        end else if (mode == Abort) begin
            assert (value[7:4] == 1 && oe[7:4] == 1);
            if (age >= 4) assert (!oe[3]);
        end else assert (oe == flag && value == flag && !write);
        if (done) assert (valid && result == request);
`ifdef DIRECTED
        if (cut) retries <= retries + 1'b1;
        if (done) serviced <= 1;
        cover (mode == Abort && age == 7 && retries == 2);
        cover (done && even && retries == 2 && value == 32 && valid && result == 8'hef);
        cover (done && serviced && !even && value == 32 && valid && result == 8'h69);
`endif
    end

`ifdef INDUCTION
    // PC, shift and wait invariants for this particular packing. A prefix
    // of n data bits stays on the first path iff its parity equals n mod 2.
    wire [3:0] n = pos - (age <= 8);
    wire alternate = (^(symbol & ((9'd1 << n)-1'b1))) != n[0];
    wire [7:0] node = 3 + 2*n + (alternate ? 58 : 0);
    wire [7:0] arm = even ? 82 : 24;
    wire listening = pc == arm+1 && (state == 0 || left >= 70);
    always @(posedge clk) if (started) begin
        if (mode != Active && mode != Abort) assert (!loop && !active);
        case (mode)
            Idle: assert (age <= 5 && pc == 0);
            Serial: begin
                assert (pos <= 10);
                if (pos == 0 && age <= 8) begin
                    if (age == 0) assert (pc == 0);
                    else if (age == 8) assert (pc == 2 && state == 0);
                    else assert (pc == 1 && (age == 1 ? state == 0 : state == 1 && left+age == 8));
                end else if (pos == 10 && age > 8) begin
                    if (age <= 11) assert (pc == arm+age-10 && state == 0);
                    else assert (pc == arm+1 && state == 1 && left+age == 92);
                end else if (age == 8) assert (pc == node+1 && state == 0);
                else if (age == 9) assert (pc == node && state == 0);
                else assert (pc == node && state == 1 && left+age == (age < 8 ? 8 : 24));
            end
            Gap: assert (age <= 5 && pc == arm+1 && state == 1 && left+age == 76);
            Active: begin
                assert (half <= 16 && base == arm);
                assert (bits == sampled[2:0] && active == (sent > 0 && sampled < 8));
                assert (prepared == (sent > sampled));
                if (active) assert (tx == (reply << sent) && rx == (request >> (8-sampled)));
                if (sampled == 8) assert (valid && result == request);
                if (loop) assert (remaining == 8 - half[4:1] + (!odd && age <= 1));
                if (age == 0) begin
                    if (half == 0) assert (listening);
                    else assert (offset == (odd ? 13 : 25) && (state == 0 || left == 1));
                end else if (age == 1)
                    assert (state == 0 && offset == (half == 0 ? 2 : odd ? 14 : 26));
                else if (trailer) begin
                    if (age <= 3) assert (offset == 25+age && state == 0);
                    else assert (offset == 28 && state == 1 && left+age == 84);
                end else begin
                    assert (state == (age == 5 || age == 8 || age == 11));
                    assert (offset == (odd ? 12 : 0) + age+1 -
                            (age >= 5) - (age >= 8) - (age >= 11));
                end
            end
            Abort: begin
                assert (age >= 1 && age <= 7);
                if (age >= 5) assert (listening && !active && (state == 0 || left >= 83-age));
            end
            Finish: begin
                assert (age <= 3 && valid && result == request);
                assert (pc == arm+28+age && (age == 0 ? state == 1 && left == 68 : state == 0));
            end
        endcase
    end
`endif
`endif
endmodule
`default_nettype wire
