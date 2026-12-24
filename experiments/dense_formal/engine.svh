/* SPDX-License-Identifier: Apache-2.0 */
// Nonzero PCs cannot roll over to zero by arithmetic. An explicit failure
// destination of zero is legitimate. The public top proves the loop premise.
always @* begin
    if (rst_n && ena && pc != 0 && pc != 255 && prefetch_pc == 0 &&
        (!loop_active || loop_start != 0)) begin
        assert ((state == Run && instruction_valid && instruction[31:30] == 2'b11 &&
                 instruction[25:24] == 2'b01 && instruction[23:0] == 0 &&
                 selected_input != instruction[26]) ||
                (state == Waiting && wait_is_input && wait_left == 1 &&
                 latched_input != wait_level && wait_timeout_jump && wait_failure_pc == 0));
    end
end
