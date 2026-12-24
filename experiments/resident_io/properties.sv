// SPDX-License-Identifier: Apache-2.0
// Compare the real engine against independent protocol observers.
// ROM is generated from the assembled words. No loader/SRAM assumption
// enters the pin simulations. Here we assume correct fetch with ena high.
`default_nettype none
module resident_properties(input wire clk, input wire [7:0] pins, input wire [7:0] payload);
    reg started = 1'b0;
    wire [7:0] pc, value, oe;
    wire [1:0] state;
    reg [31:0] instruction;
    `include "image.vh"
`ifdef INDUCTION
    wire [15:0] wait_left, shift_period;
    wire [7:0] failure, remaining, first, last;
    wire [2:0] pin, bits, tx, rx;
    wire input_wait, level, jump, skip, loop, shifting, phase, prepared, msb;
`endif

    m1_engine dut (
        .clk(clk), .rst_n(started), .ena(1'b1), .sampled_inputs(pins),
        .instruction(instruction), .instruction_valid(pc < Length),
        .tx_payload(payload), .tx_payload_alt(8'b0),
`ifdef INDUCTION
        .wait_left(wait_left), .wait_is_input_status(input_wait),
        .wait_pin_status(pin), .wait_level_status(level),
        .wait_timeout_skip_status(skip), .wait_timeout_jump(jump),
        .wait_failure_pc(failure), .loop_active_status(loop),
        .loop_remaining_status(remaining), .loop_start_status(first), .loop_end_status(last),
        .shift_active_status(shifting), .shift_bits_done_status(bits),
        .shift_period_status(shift_period), .shift_msb_first_status(msb),
        .shift_tx_pin_status(tx), .shift_rx_pin_status(rx),
        .phase_active(phase), .phase_prepared(prepared),
`endif
        .pc(pc), .state(state), .gpio_value(value), .gpio_oe(oe)
    );
    always @(posedge clk) begin
        started <= 1'b1;
        if (started) begin
            assert (pc < Length);
            assert (state != 2'b11);
        end
    end

`ifdef DETECTOR
    localparam [3:0] Armed=0, Exposure=1, Gap=2, Ack=3, Pulse=4,
                     Release=5, Drain=6, Confirm=7, Stop=8;
    reg [3:0] mode = Armed;
    reg [2:0] left;
    reg [7:0] expected = 0, strobe;
    reg halted = 0, latched = 0, alarmed = 0;
    always @(posedge clk) if (started) begin
        assert (value == expected && oe == expected);
        assert ((state == 2'b10) == halted);
        cover (latched && alarmed && expected == 16);
        cover (halted);
        expected <= 0;
        case (mode)
            Armed: if (pins[0]) begin mode <= Exposure; left <= 7; end
            Exposure, Pulse: begin
                expected <= mode == Exposure ? 16 : strobe;
                left <= left - 1'b1;
                if (left == 1) mode <= mode == Exposure ? Gap : Release;
            end
            Gap: begin mode <= Ack; left <= 6; end
            Ack: if (pins[1] || left == 1) begin
                mode <= Pulse;
                left <= pins[1] ? 2 : 3;
                strobe <= pins[1] ? 32 : 64;
                if (pins[1]) latched <= 1; else alarmed <= 1;
            end else left <= left - 1'b1;
            Release: mode <= Drain;
            Drain: if (!pins[0]) mode <= Confirm;
            Confirm: mode <= pins[0] ? Stop : Armed;
            Stop: halted <= 1;
        endcase
    end
`elsif SPI
    // The external two-stage synchronizer adds two clocks to each bound.
    reg [3:0] high = 0;
    reg [6:0] stationary = 0;
    reg last_sck;
    always @(posedge clk) if (started) begin
        high <= {high[2:0], pins[2]};
        last_sck <= pins[0];
        if (pins[2]) stationary <= 0;
        else if (pins[0] != last_sck || stationary == 0) stationary <= 1;
        else if (stationary < 93) stationary <= stationary + 1'b1;
        assert ((oe & 8'hc7) == 0 && (value & 8'hc7) == 0);
        if (&high || stationary >= 20) assert (!oe[3]);
        // Includes a missing final deselect. That wait is much longer
        // than the per-bit timeout. Previously completed transactions
        // may already be halted with a DONE marker.
        if (stationary >= 93) assert (state == 2);
        if (state == 2'b10) assert (oe == 48 && (value == 16 || value == 32));
        cover (&high[2:0] && oe[3]);
        cover (stationary == 20 && !oe[3]);
    end
`else
    // Serial receiver at P=16. RX is arbitrary, including glitches and
    // indefinitely long breaks. Counts and decisions are independent of PC.
    localparam [3:0] Idle=0, Start=1, Data=2, StopBit=3, Mark=4, Clear=5,
                     BreakWait=6, Guard=7, Halt=8;
    reg [3:0] ones;
`ifdef PARITY
    localparam [3:0] Symbols=9;
    wire decision = !ones[0];
`else
    localparam [3:0] Symbols=8;
    wire decision = ones >= 5;
`endif
    reg [3:0] mode = Idle;
    reg [3:0] count;
    reg [4:0] left;
    reg [7:0] expected = 0, strobe;
    reg halted = 0;
    always @(posedge clk) if (started) begin
        assert (value == expected && oe == expected);
        assert ((state == 2'b10) == halted);
        cover (expected == 16);
        cover (expected == 32);
        cover (expected == 64);
        expected <= 0;
        case (mode)
            Idle: if (!pins[1]) begin mode <= Start; left <= 8; end
            Start: if (left == 1) begin
                mode <= pins[1] ? Idle : Data;
                left <= 16; ones <= 0; count <= Symbols;
            end else left <= left - 1'b1;
            Data: if (left == 1) begin
                ones <= ones + pins[1]; left <= 16;
                count <= count - 1'b1;
                if (count == 1) mode <= StopBit;
            end else left <= left - 1'b1;
            StopBit: if (left == 1) begin
                strobe <= !pins[1] ? 64 : (decision ? 16 : 32);
                mode <= Mark;
            end else left <= left - 1'b1;
            Mark: begin expected <= strobe; mode <= Clear; end
            Clear: mode <= strobe == 64 ? BreakWait : Guard;
            BreakWait: if (pins[1]) mode <= Guard;
            Guard: mode <= pins[1] ? Idle : Halt;
            Halt: halted <= 1;
        endcase
    end
`endif
`ifdef INDUCTION
    `include "strengthen.svh"
`endif
endmodule
`default_nettype wire
