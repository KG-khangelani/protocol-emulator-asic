// SPDX-License-Identifier: Apache-2.0
// Complete bounded exchange for the Cartesian product TX0 x MOSI x 16 widths.
// The peer generates already synchronized inputs. No instruction or PC steers it.
`default_nettype none
module exchange(input wire clk, input wire extend);
    (* anyconst *) reg [7:0] reply;
    (* anyconst *) reg [7:0] request;
    reg [8:0] ticks = 0;
    reg [4:0] half = 0;
    reg [3:0] age = 0;
    wire [2:0] bit_no = 7 - half[3:1];
    wire selected = ticks >= 2 && half < 17;
    wire [7:0] pins = {5'd0, !selected, half < 16 && request[bit_no], half < 16 && half[0]};
    reg [31:0] instruction;
    wire [7:0] pc, oe, value, data;
    wire [1:0] state;
    wire write;
    `include "image.vh"
    m1_engine dut (
        .clk(clk), .rst_n(ticks != 0), .ena(1'b1), .sampled_inputs(pins),
        .instruction(instruction), .instruction_valid(pc < Length),
        .tx_payload(reply), .tx_payload_alt(8'b0),
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe),
        .shift_result_write(write), .shift_result_data(data)
    );

    always @(posedge clk) begin
        ticks <= ticks + 1'b1;
        if (ticks >= 2) begin
            if (half < 17 && (age == 15 || (half < 16 && age == 14 && !extend))) begin
                age <= 0;
                half <= half + 1'b1;
            end else if (age < 15) age <= age + 1'b1;

            assert (pc < Length && state != 3);
            assert (write == (half == 15 && age == 2));
            if (write) assert (data == request);
            if (half < 16) begin
                assert (state != 2 && value[5:4] == 0);
                if (half[0] || age >= 3) begin
                    assert (oe == 56 && value == {4'd0, reply[bit_no], 3'd0});
                end
            end
            if (half == 16 && age >= 3) assert (oe == 48 && value == 0);
            if (half == 17 && age >= 3) assert (oe == 48 && value == 16 && state == 2);
            if (ticks == 277) assert (half == 17 && age >= 3 && state == 2);
        end
    end
endmodule
`default_nettype wire
