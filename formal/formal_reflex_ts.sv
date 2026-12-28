// Formal verification harness for reflex_ts.sby (zero-cycle isolation & off=0 invariant)
`default_nettype none

module formal_reflex_ts (
    input  wire [7:0] reflex_cfg0,
    input  wire [7:0] reflex_cfg1,
    input  wire       l0_irq,
    input  wire       l1_irq,
    input  wire       l0_crc_match,
    input  wire       l1_crc_match,
    input  wire       ext_rise,
    input  wire       ext_fall,
    input  wire       l0_sync_evt,
    input  wire       l1_sync_evt
);
    wire l0_trig, l0_ts, l1_trig, l1_ts, t_start, t_stop;
    reflex_crossbar dut (
        .reflex_cfg0(reflex_cfg0), .reflex_cfg1(reflex_cfg1),
        .l0_irq(l0_irq), .l1_irq(l1_irq),
        .l0_crc_match(l0_crc_match), .l1_crc_match(l1_crc_match),
        .ext_rise(ext_rise), .ext_fall(ext_fall),
        .l0_sync_evt(l0_sync_evt), .l1_sync_evt(l1_sync_evt),
        .l0_reflex_trig(l0_trig), .l0_reflex_ts(l0_ts),
        .l1_reflex_trig(l1_trig), .l1_reflex_ts(l1_ts),
        .tape_start_trig(t_start), .tape_stop_trig(t_stop)
    );

    always @(*) begin
        if (reflex_cfg0[2:0] == 3'd0) assert(!l0_trig);
        if (reflex_cfg0[6:4] == 3'd0) assert(!l1_trig);
        if (reflex_cfg1[2:0] == 3'd0) assert(!t_start);
        if (reflex_cfg1[6:4] == 3'd0) assert(!t_stop);
        if (reflex_cfg0[6:4] == 3'd3) assert(l1_trig == l0_crc_match);
        cover(l1_trig && (reflex_cfg0[6:4] == 3'd3));
    end
endmodule
