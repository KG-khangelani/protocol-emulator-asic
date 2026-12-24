// SPDX-License-Identifier: Apache-2.0
// Use the E0091 public pin assertions without altering their observer.
always @(posedge clk) if (started) begin
    assert (!loop && !phase && !prepared && shift_period == 0);
    if (state == 1) begin
        assert (instruction[31:30] == 3 && input_wait);
        assert (wait_left > 0 && wait_left <= instruction[15:0]);
        assert (pin == instruction[29:27] && level == instruction[26]);
        assert (jump == instruction[24] && skip == instruction[25]);
        if (jump) assert (failure == instruction[23:16]);
    end
    if (state == 2) assert (pc == 110 || pc == 113);
    assert (shifting == (pc >= 4 && pc <= 94));
    if (shifting) assert (msb && tx == 3 && rx == 1);
    if (pc < 4 || pc > 94) assert (bits == 0);
    if (pc >= 4 && pc <= 16) assert (bits == 1);
    if (pc >= 17 && pc <= 29) assert (bits == 2);
    if (pc >= 30 && pc <= 42) assert (bits == 3);
    if (pc >= 43 && pc <= 55) assert (bits == 4);
    if (pc >= 56 && pc <= 68) assert (bits == 5);
    if (pc >= 69 && pc <= 81) assert (bits == 6);
    if (pc >= 82 && pc <= 94) assert (bits == 7);
    assert (oe[3] == (pc >= 4 && pc <= 107 || pc == 111) || pc == 0 || pc == 112);
    assert (!value[3] || oe[3]);
    if (pc == 110 || pc == 113) assert (oe == 48 && value == (pc == 110 ? 16 : 32));
    if (stationary >= 20 && state != 2) begin
        assert (pc == 108 || pc == 112 || pc == 113);
        if (pc == 108) assert (state == 1 && stationary + wait_left <= 90);
        if (pc == 112) assert (stationary <= 90);
        if (pc == 113) assert (stationary <= 91);
    end
end
