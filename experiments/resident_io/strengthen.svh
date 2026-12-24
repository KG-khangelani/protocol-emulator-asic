// SPDX-License-Identifier: Apache-2.0
// Inductive strengthening. These are obligations, never input assumptions.
// The engine's four otherwise private control wires are exposed read-only.
always @(posedge clk) if (started) begin
    assert (shift_period == 0);
    if (state == 1) begin
        assert (wait_left != 0 && wait_left <= instruction[15:0]);
        assert (input_wait == (instruction[31:30] == 2'b11));
        if (input_wait) begin
            assert (pin == instruction[29:27] && level == instruction[26]);
            assert (!skip && jump && failure == instruction[23:16]);
        end else assert (instruction[31:16] == 16'h4000);
    end
    if (state == 2) assert (instruction == 32'h80000000);
`ifdef SPI
    assert (loop == (pc >= 3 && pc <= 26));
    if (loop) begin
        assert (first == 3 && last == 27 && remaining >= 1 && remaining <= 8);
        assert (bits == (pc <= 15 ? 8-remaining : (9-remaining) % 8));
        assert (shifting == ((pc == 3 && remaining != 8) ||
                (pc >= 4 && pc <= 15) || (pc >= 16 && remaining != 1)));
        if (shifting) assert (msb && tx == 3 && rx == 1);
    end else assert (!shifting && bits == 0);
    assert (phase == shifting && prepared == (pc >= 4 && pc <= 15));
    assert (oe[3] == (pc >= 4 && pc <= 27 || pc == 31 || (pc == 3 && remaining < 8))
            || pc == 0 || pc == 32);
    assert (!value[3] || oe[3]);
    if (pc == 30 || pc == 33) assert (oe == 48 && value == (pc == 30 ? 16 : 32));
    if (stationary >= 20 && state != 2) begin
        assert (pc == 28 || pc == 32 || pc == 33);
        if (pc == 28) assert (state == 1 && stationary + wait_left <= 90);
        if (pc == 32) assert (stationary <= 90);
        if (pc == 33) assert (stationary <= 91);
    end
`else
    assert (!loop && !shifting);
    if (halted) assert (state == 2);
`ifdef DETECTOR
    case (pc)
        0: assert (mode == Armed && expected == 0);
        1: assert (mode == Exposure && left == 7 && expected == 0);
        2: assert (mode == Exposure && left == (state == 1 ? wait_left : 6) && expected == 16);
        3: assert (mode == Gap && expected == 16);
        4: assert (mode == Ack && left == (state == 1 ? wait_left : 6) && expected == 0);
        5: assert (mode == Pulse && strobe == 32 && left == 2 && expected == 0);
        6: assert (mode == Pulse && strobe == 32 && left == 1 && expected == 32);
        7: assert (mode == Release && expected == 32);
        8, 14: assert (mode == Drain && expected == 0);
        9, 15: assert (mode == Confirm && expected == 0);
        10, 16: assert (mode == Stop && expected == 0);
        11: assert (mode == Pulse && strobe == 64 && left == 3 && expected == 0);
        12: assert (mode == Pulse && strobe == 64 && left == (state == 1 ? 1 : 2) && expected == 64);
        13: assert (mode == Release && expected == 64);
    endcase
`else
    `include "relations.vh"
`endif
`endif
end
