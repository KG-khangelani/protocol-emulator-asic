/* SPDX-License-Identifier: Apache-2.0 */
`default_nettype none

// B1. The SRAM row is stable throughout a wait. Only the time left
// and the row index survive. Branch destinations are never latched.
module m1_engine (
    input wire clk, input wire rst_n, input wire ena,
    input wire [31:0] instruction, input wire instruction_valid,
    input wire [7:0] sampled_inputs,
    input wire [7:0] tx_payload, input wire [7:0] tx_payload_alt,
    output reg [7:0] pc, output reg [7:0] prefetch_pc,
    output reg [1:0] state, output reg [15:0] wait_left,
    output reg [7:0] gpio_value, output reg [7:0] gpio_oe,
    output reg [7:0] scratch,
    output wire shift_result_write, output wire [7:0] shift_result_data
);
    localparam [1:0] Run = 2'd0, Waiting = 2'd1, Halted = 2'd2, Faulted = 2'd3;
    localparam [1:0] At = 2'd0, Until = 2'd1, Watch = 2'd2, Act = 2'd3;
    localparam [2:0] Mark = 3'd0, Pin = 3'd1, Send = 3'd2, Take = 3'd3,
                     Repeat = 3'd4, Literal = 3'd5, Halt = 3'd6, Port = 3'd7;

    wire [1:0] rule = instruction[12:11];
    wire [2:0] action = instruction[10:8];
    wire [7:0] operand = instruction[7:0];
    wire a = sampled_inputs[instruction[15:13]];
    wire b = sampled_inputs[instruction[9:7]];
    wire a_hit = a == instruction[6];
    wire veto = b == instruction[5];
    wire dwell = instruction[10];
    wire hit = a == instruction[10];

    // Extra edges after the current one. The scaled encodings append
    // low ones, so even 65,536 clocks require only 16 remaining bits.
    wire [15:0] long_extra = instruction[9] ? {instruction[8:0], 7'h7f} :
                                               {7'd0, instruction[8:0]};
    wire [15:0] short_extra = instruction[4] ? {9'd0, instruction[3:0], 3'b111} :
                                                {12'd0, instruction[3:0]};
    wire [15:0] extra = state == Waiting ? wait_left - 16'd1 :
                        rule == Watch ? short_extra : long_extra;
    wire last = extra == 16'd0;
    wire bad_action = (action == Pin && (operand[4:2] != 3'd0 || operand[1:0] == 2'd3)) ||
                      (action == Take && operand[0]) || (action == Halt && operand != 8'd0) ||
                      (action == Port && instruction[15:13] != 3'd0);
    wire fault = !instruction_valid || (rule == At && instruction[10]) || (rule == Act && bad_action);
    wire repeat_done = scratch == operand;
    wire taking = rst_n && ena && !state[1] && !fault && rule == Act && action == Take;
    wire [2:0] lane = operand[4:2];
    wire [2:0] io_pin = operand[7:5];
    wire [7:0] tx = operand[1] ? tx_payload_alt : tx_payload;
    wire [7:0] bit_mask = 8'd1 << lane;
    wire [7:0] pin_mask = 8'd1 << io_pin;
    wire drive = !(operand[0] && tx[lane]);
    wire high = tx[lane] && !operand[0];
    assign shift_result_write = taking && operand[1];
    assign shift_result_data = (scratch & ~bit_mask) | (sampled_inputs[io_pin] ? bit_mask : 8'd0);

    reg finish, truth;
    // verilog_lint: waive always-comb
    always @(*) begin
        case (rule)
            At: begin
                finish = last;
                truth = a;
            end
            Until: begin
                finish = hit || last;
                truth = hit;
            end
            Watch: begin
                finish = veto || last || (dwell ? !a_hit : a_hit);
                truth = a_hit && !veto;
            end
            default: begin
                finish = 1'b1;
                truth = action == Repeat ? repeat_done : (action == Port || a);
            end
        endcase
    end

    reg [1:0] next_state;
    reg [15:0] next_left;
    reg [7:0] next_value, next_oe, next_scratch;
    // verilog_lint: waive always-comb
    always @(*) begin
        prefetch_pc = pc;
        next_state = state;
        next_left = wait_left;
        next_value = gpio_value;
        next_oe = gpio_oe;
        next_scratch = scratch;
        if (!rst_n) begin
            prefetch_pc = 8'd0;
            next_state = Run;
            next_left = 16'd0;
            next_value = 8'd0;
            next_oe = 8'd0;
            next_scratch = 8'd0;
        end else if (ena && !state[1]) begin
            if (fault) begin
                next_state = Faulted;
                next_left = 16'd0;
                next_value = 8'd0;
                next_oe = 8'd0;
            end else if (rule == Act && action == Halt) begin
                next_state = Halted;
                next_left = 16'd0;
            end else if (!finish) begin
                next_state = Waiting;
                next_left = extra;
            end else begin
                next_state = Run;
                next_left = 16'd0;
                prefetch_pc = truth ? instruction[31:24] : instruction[23:16];
                if (rule == Act) begin
                    case (action)
                        Mark: begin
                            next_value = operand;
                            next_oe = operand;
                        end
                        Pin: begin
                            next_value = (gpio_value & ~pin_mask) | (operand[1] ? pin_mask : 8'd0);
                            next_oe = (gpio_oe & ~pin_mask) | (|operand[1:0] ? pin_mask : 8'd0);
                        end
                        Send: begin
                            next_value = (gpio_value & ~pin_mask) | (high ? pin_mask : 8'd0);
                            next_oe = (gpio_oe & ~pin_mask) | (drive ? pin_mask : 8'd0);
                        end
                        Take: next_scratch = shift_result_data;
                        Repeat: next_scratch = repeat_done ? 8'd0 : scratch + 8'd1;
                        Literal: next_scratch = operand;
                        Port: begin
                            next_oe = instruction[23:16];
                            next_value = operand & instruction[23:16];
                        end
                        default: begin end
                    endcase
                end
            end
        end
    end

    always @(posedge clk) begin
        pc <= prefetch_pc;
        state <= next_state;
        wait_left <= next_left;
        gpio_value <= next_value;
        gpio_oe <= next_oe;
        scratch <= next_scratch;
    end
endmodule

`default_nettype wire
