// SPDX-License-Identifier: Apache-2.0
// MSB-first serial polynomial recurrence, independent of the compiler's
// reflected transition table. Strobe and data are both arbitrary inputs.
`default_nettype none
module crc(input wire clk, input wire [7:0] pins);
    reg started = 0;
    reg [31:0] instruction;
    wire [7:0] pc, value, oe, failure;
    wire [1:0] state;
    wire [15:0] wait_left, shift_period;
    wire [2:0] pin;
    wire input_wait, level, skip, jump, loop, shifting;
    `include "image.vh"
    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1), .sampled_inputs(pins),
        .instruction(instruction), .instruction_valid(pc < Length),
        .tx_payload(8'b0), .tx_payload_alt(8'b0),
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe),
        .wait_left(wait_left), .wait_is_input_status(input_wait),
        .wait_pin_status(pin), .wait_level_status(level),
        .wait_timeout_skip_status(skip), .wait_timeout_jump(jump), .wait_failure_pc(failure),
        .loop_active_status(loop), .shift_active_status(shifting), .shift_period_status(shift_period)
    );
    localparam [3:0] Boot=0, Idle=1, Sample=2, Await=3, Wrap=4,
                     Mark=5, Clear=6, Guard=7, Stop=8;
    reg [3:0] mode = Boot;
    reg [4:0] q = 5'b11111;
    reg [6:0] left;
    reg first;
    reg halted = 0;
    wire feedback = q[4] ^ pins[1];
    wire [4:0] next_q = {q[3:0], 1'b0} ^ (feedback ? 5'b00101 : 5'b00000);
    wire [7:0] marker = q == 5'b01100 ? 8'd16 : 8'd32;
    wire [7:0] base = marker == 16 ? 69 : 73;
    reg [7:0] address;
    `include "address.vh"
    always @(posedge clk) begin
        started <= 1'b1;
        if (started) begin
            assert (pc < Length && state != 3);
            assert (oe == (mode == Boot ? 0 : 48));
            assert (value == (mode == Clear ? marker : 0));
            assert ((state == 2) == halted);
            cover (value == 16);
            cover (value == 32);
            cover (mode == Wrap);
            cover (halted);
            case (mode)
                Boot: mode <= Idle;
                Idle: if (pins[0]) begin mode <= Sample; first <= 1; end
                Sample: begin
                    q <= next_q;
                    mode <= !first && q == 31 && !pins[1] ? Wrap : Await;
                    left <= 74;
                end
                Wrap: mode <= pins[0] ? Stop : Await;
                Await: if (pins[0]) begin mode <= Sample; first <= 0; end
                       else if (left == 1) mode <= Mark;
                       else left <= left - 1'b1;
                Mark: mode <= Clear;
                Clear: mode <= Guard;
                Guard: begin mode <= pins[0] ? Stop : Idle; q <= 31; end
                Stop: halted <= 1;
            endcase
`ifdef INDUCTION
            // Auxiliary assertions are obligations, never assumptions.
            assert (!loop && !shifting && shift_period == 0);
            if (state == 1) begin
                assert (input_wait && !skip && jump && failure == instruction[23:16]);
                assert (pin == 0 && level && wait_left != 0 && wait_left <= instruction[15:0]);
                assert (mode == Await || mode == Idle);
            end
            if (halted) assert (mode == Stop);
            case (mode)
                Boot: assert (pc == 0 && q == 31);
                Idle: assert (pc == 1 && q == 31);
                Sample: if (first) assert (pc == 2 && q == 31);
                        else assert (pc == address + 1);
                Await: begin
                    assert (pc == address);
                    assert (left == (state == 1 ? wait_left : 74));
                end
                Wrap: assert (pc == 67 && left == 74 && q == 27);
                Mark: assert (pc == base);
                Clear: assert (pc == base + 1);
                Guard: assert (pc == base + 2);
                Stop: assert (pc == 68 || pc == 72 || pc == 76);
                default: assert (0);
            endcase
`endif
        end
    end
endmodule
`default_nettype wire
