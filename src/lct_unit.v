/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Module: lct_unit
 * Clock domain: single 60 MHz `clk`
 * Reset contract: active-low async `rst_n` resets both LUT banks to transparent NRZ
 *   identity so LCT behaves predictably even before host programming.
 * Invariants:
 *   - TX LUT index: {tx_state[3:0], tx_sym} -> 32 x 8-bit entries (ptr 0..31):
 *       [7:4] next_state, [3:2] out_bits (out_bits[0]=phase0, out_bits[1]=phase1),
 *       [1] out_len_is_2 (1 => emit phase0 then phase1 across 2 calls), [0] consume_in_bit
 *   - RX LUT index: {rx_state[3:0], rx_sym} -> 32 x 8-bit entries (ptr 32..63):
 *       [7:4] next_state, [3] data_bit, [2] data_valid, [1] err_flag, [0] reserved
 *   - Host writes and reads share the single 32:1 x 8-bit read mux per bank via
 *     `host_rd_mode` (asserted when lane is halted), halving LUT read-mux area/wires.
 *   - Zero combinational loops; readback is pure mux from registered LUT storage.
 */

`default_nettype none

module lct_unit (
    input  wire       clk,
    input  wire       rst_n,

    // Host indirect write/read port (ptr 0..31 = TX LUT, 32..63 = RX LUT)
    input  wire       host_rd_mode,
    input  wire       wr_en,
    input  wire [5:0] ptr,
    input  wire [7:0] wr_data,
    output wire [7:0] rd_data,

    // Combinational lookup ports for lane execution
    input  wire [3:0] tx_state,
    input  wire       tx_sym,
    output wire [7:0] tx_entry,

    input  wire [3:0] rx_state,
    input  wire       rx_sym,
    output wire [7:0] rx_entry
);

    reg [7:0] tx_lut [0:31];
    reg [7:0] rx_lut [0:31];

    // Single shared read mux per bank (cuts duplicate 32:1x8 readback muxes in half)
    wire [4:0] tx_rd_idx = host_rd_mode ? ptr[4:0] : {tx_state, tx_sym};
    wire [4:0] rx_rd_idx = host_rd_mode ? ptr[4:0] : {rx_state, rx_sym};

    assign tx_entry = tx_lut[tx_rd_idx];
    assign rx_entry = rx_lut[rx_rd_idx];
    assign rd_data  = ptr[5] ? rx_entry : tx_entry;

    integer i;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (i = 0; i < 32; i = i + 1) begin
                // Transparent NRZ default: next_state = 0, out = sym, len=1, consume=1
                tx_lut[i] <= {4'd0, i[0], i[0], 1'b0, 1'b1};
                // Transparent NRZ default: next_state = 0, data = sym, valid=1, err=0
                rx_lut[i] <= {4'd0, i[0], 1'b1, 1'b0, 1'b0};
            end
        end else if (wr_en) begin
            if (ptr[5]) begin
                rx_lut[ptr[4:0]] <= wr_data;
            end else begin
                tx_lut[ptr[4:0]] <= wr_data;
            end
        end
    end

endmodule
