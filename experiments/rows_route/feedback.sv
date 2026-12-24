// SPDX-License-Identifier: Apache-2.0
// One synchronous memory per gate system. Leave the initial contents unknown.
// A read after a write is required before using the output again.
`default_nettype none
module RM_IHPSG13_1P_256x32_c2_bm_bist(
    input wire A_CLK, A_MEN, A_WEN, A_REN, A_DLY,
    input wire [7:0] A_ADDR, input wire [31:0] A_DIN, A_BM, output reg [31:0] A_DOUT,
    input wire A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
    input wire [7:0] A_BIST_ADDR, input wire [31:0] A_BIST_DIN, A_BIST_BM
);
    reg [31:0] mem [0:255];
    always @(posedge A_CLK) begin
        if ({A_BIST_EN, A_REN} !== 2'b01) $fatal(1, "unexpected SRAM mode");
        if (A_MEN) begin
            if (A_WEN) begin
                mem[A_ADDR] <= (mem[A_ADDR] & ~A_BM) | (A_DIN & A_BM);
                A_DOUT <= 32'hxxxxxxxx;
            end else A_DOUT <= mem[A_ADDR];
        end
    end
endmodule

module observed(input wire clk, rst_n, ena, input wire [7:0] ui, pins,
                output wire [7:0] status, addr, oe, output wire [31:0] dout,
                output wire reading, output wire [156:0] state);
    tt_um_khangelani_protocol_emulator dut(
        .clk(clk), .rst_n(rst_n), .ena(ena), .ui_in(ui), .uio_in(pins),
        .uo_out(status), .uio_out(), .uio_oe(oe));
    assign addr = dut.\store.program_memory .A_ADDR;
    assign dout = dut.\store.program_memory .A_DOUT;
    assign reading = dut.\store.program_memory .A_MEN && !dut.\store.program_memory .A_WEN;
    assign state = {/* ALL_Q */ 157'bx};
endmodule

module feedback;
    reg clk = 0, rst_n = 0, ena = 1;
    reg [7:0] ui = 0, x = 0, y = 0;
    wire [7:0] sa, sb, aa, ab, ea, eb;
    wire [31:0] da, db;
    wire ra, rb;
    wire [156:0] qa, qb;
    observed a(clk, rst_n, ena, ui, x, sa, aa, ea, da, ra, qa);
    observed b(clk, rst_n, ena, ui, y, sb, ab, eb, db, rb, qb);
    integer i, step;
    reg same, mirror;
    reg [7:0] origin, target, port, terminal;

    task tick;
        begin #2 clk = 1; #2 clk = 0; #2; end
    endtask
    task write(input [7:0] port, value);
        begin
            ui = port; x = value; y = value; #2;
            if ({ea,eb} !== 16'd0) $fatal(1, "write contention");
            tick;
        end
    endtask
    function automatic [31:0] row(input integer index, input bit watch);
        if (index == 0) row = {origin,origin,16'h0000}; // AT 1
        else if (index == origin) row = {target,target,watch ? 16'h1020 : 16'h0020};
        else if (index == target) row = 32'h00001e00; // HALT
        else row = 32'd0;
    endfunction

    initial begin
        same = $test$plusargs("same");
        mirror = $test$plusargs("mirror");
        origin = mirror ? 254 : 1;
        target = ~origin;
        terminal = {3'b101, target[4:0]};
        tick; rst_n = 1;
        for (i = 0; i < 255; i = i+1) begin
            if (i % 8 == 0) write(8'he5, i >> 3);
            port = 8'hc0 + 4*(i % 8);
            write(port, i == origin ? 8'h20 : 0);
            if (i == 0) begin write(port+2, origin); write(port+3, origin); end
            if (i == origin) begin
                ui = port+1; x = 0; y = same ? 0 : 8'h10; #2;
                if ({ea,eb} !== 16'd0) $fatal(1, "write contention");
                tick;
                write(port+2, target); write(port+3, target);
            end
            if (i == target) write(port+1, 8'h1e);
        end
        for (i = 0; i < 255; i = i+1)
            if (a.dut.\store.program_memory .mem[i] !== row(i, 0) ||
                b.dut.\store.program_memory .mem[i] !== row(i, !same)) $fatal(1, "bad row %0d", i);
        write(8'he0, 255); write(8'he1, 0); write(8'he1, 0);
        ui = 8'h66; x = 0; y = 0; #2;
        if ({sa,sb,aa,ab} !== {16'd0,origin,origin} || {da,db} !== {row(0,0),row(0,0)} ||
            ^qa === 1'bx || qa !== qb) $fatal(1, "first fetch");
        tick;
        if (^qa === 1'bx || qa !== qb || {sa,sb} !== {origin,origin} ||
            {da,db} !== {row(origin,0),row(origin,!same)} ||
            {ra,rb,aa,ab} !== {2'b11,origin,(same ? origin : target)}) $fatal(1, "unmatched starting state");
        $display("same=%0d matched=%0d dout=%08x/%08x address=%02x/%02x", same, qa == qb, da, db, aa, ab);
        ena = 0; #2;
        if ({ra,rb,aa,ab} !== {2'b11,origin,origin}) $fatal(1, "paused feedback");
        tick; ena = 1; #2;
        if (^qa === 1'bx || qa !== qb || {da,db} !== {row(origin,0),row(origin,!same)} ||
            {ra,rb,aa,ab} !== {2'b11,origin,(same ? origin : target)}) $fatal(1, "feedback mismatch");
        for (step = 1; step <= 33; step = step+1) begin
            tick;
            if (sa !== (step == 33 ? target : origin) || sb !== (same ? sa : target) ||
                {ea,eb} !== 16'd0) $fatal(1, "public PC or ownership at %0d", step);
        end
        ui = 0; tick;
        if ({sa,sb,ea,eb} !== {terminal,terminal,16'd0}) $fatal(1, "expected two halts");
        $display("halt=%02x/%02x enabled=33/%0d", sa, sb, same ? 33 : 1);
    end
endmodule
`default_nettype wire
