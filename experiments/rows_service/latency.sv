/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none
// No ROM. Two copies may start in any states. If the states match,
// changing this clock's synchronized input cannot change the pin update.
module latency(input wire clk, rst_n, ena, valid, input wire [31:0] word,
               input wire [7:0] pins_a, pins_b, tx0, tx1);
    wire [7:0] p, q, a, b, x, y, r, s;
    wire [1:0] sa, sb;
    wire [15:0] ta, tb;
    wire [7:0] next_a, next_b;
    m1_engine first (
        .clk(clk), .rst_n(rst_n), .ena(ena), .instruction(word), .instruction_valid(valid),
        .sampled_inputs(pins_a), .tx_payload(tx0), .tx_payload_alt(tx1),
        .pc(p), .state(sa), .wait_left(ta), .gpio_value(a), .gpio_oe(x),
        .scratch(r), .prefetch_pc(next_a)
    );
    m1_engine second (
        .clk(clk), .rst_n(rst_n), .ena(ena), .instruction(word), .instruction_valid(valid),
        .sampled_inputs(pins_b), .tx_payload(tx0), .tx_payload_alt(tx1),
        .pc(q), .state(sb), .wait_left(tb), .gpio_value(b), .gpio_oe(y),
        .scratch(s), .prefetch_pc(next_b)
    );
    wire equal = {p,sa,ta,a,x,r} == {q,sb,tb,b,y,s};
    reg past = 0;
    always @(posedge clk) begin
        past <= 1;
        if (past) begin
            if ($past(equal)) assert ({a,x} == {b,y});
            if (sa == 2) assert ({a,x} == $past({a,x}));
            if (sb == 2) assert ({b,y} == $past({b,y}));
        end
        cover (equal && x[3] && (pins_a ^ pins_b) == 1 && next_a != next_b &&
               !pins_a[2] && sa == 1 && ta == 1);
    end
endmodule
`default_nettype wire
