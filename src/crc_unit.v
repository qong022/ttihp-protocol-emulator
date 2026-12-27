/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Single-cycle combinational programmable CRC engine.
 * Modes (crc_mode):
 *   2'b00: CRC-8 (SMBus/ATM)      poly 0x07,   init 0x0000, MSB-first
 *   2'b01: CRC-16-CCITT           poly 0x1021, init 0xFFFF, MSB-first
 *   2'b10: CRC-15/CAN             poly 0x4599, init 0x0000, MSB-first
 *   2'b11: CRC-8/MAXIM (1-Wire)   poly 0x8C,   init 0x0000, LSB-first reflected
 *
 * Ops (crc_op):
 *   2'b00: RESET to mode init value
 *   2'b01: FEED 1 bit (`bit_in`)
 *   2'b10: FEED 8 bits (`byte_in`)
 *   2'b11: RESET to 0x0000
 */

`default_nettype none

module crc_unit (
    input  wire [15:0] crc_state,
    input  wire [1:0]  crc_mode,
    input  wire [1:0]  crc_op,
    input  wire        bit_in,
    input  wire [7:0]  byte_in,
    output reg  [15:0] crc_next
);

    function [15:0] crc_step_bit;
        input [15:0] state;
        input        b;
        input [1:0]  mode;
        reg          fb;
        begin
            case (mode)
                2'b00: begin
                    fb = state[7] ^ b;
                    crc_step_bit = {8'h00, (fb ? ({state[6:0], 1'b0} ^ 8'h07) : {state[6:0], 1'b0})};
                end
                2'b01: begin
                    fb = state[15] ^ b;
                    crc_step_bit = fb ? ({state[14:0], 1'b0} ^ 16'h1021) : {state[14:0], 1'b0};
                end
                2'b10: begin
                    fb = state[14] ^ b;
                    crc_step_bit = {1'b0, (fb ? ({state[13:0], 1'b0} ^ 15'h4599) : {state[13:0], 1'b0})};
                end
                default: begin
                    fb = state[0] ^ b;
                    crc_step_bit = {8'h00, (fb ? ({1'b0, state[7:1]} ^ 8'h8C) : {1'b0, state[7:1]})};
                end
            endcase
        end
    endfunction

    integer i;
    reg [15:0] tmp;

    always @(*) begin
        tmp      = crc_state;
        crc_next = crc_state;
        case (crc_op)
            2'b00: begin
                crc_next = (crc_mode == 2'b01) ? 16'hFFFF : 16'h0000;
            end
            2'b01: begin
                crc_next = crc_step_bit(crc_state, bit_in, crc_mode);
            end
            2'b10: begin
                tmp = crc_state;
                for (i = 0; i < 8; i = i + 1) begin
                    if (crc_mode == 2'b11) begin
                        tmp = crc_step_bit(tmp, byte_in[i], crc_mode);
                    end else begin
                        tmp = crc_step_bit(tmp, byte_in[7 - i], crc_mode);
                    end
                end
                crc_next = tmp;
            end
            default: begin
                crc_next = 16'h0000;
            end
        endcase
    end

endmodule
