/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Dual-lane pin crossbar with 2-FF input synchronizers, optional sync bypass,
 * internal loopback paths, and per-pin hardware open-drain drivers.
 */

`default_nettype none

module pin_crossbar (
    input  wire        clk,
    input  wire        rst_n,

    // External pins
    input  wire [7:0]  uio_in,
    input  wire [4:0]  ext_in,      // ui_in[7:3]
    output reg  [7:0]  uio_out,
    output reg  [7:0]  uio_oe,

    // Crossbar configuration
    input  wire [7:0]  od_mask,
    input  wire [31:0] xbar_sel,    // 8 x 4-bit selectors for uio[7:0]

    // Per-lane outputs
    input  wire [3:0]  l0_out_val,
    input  wire [3:0]  l0_out_oe,
    input  wire [3:0]  l1_out_val,
    input  wire [3:0]  l1_out_oe,

    // Per-lane input selection & sync bypass
    input  wire [3:0]  l0_in0_sel,
    input  wire [3:0]  l0_in1_sel,
    input  wire        l0_sync_bypass,
    input  wire [3:0]  l1_in0_sel,
    input  wire [3:0]  l1_in1_sel,
    input  wire        l1_sync_bypass,

    // Selected inputs to lanes
    output wire        l0_in0,
    output wire        l0_in1,
    output wire        l0_sync_in,
    output wire        l1_in0,
    output wire        l1_in1,
    output wire        l1_sync_in
);

    // 2-FF input synchronizers for external signals
    reg [7:0] uio_sync1, uio_sync2;
    reg [4:0] ext_sync1, ext_sync2;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            uio_sync1 <= 8'h00;
            uio_sync2 <= 8'h00;
            ext_sync1 <= 5'h00;
            ext_sync2 <= 5'h00;
        end else begin
            uio_sync1 <= uio_in;
            uio_sync2 <= uio_sync1;
            ext_sync1 <= ext_in;
            ext_sync2 <= ext_sync1;
        end
    end

    // Input mux helper function
    function mux_input;
        input [3:0] sel;
        input [7:0] uio_bus;
        input [4:0] ext_bus;
        input       l0_loop;
        input       l1_loop;
        begin
            case (sel)
                4'd0:    mux_input = uio_bus[0];
                4'd1:    mux_input = uio_bus[1];
                4'd2:    mux_input = uio_bus[2];
                4'd3:    mux_input = uio_bus[3];
                4'd4:    mux_input = uio_bus[4];
                4'd5:    mux_input = uio_bus[5];
                4'd6:    mux_input = uio_bus[6];
                4'd7:    mux_input = uio_bus[7];
                4'd8:    mux_input = ext_bus[0];
                4'd9:    mux_input = ext_bus[1];
                4'd10:   mux_input = ext_bus[2];
                4'd11:   mux_input = ext_bus[3];
                4'd12:   mux_input = ext_bus[4];
                4'd13:   mux_input = l0_loop;
                4'd14:   mux_input = l1_loop;
                default: mux_input = 1'b0;
            endcase
        end
    endfunction

    wire [7:0] l0_uio = l0_sync_bypass ? uio_in : uio_sync2;
    wire [4:0] l0_ext = l0_sync_bypass ? ext_in : ext_sync2;
    wire [7:0] l1_uio = l1_sync_bypass ? uio_in : uio_sync2;
    wire [4:0] l1_ext = l1_sync_bypass ? ext_in : ext_sync2;

    assign l0_in0     = mux_input(l0_in0_sel, l0_uio, l0_ext, l0_out_val[0], l1_out_val[0]);
    assign l0_in1     = mux_input(l0_in1_sel, l0_uio, l0_ext, l0_out_val[0], l1_out_val[0]);
    assign l0_sync_in = l0_ext[2]; // ui_in[5]

    assign l1_in0     = mux_input(l1_in0_sel, l1_uio, l1_ext, l0_out_val[0], l1_out_val[0]);
    assign l1_in1     = mux_input(l1_in1_sel, l1_uio, l1_ext, l0_out_val[0], l1_out_val[0]);
    assign l1_sync_in = l1_ext[2]; // ui_in[5]

    // Output crossbar + hardware open-drain masking
    integer i;
    reg [3:0] sel;
    reg       val_src;
    reg       oe_src;

    always @(*) begin
        uio_out = 8'h00;
        uio_oe  = 8'h00;
        sel     = 4'd0;
        val_src = 1'b0;
        oe_src  = 1'b0;

        for (i = 0; i < 8; i = i + 1) begin
            sel = xbar_sel[i*4 +: 4];
            case (sel)
                4'd0:    begin val_src = l0_out_val[0]; oe_src = l0_out_oe[0]; end
                4'd1:    begin val_src = l0_out_val[1]; oe_src = l0_out_oe[1]; end
                4'd2:    begin val_src = l0_out_val[2]; oe_src = l0_out_oe[2]; end
                4'd3:    begin val_src = l0_out_val[3]; oe_src = l0_out_oe[3]; end
                4'd4:    begin val_src = l1_out_val[0]; oe_src = l1_out_oe[0]; end
                4'd5:    begin val_src = l1_out_val[1]; oe_src = l1_out_oe[1]; end
                4'd6:    begin val_src = l1_out_val[2]; oe_src = l1_out_oe[2]; end
                4'd7:    begin val_src = l1_out_val[3]; oe_src = l1_out_oe[3]; end
                4'd8:    begin val_src = 1'b0;          oe_src = 1'b1;         end
                4'd9:    begin val_src = 1'b1;          oe_src = 1'b1;         end
                default: begin val_src = 1'b0;          oe_src = 1'b0;         end
            endcase

            if (od_mask[i]) begin
                uio_out[i] = 1'b0;
                uio_oe[i]  = oe_src & ~val_src;
            end else begin
                uio_out[i] = val_src;
                uio_oe[i]  = oe_src;
            end
        end
    end

endmodule
