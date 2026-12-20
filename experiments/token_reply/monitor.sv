// SPDX-License-Identifier: Apache-2.0
// Clock-based observer for one endpoint, with all post-PID J/K symbols
// symbolic and fixed for the entire execution. No assumptions on the pins.
`default_nettype none
`ifdef DIRECTED_COVER
module monitor(input wire clk);
    `include "examples.vh"
`else
module monitor(input wire clk, input wire [7:0] pins);
    (* anyconst *) reg [17:0] pattern;
`endif
    reg started = 0;
    reg [31:0] instruction, word;
    wire [7:0] pc, value, oe, failure, remaining, first, last;
    wire [1:0] state;
    wire [15:0] wait_left, shift_period;
    wire [2:0] pin;
    wire input_wait, level, skip, jump, loop, shifting;
    `include "image.vh"
    `include "symbolic.vh"

    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1), .sampled_inputs(pins),
        .instruction(word), .instruction_valid(pc < Length),
        .tx_payload(8'b0), .tx_payload_alt(8'b0),
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe),
        .wait_left(wait_left), .wait_is_input_status(input_wait),
        .wait_pin_status(pin), .wait_level_status(level),
        .wait_timeout_skip_status(skip), .wait_timeout_jump(jump), .wait_failure_pc(failure),
        .loop_active_status(loop), .loop_remaining_status(remaining),
        .loop_start_status(first), .loop_end_status(last),
        .shift_active_status(shifting), .shift_period_status(shift_period)
    );

    localparam [3:0] Idle=0, Head=1, Lock=2, Body=3, Guard=4, Tx=5,
                     Done=6, Seek=7, Quiet=8, Check=9, Stop=10;
    reg [3:0] mode = Idle;
    reg [9:0] age = 0;
    reg stopped = 0;
    reg mismatch;
    `include "observations.vh"

    wire drive = mode == Tx && age >= 2;
    wire [9:0] n = age-2;
    wire [7:0] nak = n < 33 ? 1 : n < 67 ? 2 : n < 100 ? 1 :
                     n < 134 ? 2 : n < 167 ? 1 : n < 201 ? 2 :
                     n < 267 ? 1 : n < 333 ? 2 : n < 433 ? 1 :
                     n < 500 ? 2 : n < 533 ? 1 : n < 600 ? 0 : 2;

    always @(posedge clk) begin
        started <= 1;
        if (started) begin
            assert (pc < Length && state != 3);
            assert ((state == 2) == stopped);
            assert (oe == (drive ? 3 : 0));
            assert (value == (drive ? nak : 0));
            cover (mode == Seek);
            cover (mode == Stop);
            cover (drive && value == 0);
            cover (mode == Done);
            age <= 0;
            case (mode)
                Idle: if (pins[0]) begin mode <= Head; age <= 1; end
                Head: if (mismatch) mode <= Seek;
                      else if (age == 484) mode <= Lock;
                      else age <= age + 1'b1;
                Lock: if (pins[0]) begin mode <= Body; age <= 1; end
                      else if (age == 30) mode <= Seek;
                      else age <= age + 1'b1;
                Body: if (mismatch) mode <= Seek;
                      else if (age == FinalSample) mode <= Guard;
                      else age <= age + 1'b1;
                Guard: if (!pins[1]) mode <= Seek;
                       else if (age == 112) mode <= Tx;
                       else age <= age + 1'b1;
                Tx: if (age == 634) mode <= Done;
                    else age <= age + 1'b1;
                Done: mode <= pins[1] ? Seek : Stop;
                Seek: if (pins[1]) mode <= Quiet;
                Quiet: if (!pins[1]) mode <= Check;
                       else if (age == 245) mode <= Idle;
                       else age <= age + 1'b1;
                Check: mode <= pins[1] ? Stop : Seek;
                Stop: stopped <= 1;
                default: assert (0);
            endcase
`ifdef INDUCTION
            // Relate the observer to the actual microstate. Every relation
            // is an assertion to prove on both base and induction steps.
            assert (!shifting && shift_period == 0);
            if (stopped) assert (mode == Stop);
            if (state == 1) begin
                assert (wait_left > 0 && wait_left <= word[15:0]);
                assert ((word[31:16] == 16'h4000 && !input_wait) ||
                        (word[31:30] == 3 && input_wait && jump && !skip &&
                         pin == word[29:27] && level == word[26] && failure == word[23:16]));
            end
            `include "relations.vh"
`endif
        end
    end
endmodule
`default_nettype wire
