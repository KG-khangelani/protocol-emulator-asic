// SPDX-License-Identifier: Apache-2.0
// Inputs use one unchanged program per transfer mode across all 256 bytes.
`default_nettype none
module transfer;
    reg clk = 0, rst_n = 0, ena = 1;
    reg [7:0] ui = 0, pins = 0;
    wire [7:0] status, driven, oe;
    tt_um_khangelani_protocol_emulator dut(
        .clk(clk), .rst_n(rst_n), .ena(ena), .ui_in(ui), .uio_in(pins),
        .uo_out(status), .uio_out(driven), .uio_oe(oe));
    integer mode, i, lane, trial, passed, faults, samples;
    reg [7:0] value, stale, expected;
    reg [31:0] word;
    reg b2;

    task tick;
        begin #2 clk = 1; #2 clk = 0; #2; end
    endtask
    task write(input [7:0] port, data);
        begin
            ui = port; pins = data; #2;
            if (oe !== 0) $fatal(1, "ownership during write");
            tick;
        end
    endtask
    task expect_register(input [7:0] port, data);
        begin
            ui = port; #2;
            if (status !== data) $fatal(1, "selector %h expected %h got %h", ui, data, status);
        end
    endtask
    function automatic [31:0] instruction(input integer pc, flags);
        reg [7:0] next_pc;
        reg [15:0] low;
        begin
            next_pc = pc == 18 ? 0 : pc+1;
            if (pc == 0) low = 16'h0001; // AT 2
            else if (pc <= 8) low = 16'h1b00 + 36*(pc-1) + (pc == 8 ? 2 : 0); // TAKE
            else if (pc == 9) low = 16'h1b00 + flags; // TAKE or STAGE to bit 0
            else if (pc < 18) low = 16'h1ae0 + 4*(pc-10); // TX0 to pin 7
            else low = 16'h1e00;
            instruction = {next_pc,next_pc,low};
        end
    endfunction

    initial begin
        b2 = $test$plusargs("b2");
        for (mode = 0; mode < 4; mode = mode+1) begin
            rst_n = 0; tick; rst_n = 1;
            for (i = 0; i < 19; i = i+1) begin
                if (i % 8 == 0) write(8'he5, i >> 3);
                word = instruction(i, mode);
                for (lane = 0; lane < 4; lane = lane+1)
                    write(8'hc0 + 4*(i % 8) + lane, word >> (8*lane));
            end
            write(8'he0, 19);
            expect_register(8'h67, b2 ? 8'hb2 : 8'hb1);
            passed = 0; faults = 0; samples = 0;
            for (trial = 0; trial < 256; trial = trial+1) begin
                value = trial;
                stale = ~value;
                write(8'he1, stale); write(8'he4, 8'h96);
                pins = value;
                expect_register(8'h66, 0); tick; tick;
                for (i = 1; i <= 8; i = i+1) begin
                    // The synchronizer delays this reversal until the staging edge.
                    pins = i > 6 ? stale : value;
                    expect_register(8'h66, i); tick;
                end
                expect_register(8'h66, 9);
                expect_register(8'h62, value);
                expect_register(8'h63, 1);
                ena = 0; tick;
                expect_register(8'h61, stale);
                expect_register(8'h62, value);
                expect_register(8'h66, 9);
                if (oe !== 0) $fatal(1, "output enabled before SEND");
                ena = 1; pins = 0; tick;
                expect_register(8'h64, 8'h96);
                expect_register(8'h63, 1);
                if (mode[0] && !b2) begin
                    expect_register(8'h61, stale);
                    expect_register(8'h62, value);
                    expect_register(0, 8'he9);
                    if ({driven,oe} !== 0) $fatal(1, "B1 fault did not release");
                    faults = faults+1;
                end else begin
                    expected = mode[0] ? value : stale;
                    expect_register(8'h61, expected);
                    expect_register(8'h62, value ^ (mode[1] ? 8'd1 : 8'd0));
                    if ({driven,oe} !== 0) $fatal(1, "premature output");
                    for (lane = 0; lane < 8; lane = lane+1) begin
                        expect_register(8'h66, 10+lane); tick;
                        if ({oe,driven} !== {8'h80,expected[lane],7'd0}) $fatal(1, "wrong SEND");
                        samples = samples+1;
                    end
                    expect_register(8'h66, 18); tick;
                    expect_register(0, 8'hb2); // HALTED, ready, PC 18 on either engine
                    passed = passed+1;
                end
            end
            $display("b2=%0d stage=%0d commit=%0d sent=%0d bits=%0d faults=%0d",
                     b2, mode[0], mode[1], passed, samples, faults);
        end
    end
endmodule
`default_nettype wire
