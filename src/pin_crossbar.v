/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Module: pin_crossbar
 * Clock domain: single 60 MHz `clk`
 * Reset contract:
 *   - Async active-low `rst_n` immediately clears `rst_sync1`, `rst_sync2`, `pad_out`,
 *     `pad_oe`, input synchronizers, and edge detectors.
 *   - Output enable clamp: `uio_oe = pad_oe & {8{rst_n & rst_sync2}}` provides BOTH
 *     immediate asynchronous clamp on reset entry AND 2-FF synchronized release on
 *     reset exit (zero active-HIGH glitches).
 * Invariants:
 *   - Open-drain safety: whenever `od_mask[i] == 1`, `pad_out[i]` is forced to `1'b0`
 *     so `!(uio_oe[i] && uio_out[i])` holds unconditionally across all states and resets.
 *   - Atomic `PIN_OWNER[15:0]` (2 bits per `uio[i]`):
 *       2'b00 = free/none, 2'b01 = Lane 0, 2'b10 = Lane 1, 2'b11 = Tape/Host.
 *     If `xbar_sel` maps a pin to an entity that does not match `pin_owner[i]`,
 *     that pin's `pad_oe[i]` is forced to `0` and `owner_clash` pulses high.
 *   - Both `uio_out` and `uio_oe` are driven from same-cycle registers (`pad_out`, `pad_oe`).
 */

