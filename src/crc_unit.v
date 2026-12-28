/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Module: crc_unit
 * Clock domain: combinational (sampled in caller's single 60 MHz clk domain)
 * Reset contract: stateless combinational logic
 * Invariants:
 *   - 8-bit parallel step (crc_op == 2'b10) equals 8 consecutive 1-bit steps
 *     (crc_op == 2'b01) for every mode 3'b000..3'b110.
 *   - Modes:
 *       3'b000: CRC-8 (SMBus/ATM)      poly 0x07,       init 0x00000000, MSB-first
 *       3'b001: CRC-16-CCITT           poly 0x1021,     init 0x0000FFFF, MSB-first
 *       3'b010: CRC-15/CAN             poly 0x4599,     init 0x00000000, MSB-first
 *       3'b011: CRC-8/MAXIM (1-Wire)   poly 0x8C,       init 0x00000000, LSB-first refl
 *       3'b100: CRC-5/USB              poly 0x14,       init 0x0000001F, LSB-first refl
 *       3'b101: CRC-16/USB             poly 0xA001,     init 0x0000FFFF, LSB-first refl
 *       3'b110: CRC-32/IEEE 802.3      poly 0xEDB88320, init 0xFFFFFFFF, LSB-first refl
 *   - Ops (crc_op):
 *       2'b00: RESET to mode init value
 *       2'b01: FEED 1 bit (`bit_in`)
 *       2'b10: FEED 8 bits (`byte_in`)
 *       2'b11: RESET to 0x00000000
 */

`default_nettype none

module crc_unit (
    input  wire [31:0] crc_state,
    input  wire [2:0]  crc_mode,
    input  wire [1:0]  crc_op,
    input  wire        bit_in,
    input  wire [7:0]  byte_in,
    output reg  [31:0] crc_next
);

    function [31:0] crc_step_bit;
        input [31:0] state;
        input        b;
        input [2:0]  mode;
        reg          fb;
        begin
            case (mode)
                3'b000: begin
                    fb = state[7] ^ b;
                    crc_step_bit = {24'h000000, (fb ? ({state[6:0], 1'b0} ^ 8'h07) : {state[6:0], 1'b0})};
                end
                3'b001: begin
                    fb = state[15] ^ b;
                    crc_step_bit = {16'h0000, (fb ? ({state[14:0], 1'b0} ^ 16'h1021) : {state[14:0], 1'b0})};
                end
                3'b010: begin
                    fb = state[14] ^ b;
                    crc_step_bit = {17'h00000, (fb ? ({state[13:0], 1'b0} ^ 15'h4599) : {state[13:0], 1'b0})};
                end
                3'b011: begin
                    fb = state[0] ^ b;
                    crc_step_bit = {24'h000000, (fb ? ({1'b0, state[7:1]} ^ 8'h8C) : {1'b0, state[7:1]})};
                end
                3'b100: begin
                    fb = state[0] ^ b;
                    crc_step_bit = {27'h0000000, (fb ? ({1'b0, state[4:1]} ^ 5'h14) : {1'b0, state[4:1]})};
                end
                3'b101: begin
                    fb = state[0] ^ b;
                    crc_step_bit = {16'h0000, (fb ? ({1'b0, state[15:1]} ^ 16'hA001) : {1'b0, state[15:1]})};
                end
                3'b110: begin
                    fb = state[0] ^ b;
                    crc_step_bit = fb ? ({1'b0, state[31:1]} ^ 32'hEDB88320) : {1'b0, state[31:1]};
                end
                default: begin
                    fb = state[7] ^ b;
                    crc_step_bit = {24'h000000, (fb ? ({state[6:0], 1'b0} ^ 8'h07) : {state[6:0], 1'b0})};
                end
            endcase
        end
    endfunction

    wire is_reflected = (crc_mode == 3'b011) || (crc_mode == 3'b100) ||
                        (crc_mode == 3'b101) || (crc_mode == 3'b110);

    integer i;
    reg [31:0] tmp;

    always @(*) begin
        tmp      = crc_state;
        crc_next = crc_state;
        case (crc_op)
            2'b00: begin
                case (crc_mode)
                    3'b001:  crc_next = 32'h0000FFFF;
                    3'b100:  crc_next = 32'h0000001F;
                    3'b101:  crc_next = 32'h0000FFFF;
                    3'b110:  crc_next = 32'hFFFFFFFF;
                    default: crc_next = 32'h00000000;
                endcase
            end
            2'b01: begin
                crc_next = crc_step_bit(crc_state, bit_in, crc_mode);
            end
            2'b10: begin
                tmp = crc_state;
                for (i = 0; i < 8; i = i + 1) begin
                    if (is_reflected) begin
                        tmp = crc_step_bit(tmp, byte_in[i], crc_mode);
                    end else begin
                        tmp = crc_step_bit(tmp, byte_in[7 - i], crc_mode);
                    end
                end
                crc_next = tmp;
            end
            default: begin
                crc_next = 32'h00000000;
            end
        endcase
    end

endmodule
