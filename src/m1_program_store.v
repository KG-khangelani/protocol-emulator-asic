/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Experimental A1/A2. The initialized set is exactly [0, initialized_count).
module m1_program_store (
    input wire clk, input wire rst_n, input wire ena,
    input wire load_mode, input wire load_write, input wire load_length,
    input wire load_bank, input wire [4:0] byte_address,
    input wire [7:0] data_in, input wire [7:0] pc,
    input wire [7:0] prefetch_pc,
    output reg [7:0] data_out, output reg [7:0] program_length,
    output reg program_ready, output reg [4:0] program_bank,
    output reg [7:0] initialized_count, output reg load_error,
    output reg [31:0] instruction, output wire instruction_valid
);
    reg [31:0] word_zero;
    reg [7:0] read_address;
    reg [1:0] read_lane;
    reg read_present;

    wire program_access = load_mode && !load_length && !load_bank;
    wire [7:0] load_address = {program_bank, byte_address[4:2]};
    wire [7:0] memory_address = program_access ?
        load_address : prefetch_pc;
    wire present = memory_address < initialized_count;
    wire load_present = load_address < initialized_count;
    wire append = (load_address == initialized_count) && (load_address != 8'hff);
    wire write_request = ena && load_mode && load_write && (!load_error || load_bank);
    wire program_write = rst_n && write_request && program_access && (load_present || append);
    wire [4:0] byte_shift = {byte_address[1:0], 3'b000};
    wire [31:0] byte_mask = 32'h000000ff << byte_shift;
    wire [31:0] write_mask = load_present ? byte_mask : 32'hffffffff;
    wire [31:0] write_data = {24'd0, data_in} << byte_shift;
    wire [31:0] memory_data;
    wire [31:0] read_word = read_present ? memory_data : 32'd0;
    wire length_valid = (data_in != 8'd0) && (data_in <= initialized_count);
    wire reject = load_bank ? (data_in >= 8'd32) :
                  load_length ? !length_valid : !(load_present || append);

    RM_IHPSG13_1P_256x32_c2_bm_bist program_memory (
        .A_CLK(clk), .A_MEN(rst_n), .A_WEN(program_write), .A_REN(1'b1),
        .A_ADDR(memory_address), .A_DIN(write_data), .A_BM(write_mask),
        .A_DLY(1'b1), .A_DOUT(memory_data),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
        .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(8'd0),
        .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0)
    );

    always @(posedge clk) begin
        if (!rst_n) begin
            initialized_count <= 8'd0;
            load_error <= 1'b0;
            word_zero <= 32'd0;
            program_length <= 8'd0;
            program_ready <= 1'b0;
            program_bank <= 5'd0;
            read_address <= 8'd0;
            read_lane <= 2'd0;
            read_present <= 1'b0;
        end else begin
            // A write is never an instruction fetch or a public read.
            read_address <= memory_address;
            read_lane <= byte_address[1:0];
            read_present <= present && !program_write;
            if (program_write) begin
                if (append)
                    initialized_count <= initialized_count + 8'd1;
                if (load_address == 8'd0)
                    word_zero[byte_shift +: 8] <= data_in;
            end
            if (write_request) begin
                if (reject) begin
                    load_error <= 1'b1;
                    program_bank <= 5'd0;
                    program_length <= 8'd0;
                    program_ready <= 1'b0;
                end else if (load_bank) begin
                    program_bank <= data_in[4:0];
                    load_error <= 1'b0;
                    program_length <= 8'd0;
                    program_ready <= 1'b0;
                end else if (load_length) begin
                    program_bank <= 5'd0;
                    program_length <= data_in;
                    program_ready <= 1'b1;
                end else
                    program_ready <= 1'b0;
            end
        end
    end

    // verilog_lint: waive always-comb
    always @(*) begin
        case (read_lane)
            2'd0: data_out = read_word[7:0];
            2'd1: data_out = read_word[15:8];
            2'd2: data_out = read_word[23:16];
            2'd3: data_out = read_word[31:24];
            default: data_out = 8'd0;
        endcase
        if (load_length)
            data_out = program_length;
        instruction = 32'd0;
        if (pc == 8'd0)
            instruction = word_zero;
        else if ((read_address == pc) && read_present)
            instruction = memory_data;
    end
    assign instruction_valid = program_ready && (pc < program_length) &&
        ((pc == 8'd0) || ((read_address == pc) && read_present));
endmodule

`default_nettype wire
