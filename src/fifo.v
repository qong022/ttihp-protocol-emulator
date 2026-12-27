/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Parameterized synchronous FIFO (show-ahead / FWFT output).
 * Pure Verilog-2005, active-low async reset, zero inferred latches.
 */

`default_nettype none

module fifo #(
    parameter WIDTH = 8,
    parameter DEPTH = 8
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             clear,
    input  wire             wr_en,
    input  wire [WIDTH-1:0] wr_data,
    input  wire             rd_en,
    output wire [WIDTH-1:0] rd_data,
    output wire             full,
    output wire             empty,
    output wire [3:0]       count
);

    localparam PTR_W = (DEPTH <= 2)  ? 1 :
                       (DEPTH <= 4)  ? 2 :
                       (DEPTH <= 8)  ? 3 :
                       (DEPTH <= 16) ? 4 : 5;

    localparam [PTR_W-1:0] LAST_PTR = DEPTH - 1;
    localparam [3:0]       FULL_CNT = DEPTH;

    reg [WIDTH-1:0] mem [0:DEPTH-1];
    reg [PTR_W-1:0] wr_ptr;
    reg [PTR_W-1:0] rd_ptr;
    reg [3:0]       cnt;

    wire do_wr = wr_en && (!full || rd_en);
    wire do_rd = rd_en && !empty;

    assign full    = (cnt == FULL_CNT);
    assign empty   = (cnt == 4'd0);
    assign count   = cnt;
    assign rd_data = mem[rd_ptr];

    integer i;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            wr_ptr <= {PTR_W{1'b0}};
            rd_ptr <= {PTR_W{1'b0}};
            cnt    <= 4'd0;
            for (i = 0; i < DEPTH; i = i + 1) begin
                mem[i] <= {WIDTH{1'b0}};
            end
        end else if (clear) begin
            wr_ptr <= {PTR_W{1'b0}};
            rd_ptr <= {PTR_W{1'b0}};
            cnt    <= 4'd0;
        end else begin
            if (do_wr) begin
                mem[wr_ptr] <= wr_data;
                wr_ptr <= (wr_ptr == LAST_PTR) ? {PTR_W{1'b0}} : (wr_ptr + 1'b1);
            end
            if (do_rd) begin
                rd_ptr <= (rd_ptr == LAST_PTR) ? {PTR_W{1'b0}} : (rd_ptr + 1'b1);
            end
            case ({do_wr, do_rd})
                2'b10:   cnt <= cnt + 4'd1;
                2'b01:   cnt <= cnt - 4'd1;
                default: cnt <= cnt;
            endcase
        end
    end

endmodule
