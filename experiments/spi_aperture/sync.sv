// SPDX-License-Identifier: Apache-2.0
// Establish the delay between the public fixture and the engine observer.
`default_nettype none
module sync(input wire clk, input wire [7:0] raw);
    reg live = 0, second = 0, ready = 0;
    wire [7:0] sampled;
    m1_input_sync dut(.clk(clk), .rst_n(live), .async_in(raw), .sampled_in(sampled));
    always @(posedge clk) begin
        live <= 1;
        second <= live;
        ready <= second;
        if (ready) assert (sampled == $past(raw, 2));
    end
endmodule
`default_nettype wire
