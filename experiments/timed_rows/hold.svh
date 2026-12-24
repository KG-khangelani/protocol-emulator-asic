/* SPDX-License-Identifier: Apache-2.0 */
// No saved instruction. Check the actual SRAM fetch throughout every wait.
always @(posedge clk) begin
    if (f_started) begin
        assert ((state == 1) == (wait_left != 0));
        if (state == 1) begin
            assert (instruction[12:11] != 3);
            if (instruction[12:11] == 0) assert (!instruction[10]);
            assert (instruction == $past(instruction));
            assert (pc == $past(pc));
            if ($past(state == 1 && ena)) assert (wait_left == $past(wait_left)-1);
        end
        assert (!(|(gpio_value & ~gpio_oe)));
        if (state == 3) assert (gpio_oe == 0);
        if (!$past(engine_rst_n)) assert (scratch == 0);
        if ($past(engine_rst_n && (!ena || state[1]))) begin
            assert ({scratch,gpio_value,gpio_oe,state,pc,wait_left} ==
                    $past({scratch,gpio_value,gpio_oe,state,pc,wait_left}));
        end
        if (engine_rst_n && state == 1 && ena && wait_left == 1)
            assert (prefetch_pc == instruction[31:24] || prefetch_pc == instruction[23:16]);
        if ($past(engine_rst_n && state == 1 && ena && wait_left == 1)) assert (state == 0);
    end
end
