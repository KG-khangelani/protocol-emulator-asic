// SPDX-License-Identifier: Apache-2.0
// Local instruction lemmas for an enabled arrival program after reset.
// Only instructions issued in RUN are constrained. No ROM, loader, line
// timing or valid counter sequence is assumed. Driven pins read back the
// registered output. All other pin samples are arbitrary.
`default_nettype none
module rules(input wire clk, input wire [31:0] word, input wire [7:0] external_pins);
    reg started = 0;
    wire [7:0] pc, prefetch, value, oe, sampled, failure;
    wire [1:0] state;
    wire [15:0] left, period;
    wire [2:0] pin;
    wire level, input_wait, skip, jump, looping, shifting, phase, prepared, write;
    wire [7:0] pads = (external_pins & ~oe) | (value & oe);

    m1_input_sync sync (
        .clk(clk), .rst_n(started), .async_in(pads), .sampled_in(sampled)
    );
    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1),
        .instruction(word), .instruction_valid(1'b1), .sampled_inputs(sampled),
        .tx_payload(8'd0), .tx_payload_alt(8'd0),
        .pc(pc), .prefetch_pc(prefetch), .gpio_value(value), .gpio_oe(oe),
        .state(state), .wait_left(left), .wait_is_input_status(input_wait),
        .wait_pin_status(pin), .wait_level_status(level), .wait_timeout_skip_status(skip),
        .wait_timeout_jump(jump), .wait_failure_pc(failure), .loop_active_status(looping),
        .shift_active_status(shifting), .shift_period_status(period),
        .phase_active(phase), .phase_prepared(prepared), .shift_result_write(write)
    );

    // Independent public state and delayed history. A budget of N permits
    // N more comparisons after the initial sample, including the deadline.
    reg [7:0] addr = 0, data = 0, enables = 0, recent = 0, delayed = 0;
    reg [15:0] budget = 0;
    reg [2:0] saved_pin = 0;
    reg saved_level = 0, stopped = 0;
    reg [7:0] saved_target = 0;
    wire waiting = budget != 0;
    wire issue = !waiting && !stopped;
    wire set_op = word[31:24] == 0;
    wire wait_op = word[31:30] == 2'b11 && word[25:24] == 2'b01;
    wire halt_op = word == 32'h80000000;
    wire [8:0] forward = {1'b0, addr} + 9'd1 + {4'b0, word[28:24]};
    wire skip_op = word[31:29] == 3'b011 && word[28:24] != 0 &&
                   word[23:0] == 0 && !forward[8];
    wire [7:0] mask = word[23:16];
    wire testing = waiting || (issue && wait_op);
    wire [2:0] tested = waiting ? saved_pin : word[29:27];
    wire wanted = waiting ? saved_level : word[26];
    wire [7:0] miss = waiting ? saved_target : word[23:16];
    wire [15:0] after_test = waiting ? budget-16'd1 : word[15:0];
    wire equal = delayed[tested] == wanted;
`ifdef BAD_DEADLINE
    // Falsification. Pretend a matching last sample arrived too late.
    wire accept = equal && !(waiting && after_test == 0);
`else
    wire accept = equal;
`endif
    wire [7:0] next_addr =
        testing ? (accept ? addr+8'd1 : after_test == 0 ? miss : addr) :
        issue && skip_op ? forward[7:0] :
        issue && set_op ? addr+8'd1 : addr;

    always @(posedge clk) begin
        started <= 1;
        if (started) begin
            if (issue) assume (set_op || wait_op || halt_op || skip_op);
            assert (sampled == delayed);
            assert (pc == addr && prefetch == next_addr);
            assert (value == data && oe == enables);
            assert (state == (stopped ? 2'd2 : waiting ? 2'd1 : 2'd0));
            assert (input_wait == waiting && left == budget);
            assert (!looping && !shifting && !phase && !prepared && !write && period == 0);
            if (waiting) begin
                assert (!stopped && jump && !skip);
                assert (pin == saved_pin && level == saved_level && failure == saved_target);
            end

            recent <= (external_pins & ~enables) | (data & enables);
            delayed <= recent;
            addr <= next_addr;
            if (issue && set_op) begin
                data <= (data & ~mask) | (word[7:0] & mask);
                enables <= (enables & ~mask) | (word[15:8] & mask);
            end
            if (issue && halt_op) stopped <= 1;
            if (testing) begin
                budget <= accept ? 16'd0 : after_test;
                saved_pin <= tested;
                saved_level <= wanted;
                saved_target <= miss;
            end
        end
    end

`ifdef WITNESSES
    // Short reachability checks. The maximum wait cover reaches entry
    // only. The inductive countdown rule applies at every remaining value.
    reg just_expired = 0, just_matched = 0, entered_halt = 0;
    reg [1:0] path = 0;
    always @(posedge clk) if (started) begin
        just_expired <= waiting && !equal && after_test == 0;
        just_matched <= testing && equal;
        entered_halt <= just_matched && issue && halt_op;
        cover (waiting && budget == 16'hffff);
        cover (waiting && equal && budget == 1 && miss != addr+8'd1);
        cover (just_expired && issue && wait_op && tested == saved_pin &&
               wanted == saved_level && equal);
        cover (entered_halt && stopped && state == 2);

        // SET bit 2, skip forward, miss a one-tick STOP, then read
        // the new high level from that driven pin at the first carry test.
        if (issue && set_op && mask[2] && word[10] && word[2] && !data[2])
            path <= 1;
        else if (path == 1 && issue && skip_op)
            path <= 2;
        else if (path == 2 && issue && wait_op && tested == 1 && wanted &&
                 !equal && after_test == 0)
            path <= 3;
        else
            path <= 0;
        cover (path == 3 && issue && wait_op && tested == 2 && wanted &&
               sampled[2] && oe[2] && value[2]);
    end
`endif
endmodule
`default_nettype wire
