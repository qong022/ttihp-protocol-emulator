/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Formal-only synchronous 1P SRAM abstraction matching RM_IHPSG13_1P_* behavior
 * (used strictly under SymbiYosys; RTL & GLS cocotb tests always use pinned IHP PDK models).
 */

`default_nettype none

/* verilator lint_off UNUSEDSIGNAL */
module RM_IHPSG13_1P_512x16_c2_bm_bist (
    input  wire        A_CLK,
    input  wire        A_MEN,
    input  wire        A_WEN,
    input  wire        A_REN,
    input  wire [8:0]  A_ADDR,
    input  wire [15:0] A_DIN,
    input  wire        A_DLY,
    output reg  [15:0] A_DOUT,
    input  wire [15:0] A_BM,
    input  wire        A_BIST_CLK,
    input  wire        A_BIST_EN,
    input  wire        A_BIST_MEN,
    input  wire        A_BIST_WEN,
    input  wire        A_BIST_REN,
    input  wire [8:0]  A_BIST_ADDR,
    input  wire [15:0] A_BIST_DIN,
    input  wire [15:0] A_BIST_BM
);
    // Small abstracted storage indexed by low address bits keeps SMT tractable
    reg [15:0] mem [0:15];
    always @(posedge A_CLK) begin
        if (A_MEN && !A_BIST_EN) begin
            if (A_WEN) mem[A_ADDR[3:0]] <= (mem[A_ADDR[3:0]] & ~A_BM) | (A_DIN & A_BM);
            if (A_REN) A_DOUT <= mem[A_ADDR[3:0]];
        end
    end
endmodule

module RM_IHPSG13_1P_1024x16_c2_bm_bist (
    input  wire        A_CLK,
    input  wire        A_MEN,
    input  wire        A_WEN,
    input  wire        A_REN,
    input  wire [9:0]  A_ADDR,
    input  wire [15:0] A_DIN,
    input  wire        A_DLY,
    output reg  [15:0] A_DOUT,
    input  wire [15:0] A_BM,
    input  wire        A_BIST_CLK,
    input  wire        A_BIST_EN,
    input  wire        A_BIST_MEN,
    input  wire        A_BIST_WEN,
    input  wire        A_BIST_REN,
    input  wire [9:0]  A_BIST_ADDR,
    input  wire [15:0] A_BIST_DIN,
    input  wire [15:0] A_BIST_BM
);
    reg [15:0] mem [0:15];
    always @(posedge A_CLK) begin
        if (A_MEN && !A_BIST_EN) begin
            if (A_WEN) mem[A_ADDR[3:0]] <= (mem[A_ADDR[3:0]] & ~A_BM) | (A_DIN & A_BM);
            if (A_REN) A_DOUT <= mem[A_ADDR[3:0]];
        end
    end
endmodule
/* verilator lint_on UNUSEDSIGNAL */
