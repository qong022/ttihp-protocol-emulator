// Formal verification harness for core.sby (output-port soft_rst & FIFO invariants — zero hierarchical refs)
`default_nettype none

module formal_core (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        lane_en,
    input  wire        soft_rst,
    input  wire        in0,
    input  wire        in1,
    input  wire [15:0] imem_dout,
    input  wire        imem_dout_valid,
    input  wire [15:0] sys_timer
);
    wire fetch_ren, irq_flag, peer_sync_pulse, tx_full, tx_empty, rx_full, rx_empty;
    wire tx_ovf, tx_uvf, rx_ovf, rx_uvf, crc_match, ir_valid_out, stalled_out, wait_at_active_out, invalid_op_err;
    wire [8:0] fetch_addr, pc_out;
    wire [7:0] lct_rd_data, rx_fifo_rd_data, reg_x_out, reg_y_out;
    wire [3:0] out_val, out_oe;
    wire [4:0] tx_count, rx_count;
    wire [31:0] crc_out;
    wire [15:0] ts_cap_out, wait_at_out;

    protocol_lane dut (
        .clk(clk), .rst_n(rst_n), .lane_en(lane_en), .soft_rst(soft_rst),
        .fifo_clr(1'b0), .fifo_fault_clr(1'b0), .irq_clr(1'b0),
        .shift_out_msb(1'b0), .shift_in_msb(1'b0), .crc_mode(3'd6),
        .lct_en(1'b0), .cdr_en(1'b1), .fjoin_tx(1'b0), .fjoin_rx(1'b0),
        .div_int(16'd1), .div_frac(8'd0), .sys_timer(sys_timer),
        .wait_at_wr_lo(1'b0), .wait_at_wr_hi(1'b0), .wait_at_wr_data(8'd0),
        .fetch_ren(fetch_ren), .fetch_addr(fetch_addr),
        .imem_dout(imem_dout), .imem_dout_valid(imem_dout_valid),
        .lct_wr_en(1'b0), .lct_ptr(6'd0), .lct_wr_data(8'd0), .lct_rd_data(lct_rd_data),
        .tx_fifo_wr_en(1'b0), .tx_fifo_wr_data(8'd0), .rx_fifo_rd_en(1'b0), .rx_fifo_rd_data(rx_fifo_rd_data),
        .in0(in0), .in1(in1), .sync_in(1'b0), .out_val(out_val), .out_oe(out_oe),
        .peer_irq(1'b0), .peer_sync_in(1'b0), .reflex_trig(1'b0), .reflex_to_ts(1'b0),
        .peer_sync_pulse(peer_sync_pulse), .irq_flag(irq_flag),
        .tx_full(tx_full), .tx_empty(tx_empty), .rx_full(rx_full), .rx_empty(rx_empty),
        .tx_count(tx_count), .rx_count(rx_count),
        .tx_ovf(tx_ovf), .tx_uvf(tx_uvf), .rx_ovf(rx_ovf), .rx_uvf(rx_uvf),
        .crc_out(crc_out), .crc_match(crc_match), .pc_out(pc_out),
        .ir_valid_out(ir_valid_out), .stalled_out(stalled_out), .wait_at_active_out(wait_at_active_out),
        .reg_x_out(reg_x_out), .reg_y_out(reg_y_out),
        .ts_cap_out(ts_cap_out), .wait_at_out(wait_at_out), .invalid_op_err(invalid_op_err)
    );

    reg init = 1'b1;
    reg prev_srst = 1'b0;
    always @(posedge clk) begin
        init <= 1'b0;
        prev_srst <= soft_rst;
    end
    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        if (!init && rst_n) begin
            assert(tx_count <= 5'd8);
            assert(rx_count <= 5'd8);
            assert(crc_match == (crc_out == 32'hDEBB20E3));
            if (prev_srst) begin
                assert(pc_out == 9'd0);
                assert(!ir_valid_out);
                assert(out_oe == 4'h0);
                assert(out_val == 4'h0);
            end
            cover(ir_valid_out && (pc_out >= 9'd2));
        end
    end
endmodule
