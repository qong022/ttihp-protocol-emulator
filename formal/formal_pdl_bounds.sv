// Formal verification harness for pdl_bounds.sby
// Exercises the real 2-cycle registered SRAM fetch pipeline on protocol_lane.v
// across ALL 65,536 initial 16-bit sys_timer phases (proving wraparound safety):
//   PC 0: WAIT_AT_ADD +10 (16'hF10A)
//   PC 1: WAIT_AT_TIME    (16'hF000)
//   PC 2: JMP9 0x1A5      (16'hE1A5)
//   PC 0x1A5: NOP         (16'h0000)
`default_nettype none

module formal_pdl_bounds (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [15:0] init_timer,
    input  wire        wait_at_wr_lo,
    input  wire        wait_at_wr_hi,
    input  wire [7:0]  wait_at_wr_data
);
    reg init = 1'b1;
    reg [3:0] cyc = 4'd0;
    reg [15:0] timer = 16'd0;

    wire soft_rst = (cyc == 4'd0);
    wire lane_en  = (cyc >= 4'd1);

    // Mirror 2-cycle registered SRAM latency from sram_subsystem.v
    wire        fetch_ren;
    wire [8:0]  fetch_addr;
    reg         s1_ren;
    reg  [8:0]  s1_addr;
    reg         s2_valid;
    reg  [15:0] s2_dout;

    function [15:0] rom_word;
        input [8:0] a;
        begin
            case (a)
                9'd0:    rom_word = 16'hF10A; // WAIT_AT_ADD +10
                9'd1:    rom_word = 16'hF000; // WAIT_AT_TIME
                9'd2:    rom_word = 16'hE1A5; // JMP9 0x1A5
                default: rom_word = 16'h0000; // NOP
            endcase
        end
    endfunction

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            s1_ren   <= 1'b0;
            s1_addr  <= 9'd0;
            s2_valid <= 1'b0;
            s2_dout  <= 16'h0000;
        end else begin
            s1_ren   <= fetch_ren;
            s1_addr  <= fetch_addr;
            s2_valid <= s1_ren;
            s2_dout  <= rom_word(s1_addr);
        end
    end

    wire irq_flag, peer_sync_pulse, tx_full, tx_empty, rx_full, rx_empty;
    wire tx_ovf, tx_uvf, rx_ovf, rx_uvf, crc_match, ir_valid_out, stalled_out, wait_at_active_out, invalid_op_err;
    wire [8:0] pc_out;
    wire [7:0] lct_rd_data, rx_fifo_rd_data, reg_x_out, reg_y_out;
    wire [3:0] out_val, out_oe;
    wire [4:0] tx_count, rx_count;
    wire [31:0] crc_out;
    wire [15:0] ts_cap_out, wait_at_out;

    protocol_lane dut (
        .clk(clk), .rst_n(rst_n), .lane_en(lane_en), .soft_rst(soft_rst),
        .fifo_clr(1'b0), .fifo_fault_clr(1'b0), .irq_clr(1'b0),
        .shift_out_msb(1'b0), .shift_in_msb(1'b0), .crc_mode(3'd0),
        .lct_en(1'b0), .cdr_en(1'b0), .fjoin_tx(1'b0), .fjoin_rx(1'b0),
        .div_int(16'd0), .div_frac(8'd0), .sys_timer(timer),
        .wait_at_wr_lo(wait_at_wr_lo && !lane_en),
        .wait_at_wr_hi(wait_at_wr_hi && !lane_en),
        .wait_at_wr_data(wait_at_wr_data),
        .fetch_ren(fetch_ren), .fetch_addr(fetch_addr),
        .imem_dout(s2_dout), .imem_dout_valid(s2_valid),
        .lct_wr_en(1'b0), .lct_ptr(6'd0), .lct_wr_data(8'd0), .lct_rd_data(lct_rd_data),
        .tx_fifo_wr_en(1'b0), .tx_fifo_wr_data(8'd0), .rx_fifo_rd_en(1'b0), .rx_fifo_rd_data(rx_fifo_rd_data),
        .in0(1'b0), .in1(1'b0), .sync_in(1'b0), .out_val(out_val), .out_oe(out_oe),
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

    reg [8:0]  prev_pc = 9'd0;
    reg        prev_ir_valid = 1'b0;
    reg [15:0] prev_timer = 16'd0;
    reg        prev_rst = 1'b0;
    reg        prev_wlo = 1'b0;
    reg        prev_whi = 1'b0;
    reg [7:0]  prev_wd  = 8'd0;
    reg        prev_len = 1'b0;
    reg        saw_wait_stall = 1'b0;

    always @(*) begin
        if (init) assume(!rst_n);
        else      assume(rst_n);
    end

    always @(posedge clk) begin
        if (init) begin
            init  <= 1'b0;
            timer <= init_timer;
            cyc   <= 4'd0;
        end else begin
            timer <= timer + 16'd1;
            if (cyc != 4'd15) cyc <= cyc + 4'd1;
        end
        prev_pc       <= pc_out;
        prev_ir_valid <= ir_valid_out;
        prev_timer    <= timer;
        prev_rst      <= rst_n;
        prev_wlo      <= wait_at_wr_lo;
        prev_whi      <= wait_at_wr_hi;
        prev_wd       <= wait_at_wr_data;
        prev_len      <= lane_en;
        if (wait_at_active_out) saw_wait_stall <= 1'b1;
    end

    always @(posedge clk) begin
        if (!init && prev_rst && rst_n) begin
            assert(!invalid_op_err);
            // PC 0 -> 1 commits WAIT_AT_ADD +10 (modular 16-bit wraparound exact!)
            if (prev_pc == 9'd0 && pc_out == 9'd1) begin
                assert(wait_at_out == (prev_timer + 16'd10));
            end
            // WAIT_AT_TIME at PC 1 must NOT advance while signed (timer - target) < 0
            if (prev_pc == 9'd1 && prev_ir_valid) begin
                if (((prev_timer - wait_at_out) & 16'h8000) != 16'd0) begin
                    assert(pc_out == 9'd1);
                end else begin
                    assert(pc_out == 9'd2);
                end
            end
            // JMP9 at PC 2 must jump to full 9-bit address 0x1A5 (not truncated 0x025)
            if (prev_pc == 9'd2 && prev_ir_valid && pc_out != 9'd2) begin
                assert(pc_out == 9'h1A5);
            end
            // MMIO WAIT_AT byte writes when halted
            if (!prev_len && prev_wlo) assert(wait_at_out[7:0]  == prev_wd);
            if (!prev_len && prev_whi) assert(wait_at_out[15:8] == prev_wd);

            cover(saw_wait_stall && pc_out == 9'h1A5);
        end
    end
endmodule
