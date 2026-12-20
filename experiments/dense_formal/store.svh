/* SPDX-License-Identifier: Apache-2.0 */
// Appended inside the DUT. The observer can inspect but cannot write memory.
(* anyconst *) reg [7:0] f_index;
wire [31:0] f_physical_word;

reg f_started = 1'b0;
reg [7:0] f_count, f_len, f_tag;
reg [4:0] f_bank;
reg [1:0] f_lane;
reg f_ready, f_error, f_present;
reg [31:0] f_word;

wire f_update = ena && load_mode && load_write && !f_error;
wire f_byte = load_mode && !load_bank && !load_length;
wire [7:0] f_number = {f_bank, byte_address[4:2]};
wire [7:0] f_address = f_byte ? f_number : prefetch_pc;
wire f_accept = f_number <= f_count && f_number < 255;
wire f_write = rst_n && f_update && f_byte && f_accept;

// Compute each new logical word from bytes, independently of the RTL mask.
// All uninitialized *logical* words are zero, including after a warm reset.
always @(posedge clk) begin
    if (!f_started) assume (!rst_n);
    f_started <= 1;
    if (!rst_n) begin
        f_count <= 0;
        f_len <= 0;
        f_bank <= 0;
        f_ready <= 0;
        f_error <= 0;
        f_word <= 0;
        f_tag <= 0;
        f_lane <= 0;
        f_present <= 0;
    end else begin
        f_tag <= f_address;
        f_lane <= byte_address[1:0];
        f_present <= !f_write && f_address < f_count;
        if (f_update) begin
            // The public bus asserts both qualifiers for bank selection.
            f_ready <= 0;
            f_bank <= 0;
            f_len <= 0;
            if (load_bank) begin
                if (data_in[7:5] == 0) f_bank <= data_in[4:0];
                else f_error <= 1;
            end else if (load_length) begin
                if (data_in >= 1 && data_in <= f_count) begin
                    f_ready <= 1;
                    f_len <= data_in;
                end else f_error <= 1;
            end else if (f_accept) begin
                f_len <= f_len;
                f_bank <= f_bank;
                if (f_number == f_count) f_count <= f_count + 1;
                if (f_number == f_index) begin
                    case (byte_address[1:0])
                        0: f_word[7:0] <= data_in;
                        1: f_word[15:8] <= data_in;
                        2: f_word[23:16] <= data_in;
                        3: f_word[31:24] <= data_in;
                    endcase
                end
            end else f_error <= 1;
        end
    end
end

always @* begin
    if (!rst_n) assert (!program_write);
    if (f_started) begin
        assert (program_bank == f_bank && program_length == f_len);
        assert (program_ready == f_ready && load_error == f_error);
        assert (initialized_count == f_count && f_len <= f_count);
        if (f_ready) assert (!f_error && f_bank == 0 && f_len != 0);
        if (f_error) assert (!f_ready && f_bank == 0 && f_len == 0);

        assert (memory_address == f_address && program_write == f_write);
        if (program_write) assert (memory_address != 255);
        assert (((f_index < f_count) ? f_physical_word : 32'd0) == f_word);
        if (f_index == 0) assert (word_zero == f_word);

        assert (read_address == f_tag && read_lane == f_lane);
        assert (read_present == f_present);
        if (f_present) assert (f_tag < f_count);
        if (!f_present) assert (read_word == 0);
        if (f_tag == f_index) begin
            assert (read_word == (f_present ? f_word : 32'd0));
            if (!load_length)
                assert (data_out == (f_present ? f_word[8*f_lane +: 8] : 8'd0));
        end
        if (load_length) assert (data_out == f_len);

        assert (instruction_valid == (f_ready && pc < f_len &&
                (pc == 0 || (pc == f_tag && f_present))));
        if (pc == 255) assert (!instruction_valid && instruction == 0);
        if (pc != 0 && (pc != f_tag || !f_present)) assert (instruction == 0);
        if (pc == f_index && (pc == 0 || (f_present && pc == f_tag)))
            assert (instruction == f_word);
    end
end
