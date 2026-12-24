// SPDX-License-Identifier: Apache-2.0
// Absolute time and raw values only. No feedback from the engine or ROM.
`default_nettype none
module probes(input wire clk, input wire [7:0] raw);
    reg started = 0;
    reg [9:0] tick = 0;
    reg [8:0] seen;
    wire [7:0] value, oe, pc, pins, failure, first;
    wire [15:0] left, period;
    wire [1:0] state;
    wire [2:0] pin, bits;
    wire shift, active, phase, prepared, write, level, input_wait, skip, jump;
    reg [31:0] instruction;
    `include "image.vh"

    m1_input_sync sync (.clk(clk), .rst_n(started), .async_in(raw), .sampled_in(pins));
    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1), .sampled_inputs(pins),
        .instruction(instruction), .instruction_valid(pc < Length),
        .tx_payload(8'd0), .tx_payload_alt(8'd0),
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe),
        .wait_left(left), .wait_is_input_status(input_wait),
        .wait_pin_status(pin), .wait_level_status(level),
        .wait_timeout_skip_status(skip), .wait_timeout_jump(jump), .wait_failure_pc(failure),
        .loop_active_status(active), .loop_start_status(first),
        .shift_active_status(shift), .phase_active(phase), .phase_prepared(prepared),
        .shift_period_status(period), .shift_bits_done_status(bits), .shift_result_write(write)
    );

    // Meaning of this particular program, written without its decision graph.
    wire ab = (seen[0] && seen[2]) || (seen[0] && seen[3]) || (seen[2] && seen[3]);
    wire de = (seen[4] && seen[5]) || (seen[4] && seen[6]) || (seen[5] && seen[6]);
    wire accept = ab && de && !(seen[1] || seen[7] || seen[8]);
    wire [7:0] expected = tick != 627 ? 0 : accept ? 32 : 16;
    reg previous_accept = 0;
    always @(posedge clk) begin
        started <= 1;
        if (started) begin
            tick <= tick == 629 ? 0 : tick+1'b1;
            case (tick)
                1:   seen[0] <= raw[0];
                3:   seen[1] <= raw[3];
                13:  seen[2] <= raw[1];
                25:  seen[3] <= raw[2];
                73:  seen[4] <= raw[0];
                585: seen[5] <= raw[1];
                617: seen[6] <= raw[2];
                621: seen[7] <= raw[3];
                623: seen[8] <= raw[0];
            endcase
            assert (value == expected && oe == expected);
            assert (pc < Length && state < 2 && !write);
            if (tick == 627) begin
                previous_accept <= accept;
                cover (value == 32);
                cover (previous_accept && value == 16);
            end
        end
    end

`ifdef INDUCTION
    always @(posedge clk) if (started) begin
        assert (tick < 630 && !active && !shift && !phase && !prepared && period == 0 && bits == 0);
        if (state == 1) begin
            assert (input_wait && skip && jump && instruction[31:30] == 3 && instruction[25:24] == 3);
            assert (pin == instruction[29:27] && level == instruction[26]);
            assert (failure == instruction[23:16] && first == instruction[15:8]);
        end
        case (tick)
            3:   assert (seen[0] == pins[0]);
            5:   assert (seen[1] == pins[3]);
            15:  assert (seen[2] == pins[1]);
            27:  assert (seen[3] == pins[2]);
            75:  assert (seen[4] == pins[0]);
            587: assert (seen[5] == pins[1]);
            619: assert (seen[6] == pins[2]);
            623: assert (seen[7] == pins[3]);
            625: assert (seen[8] == pins[0]);
        endcase
        if (tick >= 626) begin
            assert (pc == (accept ? 24 : 21) + (tick == 629 ? 2 : tick-626));
            assert (tick == 629 ? state == 1 && left == 1 : state == 0);
        end else begin
            `include "nodes.vh"
        end
    end
`endif
endmodule
`default_nettype wire
