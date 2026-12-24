/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
module stationary(input wire clk, input wire [7:0] pins, tx0, tx1);
    `include "core.svh"
    reg [3:0] veto = 0;
    reg [4:0] count = 0;
    reg sck;
    always @(posedge clk) if (started) begin
        veto <= {veto[2:0],pins[2]};
        sck <= pins[0];
        if (pins[2]) count <= 0;
        else if (!count || pins[0] != sck) count <= 1;
        else if (count < 20) count <= count+1;
        assert (!(|(oe & 8'hc7)));
        if (&veto) assert (!oe[3]);
        if (count >= `DROP) assert (!oe[3]);
        if (count >= `STOP) assert (state == 2);
        if (state == 2) assert (oe == 48 && (value == 16 || value == 32));
        cover (&veto[2:0] && oe[3]);
        cover (count == 17 && oe[3] && !sck);
        cover (count == 17 && oe[3] && sck);
        cover (count == 19 && state == 2 && value == 32);
`ifdef INDUCTION
        // Only the select wait is longer than fourteen clocks.
        if (state == 1) begin
            assert (instruction[12:11] != 3);
            if (pc == 2) assert (left < 80);
            else if (pc == 61) assert (left < 14);
            else assert (instruction[12:11] == 2 && left <= instruction[3:0]);
        end
        if (state == 2) assert (pc == 63 || pc == 66);
        if (pc <= 3 || pc == 61 || pc == 62) assert (!oe[3]);
        if (pc == 63 || pc == 66) assert (oe == 48 && value == (pc == 63 ? 16 : 32));
`endif
    end
endmodule
`default_nettype wire
