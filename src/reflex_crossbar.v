/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Module: reflex_crossbar
 * Clock domain: single 60 MHz `clk` (combinational select over registered event sources)
 * Reset contract: stateless combinational crossbar; all event sources are registered
 *   in top/lanes/pin_crossbar, guaranteeing zero combinational loops.
 * Invariants:
 *   - Source code mapping (3-bit):
 *       0: off (1'b0)
 *       1: l0_irq
 *       2: l1_irq
 *       3: l0_crc_match (crc_reg == 0 for residual check or low byte match)
 *       4: l1_crc_match
 *       5: ext_edge_rise (selected uio[0]/ext0 rising edge)
 *       6: ext_edge_fall (selected uio[0]/ext0 falling edge)
 *       7: peer_sync_evt (l0_sync_evt | l1_sync_evt)
 */

`default_nettype none

module reflex_crossbar (
    input  wire [7:0] reflex_cfg0,   // [2:0] l0_src, [3] l0_to_ts, [6:4] l1_src, [7] l1_to_ts
    input  wire [7:0] reflex_cfg1,   // [2:0] tape_start_src, [3] edge_mode, [6:4] tape_stop_src, [7] tape_wrap

    input  wire       l0_irq,
    input  wire       l1_irq,
    input  wire       l0_crc_match,
    input  wire       l1_crc_match,
    input  wire       ext_rise,
    input  wire       ext_fall,
    input  wire       l0_sync_evt,
    input  wire       l1_sync_evt,

    output wire       l0_reflex_trig,
    output wire       l0_reflex_ts,
    output wire       l1_reflex_trig,
    output wire       l1_reflex_ts,
    output wire       tape_start_trig,
    output wire       tape_stop_trig
);

    function pick_src;
        input [2:0] sel;
        input       s_l0_irq;
        input       s_l1_irq;
        input       s_l0_crc;
        input       s_l1_crc;
        input       s_rise;
        input       s_fall;
        input       s_sync;
        begin
            case (sel)
                3'd1:    pick_src = s_l0_irq;
                3'd2:    pick_src = s_l1_irq;
                3'd3:    pick_src = s_l0_crc;
                3'd4:    pick_src = s_l1_crc;
                3'd5:    pick_src = s_rise;
                3'd6:    pick_src = s_fall;
                3'd7:    pick_src = s_sync;
                default: pick_src = 1'b0;
            endcase
        end
    endfunction

    wire any_sync = l0_sync_evt | l1_sync_evt;

    assign l0_reflex_trig  = pick_src(reflex_cfg0[2:0], l0_irq, l1_irq, l0_crc_match, l1_crc_match, ext_rise, ext_fall, l1_sync_evt);
    assign l0_reflex_ts    = reflex_cfg0[3];
    assign l1_reflex_trig  = pick_src(reflex_cfg0[6:4], l0_irq, l1_irq, l0_crc_match, l1_crc_match, ext_rise, ext_fall, l0_sync_evt);
    assign l1_reflex_ts    = reflex_cfg0[7];
    assign tape_start_trig = pick_src(reflex_cfg1[2:0], l0_irq, l1_irq, l0_crc_match, l1_crc_match, ext_rise, ext_fall, any_sync);
    assign tape_stop_trig  = pick_src(reflex_cfg1[6:4], l0_irq, l1_irq, l0_crc_match, l1_crc_match, ext_rise, ext_fall, any_sync);

endmodule
