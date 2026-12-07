/* SPDX-License-Identifier: Apache-2.0 */
`timescale 1ns/1ps
`default_nettype none

/* Fast compiled public-pin vector-replay harness for RTL mutation testing.
 * Drives tt_um_khangelani_protocol_emulator strictly through its 8 public
 * Tiny Tapeout pins and verifies 4-state equality (===) on (uo_out, uio_out,
 * uio_oe) against pre-generated tools/od128_sim.py golden vectors.
 */
module tb_vector_replay;
    localparam integer MAX_VECS = 131072;

    reg clk;
    reg rst_n;
    reg ena;
    reg [7:0] ui_in;
    reg [7:0] uio_in;
    wire [7:0] uo_out;
    wire [7:0] uio_out;
    wire [7:0] uio_oe;

    tt_um_khangelani_protocol_emulator dut (
        .ui_in  (ui_in),
        .uo_out (uo_out),
        .uio_in (uio_in),
        .uio_out(uio_out),
        .uio_oe (uio_oe),
        .ena    (ena),
        .clk    (clk),
        .rst_n  (rst_n)
    );

    reg [63:0] vectors [0:MAX_VECS-1];
    reg [1023:0] vec_file;
    integer vec_count;
    integer i;
    integer checked;

    reg [63:0] v;
    reg [7:0] v_case_id;
    reg v_op_comb;
    reg v_rst_n;
    reg v_ena;
    reg v_check_en;
    reg [7:0] v_ui_in;
    reg [7:0] v_uio_in;
    reg [7:0] v_exp_uo;
    reg [7:0] v_exp_uio;
    reg [7:0] v_exp_oe;
    reg [11:0] v_case_edge;

    initial begin
        if (!$value$plusargs("VEC_FILE=%s", vec_file)) begin
            $display("ERROR missing +VEC_FILE");
            $finish;
        end
        if (!$value$plusargs("VEC_COUNT=%d", vec_count)) begin
            $display("ERROR missing +VEC_COUNT");
            $finish;
        end
        if (vec_count <= 0 || vec_count > MAX_VECS) begin
            $display("ERROR invalid vec_count=%0d (max=%0d)", vec_count, MAX_VECS);
            $finish;
        end
        $readmemh(vec_file, vectors, 0, vec_count - 1);

        checked = 0;
        #1;
        clk = 1'b0;
        rst_n = 1'b0;
        ena = 1'b0;
        ui_in = 8'd0;
        uio_in = 8'd0;
        #1;
        for (i = 0; i < vec_count; i = i + 1) begin
            v = vectors[i];
            v_case_id   = v[63:56];
            v_op_comb   = v[55];
            v_rst_n     = v[54];
            v_ena       = v[53];
            v_check_en  = v[52];
            v_ui_in     = v[51:44];
            v_uio_in    = v[43:36];
            v_exp_uo    = v[35:28];
            v_exp_uio   = v[27:20];
            v_exp_oe    = v[19:12];
            v_case_edge = v[11:0];

            if (v_op_comb) begin
                ui_in = v_ui_in;
                #1;
            end else begin
                rst_n  = v_rst_n;
                ena    = v_ena;
                ui_in  = v_ui_in;
                uio_in = v_uio_in;
                #5;
                clk = 1'b1;
                #5;
                clk = 1'b0;
                #1;
            end

            if (v_check_en) begin
                checked = checked + 1;
                if ((uo_out !== v_exp_uo) || (uio_out !== v_exp_uio) || (uio_oe !== v_exp_oe)) begin
                    $display(
                        "MISMATCH vec=%0d case=%0d edge=%0d comb=%0d got=%02x,%02x,%02x exp=%02x,%02x,%02x",
                        i, v_case_id, v_case_edge, v_op_comb,
                        uo_out, uio_out, uio_oe, v_exp_uo, v_exp_uio, v_exp_oe
                    );
                    $finish;
                end
            end
        end

        $display("PASS_VECTOR_REPLAY checked=%0d vectors=%0d", checked, vec_count);
        $finish;
    end
endmodule

`default_nettype wire
