// SPDX-License-Identifier: Apache-2.0
// Monitor only. Instances run with an arbitrary starting state and no host.
assign snapshot = {pc, state, wait_left, gpio_value, gpio_oe, scratch};
assign history_bits = {meta_probe, sampled_inputs};
assign frozen = {tx_payload, tx_payload_alt, program_length, initialized_count, zero_probe, program_ready};
assign receive = {rx_valid, rx_result};
assign row = {instruction_valid, instruction};
assign current_word = pc == 0 ? zero_probe : image_probe;

reg observed = 1'b0;
wire act = instruction[12:11] == 3;
wire [2:0] code = instruction[10:8];
wire writer = act && (code == 0 || code == 1 || code == 2 || code == 7);
always @(posedge clk) begin
    observed <= 1;
    assert (!write_probe);
    if (observed) begin
        assert (frozen == $past(frozen));
        assert (meta_probe == $past(uio_in));
        assert (sampled_inputs == $past(meta_probe));
        assert (pc == $past(prefetch_pc));
        if (program_ready && program_length <= initialized_count) begin
            assert (instruction_valid == (pc < program_length));
            if (pc < program_length) assert (instruction == current_word);
        end
        if (program_ready) begin
            if ($past(state[1])) assert (snapshot == $past(snapshot));
            if ($past(!state[1] && pc >= program_length))
                assert (state == 3 && uio_oe == 0);
            if ($past(!state[1] && act && code == 3 && instruction[0]))
                assert (state == 3 && uio_oe == 0 && receive == $past(receive));
            if ($past(uio_oe[3]) && !uio_oe[3] && state != 3) begin
                assert (state == 0 && wait_left == 0);
                assert ($past(writer && !state[1] && instruction_valid));
                assert (scratch == $past(scratch));
                assert (receive == $past(receive));
                assert (pc == $past(instruction[31:24]) || pc == $past(instruction[23:16]));
            end
        end
    end
end
