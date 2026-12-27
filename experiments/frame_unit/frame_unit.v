/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// Prototype. A configurable serial frame unit beside the timing engine.
// It owns line coding, clock recovery, bit stuffing and CRC. The program
// decides what every frame means. See docs/specs/frame-unit.md.
module frame_unit (
    input wire clk, input wire rst_n, input wire ena, input wire run,
    // Configuration chain: 18 bytes, first byte written ends at the top.
    input wire cfg_write, input wire [7:0] cfg_data, output wire [7:0] cfg_top,
    // Synchronized line inputs {rx1, rx0}
    input wire [1:0] line_same, input wire [1:0] line_split,
    // The same two receive pins half a clock earlier {split, same}
    input wire [1:0] line_half,
    output reg [1:0] line_out, output reg line_drive,
    // Program side
    input wire op, input wire [26:0] op_word,
    output wire [15:0] events, output reg [23:0] head,
    // Host side
    input wire host_push, input wire host_last, input wire [7:0] host_byte,
    input wire host_pop, input wire host_flush, input wire host_set, input wire host_clear,
    input wire host_set2, input wire host_clear2,
    output wire [9:0] rx_front, output wire [4:0] rx_count, output wire [4:0] tx_count
);
    reg [143:0] cfg;
    assign cfg_top = cfg[143:136];
    always @(posedge clk)
        if (!rst_n) cfg <= 144'd0;
        else if (ena && cfg_write) cfg <= {cfg[135:0], cfg_data};

    wire [7:0]  half      = cfg[143:136];
    wire        manchester = cfg[128];
    wire        stuff      = cfg[129];
    wire        split_pins = cfg[130];
    wire        idle_level = cfg[131];
    wire        crc_skip   = cfg[132];
    wire        tx_hold    = cfg[133];
    wire        rx_stream  = cfg[134];
    wire [7:0]  preamble   = cfg[127:120];
    wire [7:0]  sync       = cfg[119:112];
    wire [2:0]  pre_count  = cfg[106:104];
    wire [4:0]  last_a     = cfg[100:96];   // CRC width minus one
    wire [3:0]  last_b     = cfg[111:108];
    wire [31:0] poly_a     = cfg[95:64];
    wire [31:0] good_a     = cfg[63:32];
    wire [15:0] poly_b     = cfg[31:16];
    wire [15:0] good_b     = cfg[15:0];

    function automatic [31:0] step_a(input [31:0] c, input b, input [31:0] p);
        step_a = {1'b0, c[31:1]} ^ ((c[0] ^ b) ? p : 32'd0);
    endfunction
    function automatic [15:0] step_b(input [15:0] c, input b, input [15:0] p);
        step_b = {1'b0, c[15:1]} ^ ((c[0] ^ b) ? p : 16'd0);
    endfunction
    // All-ones initial value for the configured width
    wire [31:0] init_a = 32'hffffffff >> (5'd31 - last_a);
    wire [15:0] init_b = 16'hffff >> (4'd15 - last_b);

    // ---------------------------------------------------------------- op
    wire op_send     = op && op_word[26];
    wire op_header   = op_word[25];
    wire op_payload  = op_word[24];
    wire [1:0] op_crc = op_word[23:22];
    // Contradictory pairs are safe: drop beats keep, and forget beats resend.
    wire op_rx_commit = op && op_word[21] && !op_word[20];
    wire op_rx_drop   = op && op_word[20];
    wire op_tx_commit = op && op_word[19];
    wire op_tx_rewind = op && op_word[18] && !op_word[19] && tx_hold;
    wire op_rx_ack    = op && op_word[17];
    wire op_host_clear = op && op_word[16];

    reg [3:0] flags;
    reg host_flag, host_flag2;
    always @(posedge clk)
        if (!rst_n || !run) begin
            flags <= 4'd0;
            host_flag <= 1'b0;
            host_flag2 <= 1'b0;
        end else if (ena) begin
            if (host_set2) host_flag2 <= 1'b1;
            else if (host_clear2) host_flag2 <= 1'b0;
            if (op) flags <= (flags | op_word[15:12]) & ~op_word[11:8]
                             | (~flags & op_word[15:12] & op_word[11:8]);
            if (host_set) host_flag <= 1'b1;
            else if (host_clear || op_host_clear) host_flag <= 1'b0;
        end

    // ----------------------------------------------------------- tx queue
    reg [8:0] tx_mem [0:15];
    reg [4:0] tx_wr, tx_rd, tx_base;
    // Complete frames held, and how many of them were sent but not yet forgotten
    reg [4:0] tx_frames, tx_sent;
    wire tx_full = (tx_wr - tx_base) == 5'd16;
    wire tx_none = tx_wr == tx_rd;
    wire [8:0] tx_front = tx_mem[tx_rd[3:0]];
    wire tx_take;
    wire tx_push = host_push && !tx_full;
    wire tx_took_last = tx_take && tx_front[8];
    wire [4:0] tx_retired = !tx_hold ? {4'd0, tx_took_last} : op_tx_commit ? tx_sent : 5'd0;
    assign tx_count = tx_wr - tx_base;
    always @(posedge clk) begin
        if (tx_push && ena) tx_mem[tx_wr[3:0]] <= {host_last, host_byte};
        if (!rst_n || !run || (ena && host_flush)) begin
            tx_wr <= 5'd0; tx_rd <= 5'd0; tx_base <= 5'd0;
            tx_frames <= 5'd0; tx_sent <= 5'd0;
        end else if (ena) begin
            if (tx_push) tx_wr <= tx_wr + 5'd1;
            if (op_tx_rewind) tx_rd <= tx_base;
            else if (tx_take) tx_rd <= tx_rd + 5'd1;
            if (tx_hold) begin
                if (op_tx_commit) tx_base <= tx_rd;
            end else if (tx_take) tx_base <= tx_rd + 5'd1;
            tx_frames <= tx_frames + {4'd0, tx_push && host_last} - tx_retired;
            if (tx_hold)
                tx_sent <= op_tx_rewind ? 5'd0 :
                           (op_tx_commit ? 5'd0 : tx_sent) + {4'd0, tx_took_last};
        end
    end

    // ------------------------------------------------------- transmitter
    localparam [2:0] TIdle = 3'd0, TPre = 3'd1, TSync = 3'd2, THead = 3'd3,
                     TPay = 3'd4, TCrc = 3'd5, TEnd = 3'd6;
    reg [2:0] tstate;
    reg [7:0] tcnt;
    reg second_half;
    reg [7:0] tshift, thead;
    reg [4:0] tbit;
    reg [2:0] tpre, tones, tend;
    reg tlast, has_head, has_pay;
    reg [1:0] crc_sel;
    reg [31:0] tcrc_a;
    reg [15:0] tcrc_b;
    reg level, cur_bit, tx_under;
    wire tx_busy = tstate != TIdle;
    wire half_end = tcnt == half - 8'd1;
    wire bit_edge = tx_busy && half_end && second_half;
    wire stuff_now = stuff && (tones == 3'd6);
    wire crc_bit = (crc_sel == 2'd1) ? ~tcrc_a[0] : ~tcrc_b[0];
    wire next_bit = stuff_now ? 1'b0 : (tstate == TCrc) ? crc_bit : tshift[0];
    wire byte_state = (tstate == TPre) || (tstate == TSync) || (tstate == THead) || (tstate == TPay);
    wire byte_done = byte_state && (tbit[2:0] == 3'd7);
    wire crc_done = tbit == ((crc_sel == 2'd1) ? last_a : {1'b0, last_b});
    wire emit = bit_edge && (tstate != TEnd);
    wire advance = emit && !stuff_now;
    wire want_pay = advance && byte_done &&
        (((tstate == TSync) && !has_head && has_pay) || ((tstate == THead) && has_pay) ||
         ((tstate == TPay) && !tlast));
    // Emptying the queue during a send ends that frame as an underrun, so bytes
    // queued afterwards never join it.
    reg tx_cut;
    wire tx_stop = tx_none || tx_cut;
    assign tx_take = want_pay && !tx_stop;
    // After the last body byte: CRC or the end sequence
    wire body_done = advance && byte_done &&
        (((tstate == TSync) && !has_head && !has_pay) || ((tstate == THead) && !has_pay) ||
         ((tstate == TPay) && tlast));
    wire tx_covered = (tstate == TPay) || ((tstate == THead) && !crc_skip);

    always @(posedge clk) begin
        if (!rst_n || !run) begin
            tstate <= TIdle; tcnt <= 8'd0; second_half <= 1'b0; tshift <= 8'd0;
            thead <= 8'd0; tbit <= 5'd0; tpre <= 3'd0; tones <= 3'd0; tend <= 3'd0;
            tlast <= 1'b0; has_head <= 1'b0; has_pay <= 1'b0; crc_sel <= 2'd0;
            tcrc_a <= 32'd0; tcrc_b <= 16'd0; level <= 1'b0; tx_under <= 1'b0;
            cur_bit <= 1'b0; line_out <= 2'b00; line_drive <= 1'b0; tx_cut <= 1'b0;
        end else if (ena) begin
            tx_cut <= tx_busy && (tx_cut || host_flush);
            if (!tx_busy) begin
                line_drive <= 1'b0;
                if (op_send) begin
                    // The first bit appears after one lead-in cell at idle level.
                    tstate <= (pre_count != 3'd0) ? TPre : TSync;
                    tshift <= (pre_count != 3'd0) ? preamble : sync;
                    tpre <= pre_count;
                    thead <= op_word[7:0]; has_head <= op_header; has_pay <= op_payload;
                    crc_sel <= op_crc; tcrc_a <= init_a; tcrc_b <= init_b;
                    tbit <= 5'd0; tones <= 3'd0; tend <= 3'd0; tlast <= 1'b0;
                    tx_under <= 1'b0; level <= idle_level;
                    tcnt <= half - 8'd2; second_half <= 1'b1;
                end
            end else begin
                tcnt <= half_end ? 8'd0 : tcnt + 8'd1;
                if (half_end) second_half <= !second_half;
                if (half_end && !second_half && manchester && line_drive && (tstate != TEnd || tend == 3'd0)) begin
                    line_out <= {!cur_bit, cur_bit};   // mid-cell transition
                end
                if (emit) begin
                    line_drive <= 1'b1;
                    cur_bit <= next_bit;
                    tones <= next_bit ? tones + 3'd1 : 3'd0;
                    if (!stuff) tones <= 3'd0;
                    if (manchester) line_out <= {next_bit, !next_bit};
                    else begin
                        level <= level ^ !next_bit;
                        line_out <= {!(level ^ !next_bit), level ^ !next_bit};
                    end
                end
                if (advance) begin
                    tshift <= {1'b0, tshift[7:1]};
                    tbit <= (byte_done || (tstate == TCrc && crc_done)) ? 5'd0 : tbit + 5'd1;
                    if (tstate == TCrc) begin
                        tcrc_a <= {1'b0, tcrc_a[31:1]};
                        tcrc_b <= {1'b0, tcrc_b[15:1]};
                        if (crc_done) tstate <= TEnd;
                    end else if (tx_covered) begin
                        tcrc_a <= step_a(tcrc_a, tshift[0], poly_a);
                        tcrc_b <= step_b(tcrc_b, tshift[0], poly_b);
                    end
                    if (byte_done) begin
                        if (tstate == TPre) begin
                            tpre <= tpre - 3'd1;
                            if (tpre == 3'd1) begin tstate <= TSync; tshift <= sync; end
                            else tshift <= preamble;
                        end else if ((tstate == TSync) && has_head) begin
                            tstate <= THead; tshift <= thead;
                        end else if (want_pay) begin
                            tstate <= tx_stop ? TEnd : TPay;
                            tx_under <= tx_stop;
                            tshift <= tx_front[7:0]; tlast <= tx_front[8];
                        end else if (body_done)
                            tstate <= (crc_sel == 2'd0) ? TEnd : TCrc;
                    end
                end
                if (bit_edge && (tstate == TEnd)) begin
                    if (stuff_now) begin          // a final stuffed bit precedes the end
                        tones <= 3'd0; level <= !level; line_out <= {level, !level};
                    end else begin
                        tend <= tend + 3'd1;
                        if (manchester) begin
                            line_out <= 2'b01;    // start-of-idle: three cells high
                            if (tend == 3'd3) begin tstate <= TIdle; line_drive <= 1'b0; end
                        end else begin
                            // two cells both low, one cell idle, release
                            line_out <= (tend < 3'd2) ? 2'b00 : {!idle_level, idle_level};
                            if (tend == 3'd3) begin tstate <= TIdle; line_drive <= 1'b0; end
                        end
                    end
                end
            end
        end
    end

    // ---------------------------------------------------------- receiver
    wire [1:0] line_in = split_pins ? line_split : line_same;
    wire muted = tx_busy && !split_pins;
    reg prev, last_level;
    reg [11:0] rcnt;
    reg [7:0] rshift;
    reg [2:0] rbit;
    reg [2:0] rones;
    reg in_frame, rx_done, rx_err, hold_valid;
    reg [7:0] hold;
    reg [1:0] head_n;
    reg rx_first;
    reg [31:0] rcrc_a;
    reg [15:0] rcrc_b;
    wire edge_seen = line_in[0] != prev;
    wire half_in = split_pins ? line_half[1] : line_half[0];
    // The level had already changed half a clock ago, so the edge is that much older.
    wire [11:0] older = (half_in != prev) ? 12'd32 : 12'd0;
    wire [11:0] edge_at = (rcnt[11:5] == 7'd0) ? 12'd0 : rcnt - older;
    wire [11:0] full = {3'b000, half, 1'b0};
    // Manchester runs in 1/64 clocks, for half cells up to 20 clocks. A mid-cell
    // edge counts once 3/4 of a cell has passed. Each edge corrects part of the
    // phase error, an eighth while hunting and a 32nd inside a frame, rounded, so
    // jitter on single edges averages out. Edges are timed to half a clock. Quiet reloads the phase. The count is
    // offset by three clocks because an early edge puts the estimate in the future.
    localparam [11:0] Bias = 12'd192;
    wire [11:0] half_q = {half[5:0], 6'b000000};
    wire [11:0] cell_q = {half_q[10:0], 1'b0};
    wire [11:0] three_quarter = half_q + {1'b0, half_q[11:1]} + Bias;
    wire m_quiet = rcnt >= cell_q + half_q + Bias;
    wire m_bit = manchester && edge_seen && (edge_at >= three_quarter);
    wire signed [12:0] late = $signed({1'b0, edge_at}) - $signed({1'b0, cell_q + Bias});
    wire signed [12:0] keep = late - (in_frame ? ((late + 13'sd16) >>> 5) : ((late + 13'sd4) >>> 3));
    // A very early edge at a long half cell must not wrap below zero.
    wire signed [13:0] m_sum = $signed({2'b00, Bias + 12'd64 + older}) + {keep[12], keep};
    wire [11:0] m_next = m_sum[13] ? 12'd0 : m_sum[11:0];
    wire n_sample = !manchester && !edge_seen && (rcnt == {4'b0000, half} - 12'd1);
    wire both_low = line_in == 2'b00;
    wire n_bit = n_sample && !both_low;
    wire raw = manchester ? line_in[0] : (line_in[0] == last_level);
    wire raw_strobe = (m_bit || n_bit) && !muted;
    wire drop_bit = stuff && in_frame && (rones == 3'd6);
    wire bit_strobe = raw_strobe && !drop_bit;
    wire [7:0] rnext = {raw, rshift[7:1]};
    wire sync_hit = bit_strobe && !in_frame && (rnext == sync);
    wire ended = in_frame && !muted &&
                 (manchester ? (m_quiet && !m_bit) : (n_sample && both_low));
    wire byte_in = bit_strobe && in_frame && (rbit == 3'd7);
    wire rx_covered = !(crc_skip && rx_first);

    // The CRC result is held from the last whole byte, so extra bits before the
    // end of a packet do not disturb it. Hubs and repeaters may add such bits.
    reg byte_was, good_a_held, good_b_held;
    wire odd_bits = !manchester && (rbit != 3'd0) && !((rbit == 3'd1) && rshift[7]);

    // {bad, last, byte}. The sixteenth place is kept for the end of a frame, so
    // an overflow never joins two frames. After a loss only the end is stored,
    // and CRC A reads bad. CRC B stays, so short tokens work with a full queue.
    reg [9:0] rx_mem [0:15];
    reg [4:0] rx_wr, rx_ok, rx_rd;
    reg rx_lost;
    wire [4:0] rx_used = rx_wr - rx_rd;
    wire rx_offer = hold_valid && (byte_in || ended);
    wire rx_full = ended ? (rx_used == 5'd16) : (rx_lost || (rx_used >= 5'd15));
    wire rx_put = rx_offer && !rx_full;
    wire rx_bad = rx_err || rx_lost || odd_bits || (rx_stream && !good_a_held);
    // Zero when empty, so storage that was never written cannot reach a pin.
    assign rx_front = (rx_ok == rx_rd) ? 10'd0 : rx_mem[rx_rd[3:0]];
    assign rx_count = rx_ok - rx_rd;

    always @(posedge clk) begin
        if (rx_put && ena) rx_mem[rx_wr[3:0]] <= {ended && rx_bad, ended, hold};
        if (!rst_n || !run) begin
            prev <= 1'b0; last_level <= 1'b0; rcnt <= 12'd0; rshift <= 8'hff;
            rbit <= 3'd0; rones <= 3'd7; in_frame <= 1'b0; rx_done <= 1'b0;
            rx_err <= 1'b0; hold_valid <= 1'b0; hold <= 8'd0; head_n <= 2'd0;
            rx_first <= 1'b0; rcrc_a <= 32'd0; rcrc_b <= 16'd0; head <= 24'd0;
            rx_wr <= 5'd0; rx_ok <= 5'd0; rx_rd <= 5'd0; rx_lost <= 1'b0;
            byte_was <= 1'b0; good_a_held <= 1'b0; good_b_held <= 1'b0;
        end else if (ena) begin
            prev <= line_in[0];
            if (manchester)
                rcnt <= m_bit ? (m_quiet ? Bias + 12'd64 + older : m_next) : m_quiet ? rcnt : rcnt + 12'd64;
            else
                rcnt <= edge_seen ? 12'd1 : (rcnt == full - 12'd1) ? 12'd0 : rcnt + 12'd1;
            if (n_sample) last_level <= line_in[0];
            if (raw_strobe) begin
                if (!raw) rones <= 3'd0;
                else if (rones != 3'd7) rones <= rones + 3'd1;
                if (drop_bit && raw && in_frame) rx_err <= 1'b1;
            end
            // An edge that arrives just as the line counts as quiet is still data.
            if (muted || (manchester && m_quiet && !(m_bit && in_frame))) begin
                rshift <= 8'hff; rones <= 3'd7;
            end else if (bit_strobe) rshift <= rnext;
            if (op_rx_ack) rx_done <= 1'b0;
            byte_was <= byte_in;
            if (sync_hit) begin
                good_a_held <= 1'b0; good_b_held <= 1'b0; rx_lost <= 1'b0;
            end else if (byte_was) begin
                good_a_held <= rcrc_a == good_a; good_b_held <= rcrc_b == good_b;
            end
            if (sync_hit) begin
                in_frame <= 1'b1; rx_done <= 1'b0; rx_err <= 1'b0; rbit <= 3'd0;
                hold_valid <= 1'b0; head_n <= 2'd0; rx_first <= 1'b1;
                rcrc_a <= init_a; rcrc_b <= init_b;
            end else if (in_frame && bit_strobe) begin
                rbit <= rbit + 3'd1;
                if (rx_covered) begin
                    rcrc_a <= step_a(rcrc_a, raw, poly_a);
                    rcrc_b <= step_b(rcrc_b, raw, poly_b);
                end
                if (byte_in) begin
                    rx_first <= 1'b0; hold <= rnext; hold_valid <= 1'b1;
                    if (head_n != 2'd3) begin
                        head_n <= head_n + 2'd1;
                        case (head_n)
                            2'd0: head[7:0] <= rnext;
                            2'd1: head[15:8] <= rnext;
                            default: head[23:16] <= rnext;
                        endcase
                    end
                end
            end
            if (ended) begin
                in_frame <= 1'b0; rx_done <= 1'b1; hold_valid <= 1'b0; rshift <= 8'hff;
                if (odd_bits) rx_err <= 1'b1;
            end
            if (rx_offer && rx_full) rx_lost <= 1'b1;
            if (op_rx_drop && !rx_stream) rx_wr <= rx_ok;
            else if (rx_put) begin
                rx_wr <= rx_wr + 5'd1;
                if (rx_stream) rx_ok <= rx_wr + 5'd1;
            end
            if (op_rx_commit && !rx_stream) rx_ok <= rx_wr;
            if (host_pop && (rx_count != 5'd0)) rx_rd <= rx_rd + 5'd1;
        end
    end

    assign events = {flags, host_flag2, tx_under, host_flag, (rx_ok == rx_rd),
                     (tx_count >= 5'd8), (tx_frames != tx_sent), tx_busy, rx_err,
                     good_b_held, good_a_held && !rx_lost, in_frame, rx_done};
endmodule

`default_nettype wire
