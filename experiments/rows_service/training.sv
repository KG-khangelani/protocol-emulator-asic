/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
// Absolute cell positions. Both live bytes are arbitrary and stable.
// The length and framing here do not depend on the assembled image.
module training(input wire clk, input wire [7:0] pins);
    (* anyconst *) reg [7:0] tx0, tx1;
    `include "core.svh"
    reg [7:0] symbol = 0;
    reg [8:0] age = 0;
    reg previous = 0;
    reg halted = 0;
    wire [9:0] a = {1'b1, tx0, 1'b0};
    wire [9:0] b = {1'b1, tx1, 1'b0};
    wire current = symbol == 0 || symbol >= 181 ? 1 :
                   symbol <= 160 ? !symbol[0] :
                   symbol <= 170 ? a[symbol-161] : b[symbol-171];
    wire train = symbol >= 1 && symbol <= 160;
    wire counting = train && !symbol[0];
    wire [7:0] first = symbol == 0 ? 0 : train ? (symbol[0] ? 2 : 4) :
                       symbol < 181 ? 7 + 2*(symbol-161) : 47;
    always @(posedge clk) if (started) begin
        assert (!write && symbol <= 181 && age < 434);
        assert ((state == 2) == halted);
        assert (oe == (symbol == 0 && age == 0 ? 0 : 1));
        assert (value == previous);
        if (symbol == 181) begin
            assert (pc == 47 && age == 0 && value == 1 && state != 1);
            halted <= 1;
        end else begin
            assert (!halted && state != 2);
            if (age == 433) begin
                symbol <= symbol+1;
                age <= 0;
            end else age <= age+1;
        end
        previous <= current;
        if (age == 0) begin
            assert (pc == first && state != 1);
            if (!symbol) assert (previous == 0);
            if (symbol == 181) assert (previous == 1);
        end else begin
            assert (previous == current);
            if (counting && age == 433) assert (pc == 6 && state == 0);
            else begin
                assert (pc == first+1);
                if (age == 1) assert (state == 0);
                else assert (state == 1 && age+left == (counting ? 433 : 434));
            end
        end
        assert (scratch == (train ? ((symbol-1)>>1) : 0));
    end
endmodule
`default_nettype wire
