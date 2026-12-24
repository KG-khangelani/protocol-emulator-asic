// SPDX-License-Identifier: Apache-2.0
// Bound successors at an arbitrary statically programmed address. Only
// the watched word is immutable. The rest of the program may even vary.
`default_nettype none
module successors(input wire clk, input wire [31:0] word, input wire [7:0] sampled);
    reg started = 0;
    (* anyconst *) reg [7:0] address;
    (* anyconst *) reg [31:0] fixed;
    wire [7:0] pc, fetch, target;
    wire [1:0] state;
    wire active, input_wait, jump, skip, shift, phase;
    wire [15:0] left, period;
    m1_engine engine(
        .clk(clk), .rst_n(started), .ena(1'b1),
        .instruction(word), .instruction_valid(1'b1),
        .sampled_inputs(sampled), .tx_payload(8'b0), .tx_payload_alt(8'b0),
        .pc(pc), .prefetch_pc(fetch), .state(state), .wait_left(left),
        .wait_is_input_status(input_wait), .wait_timeout_skip_status(skip),
        .wait_timeout_jump(jump), .wait_failure_pc(target),
        .loop_active_status(active), .shift_active_status(shift),
        .phase_active(phase), .shift_period_status(period)
    );
    wire [8:0] dest = {1'b0,pc} + 9'd1 + {4'b0,word[28:24]};
    wire legal = word[31:24] == 0 || word == 32'h80000000 ||
        (word[31:30] == 3 && word[25:24] == 1) ||
        (word[31:29] == 3 && word[28:24] != 0 && word[23:0] == 0 && !dest[8]);
    wire [7:0] next_word = address + 8'd1;
    wire [7:0] after_skip = next_word + {3'b0,fixed[28:24]};
    wire watching = pc == address;
    wire test_word = fixed[31:30] == 3 && fixed[25:24] == 1;
    wire halt = fixed == 32'h80000000;
    reg [7:0] predicted = 0;

    always @(posedge clk) begin
        started <= 1;
        predicted <= fetch;
        if (started) begin
            if (state == 0) begin
                assume(legal);
                if (watching) assume(word == fixed);
            end
            assert(pc == predicted);
            assert(state != 3 && !active && !shift && !phase && period == 0);
            if (state == 1) assert(input_wait && jump && !skip && left != 0);
            if (watching) begin
                if (state == 2) assert(halt);
                if (state == 1) assert(test_word && target == fixed[23:16]);
                if (halt) assert(fetch == address);
                else if (test_word) begin
`ifdef OMIT_TIMEOUT_EDGE
                    assert(fetch == address || fetch == next_word);
`else
                    assert(fetch == address || fetch == next_word || fetch == fixed[23:16]);
`endif
                end else if (fixed[31:24] == 0) assert(fetch == next_word);
                else assert(fetch == after_skip);
`ifdef EXAMPLES
                cover(state == 1 && fetch == address && target != address);
                cover(state == 1 && fetch == next_word && target != next_word);
                cover(state == 1 && fetch == target && target != address && target != next_word);
                cover(state == 2 && address != 0);
`endif
            end
        end
    end
endmodule
`default_nettype wire