`default_nettype none

module pin_crossbar (
    input  wire        clk,
    input  wire        rst_n,

    // Synchronized reset status exported for top / SPI host_ready
    output wire        rst_sync_n,

    // External pins
    input  wire [7:0]  uio_in,
    input  wire [4:0]  ext_in,      // ui_in[7:3]
    output wire [7:0]  uio_out,
    output wire [7:0]  uio_oe,

    // Crossbar & ownership configuration
    input  wire [7:0]  od_mask,
    input  wire [31:0] xbar_sel,    // 8 x 4-bit selectors for uio[7:0]
    input  wire [15:0] pin_owner,   // 8 x 2-bit owners for uio[7:0]
    output reg         owner_clash, // 1-cycle sticky-feed flag when sel disagrees with owner

    // Per-lane outputs
    input  wire [3:0]  l0_out_val,
    input  wire [3:0]  l0_out_oe,
    input  wire [3:0]  l1_out_val,
    input  wire [3:0]  l1_out_oe,

    // Tape replay outputs
    input  wire [7:0]  tape_out_val,
    input  wire        tape_out_oe,

    // Per-lane input selection & sync bypass
    input  wire [3:0]  l0_in0_sel,
    input  wire [3:0]  l0_in1_sel,
    input  wire        l0_sync_bypass,
    input  wire [3:0]  l1_in0_sel,
    input  wire [3:0]  l1_in1_sel,
    input  wire        l1_sync_bypass,

    // Selected inputs to lanes & tape capture
    output wire        l0_in0,
    output wire        l0_in1,
    output wire        l0_sync_in,
    output wire        l1_in0,
    output wire        l1_in1,
    output wire        l1_sync_in,
    output wire [7:0]  bus_sync_in,

    // Registered edge events for Reflex Crossbar (on synchronized uio[0])
    output reg         ext_rise_evt,
    output reg         ext_fall_evt
);

    // 2-FF reset release synchronizer
    reg rst_sync1, rst_sync2;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rst_sync1 <= 1'b0;
            rst_sync2 <= 1'b0;
        end else begin
            rst_sync1 <= 1'b1;
            rst_sync2 <= rst_sync1;
        end
    end
    assign rst_sync_n = rst_sync2;

    // 2-FF input synchronizers for external signals
    reg [7:0] uio_sync1, uio_sync2;
    reg [4:0] ext_sync1, ext_sync2;
    reg       prev_uio0_s;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            uio_sync1    <= 8'h00;
            uio_sync2    <= 8'h00;
            ext_sync1    <= 5'h00;
            ext_sync2    <= 5'h00;
            prev_uio0_s  <= 1'b0;
            ext_rise_evt <= 1'b0;
            ext_fall_evt <= 1'b0;
        end else begin
            uio_sync1    <= uio_in;
            uio_sync2    <= uio_sync1;
            ext_sync1    <= ext_in;
            ext_sync2    <= ext_sync1;
            prev_uio0_s  <= uio_sync2[0];
            ext_rise_evt <= (!prev_uio0_s && uio_sync2[0]);
            ext_fall_evt <= (prev_uio0_s && !uio_sync2[0]);
        end
    end

    assign bus_sync_in = uio_sync2;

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

    // Combinational next-state for registered pad_out / pad_oe
    reg [7:0] next_pad_out;
    reg [7:0] next_pad_oe;
    reg       next_clash;

    integer   i;
    reg [3:0] sel;
    reg [1:0] owner;
    reg       val_src;
    reg       oe_src;
    reg [1:0] src_owner;

    always @(*) begin
        next_pad_out = 8'h00;
        next_pad_oe  = 8'h00;
        next_clash   = 1'b0;
        sel          = 4'd0;
        owner        = 2'b00;
        val_src      = 1'b0;
        oe_src       = 1'b0;
        src_owner    = 2'b00;

        for (i = 0; i < 8; i = i + 1) begin
            sel   = xbar_sel[i*4 +: 4];
            owner = pin_owner[i*2 +: 2];
            case (sel)
                4'd0:    begin val_src = l0_out_val[0];  oe_src = l0_out_oe[0]; src_owner = 2'b01; end
                4'd1:    begin val_src = l0_out_val[1];  oe_src = l0_out_oe[1]; src_owner = 2'b01; end
                4'd2:    begin val_src = l0_out_val[2];  oe_src = l0_out_oe[2]; src_owner = 2'b01; end
                4'd3:    begin val_src = l0_out_val[3];  oe_src = l0_out_oe[3]; src_owner = 2'b01; end
                4'd4:    begin val_src = l1_out_val[0];  oe_src = l1_out_oe[0]; src_owner = 2'b10; end
                4'd5:    begin val_src = l1_out_val[1];  oe_src = l1_out_oe[1]; src_owner = 2'b10; end
                4'd6:    begin val_src = l1_out_val[2];  oe_src = l1_out_oe[2]; src_owner = 2'b10; end
                4'd7:    begin val_src = l1_out_val[3];  oe_src = l1_out_oe[3]; src_owner = 2'b10; end
                4'd8:    begin val_src = 1'b0;           oe_src = 1'b1;         src_owner = owner; end
                4'd9:    begin val_src = 1'b1;           oe_src = 1'b1;         src_owner = owner; end
                4'd10:   begin val_src = tape_out_val[i]; oe_src = tape_out_oe; src_owner = 2'b11; end
                default: begin val_src = 1'b0;           oe_src = 1'b0;         src_owner = owner; end
            endcase

            // Enforce atomic ownership: block drive and flag clash if owner disagrees
            if ((sel <= 4'd7 || sel == 4'd10) && (owner != src_owner)) begin
                if (oe_src) begin
                    next_clash = 1'b1;
                end
                oe_src  = 1'b0;
                val_src = 1'b0;
            end

            if (od_mask[i]) begin
                next_pad_out[i] = 1'b0;
                next_pad_oe[i]  = oe_src & ~val_src;
            end else begin
                next_pad_out[i] = val_src;
                next_pad_oe[i]  = oe_src;
            end
        end
    end

    // Same-cycle registered pad drivers
    reg [7:0] pad_out;
    reg [7:0] pad_oe;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pad_out     <= 8'h00;
            pad_oe      <= 8'h00;
            owner_clash <= 1'b0;
        end else begin
            pad_out     <= next_pad_out;
            pad_oe      <= next_pad_oe;
            owner_clash <= next_clash;
        end
    end

    // Raw async AND 2-FF sync reset clamp on uio_oe (zero glitch on entry or exit)
    assign uio_out = pad_out;
    assign uio_oe  = pad_oe & {8{rst_n & rst_sync2}};

endmodule
