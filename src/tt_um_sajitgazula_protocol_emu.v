/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Top module: Dual-Lane Deterministic Protocol Engine (Master Peak v2)
 * Target: Tiny Tapeout IHP sg13cmos5l, 8x4 tiles, 60 MHz
 *
 * v2 enhancements:
 *   - IMEM_DEPTH=64 per lane (restored; proven passing GDS/GLS/precheck at 60 MHz)
 *   - Shared 16-bit free-running cycle timer (16.67 ns resolution) for TS capture
 *   - 3-bit CRC mode {LANE_CFG[7], LANE_CFG[5:4]} adding CRC-5/USB & CRC-16/USB
 *   - SPI readback of SYS_TIMER at 0x09 (LO) and 0x0A (HI)
 *   - IRQ_STATUS[7:6] bumped to 2'b10 (architecture v2)
 */

`default_nettype none

module tt_um_sajitgazula_protocol_emu #(
    parameter IMEM_DEPTH = 64
) (
    input  wire [7:0] ui_in,    // [0]=SPI_CS_N, [1]=SPI_SCLK, [2]=SPI_MOSI, [7:3]=EXT_IN[4:0]
    output wire [7:0] uo_out,   // [0]=SPI_MISO, [1]=IRQ_N, [2]=L0_IRQ, [3]=L1_IRQ, [7:4]={L1[1:0],L0[1:0]}
    input  wire [7:0] uio_in,   // Bidirectional input path
    output wire [7:0] uio_out,  // Bidirectional output path
    output wire [7:0] uio_oe,   // Bidirectional output enable (active high)
    input  wire       ena,      // Always 1 when powered
    input  wire       clk,      // 60 MHz system clock
    input  wire       rst_n     // Active-low reset
);

    // -----------------------------------------------------------------------
    // Shared 16-bit Free-Running System Timer (16.67 ns/tick @ 60 MHz)
    // -----------------------------------------------------------------------
    reg [15:0] sys_timer;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sys_timer <= 16'h0000;
        end else begin
            sys_timer <= sys_timer + 16'd1;
        end
    end

    // -----------------------------------------------------------------------
    // SPI Host Loader
    // -----------------------------------------------------------------------
    wire       wr_en;
    wire [6:0] wr_addr;
    wire [7:0] wr_data;
    wire [6:0] rd_addr;
    reg  [7:0] rd_data;
    wire       l0_rx_pop;
    wire       l1_rx_pop;
    wire       spi_miso;

    spi_loader u_spi (
        .clk       (clk),
        .rst_n     (rst_n),
        .spi_cs_n  (ui_in[0]),
        .spi_sclk  (ui_in[1]),
        .spi_mosi  (ui_in[2]),
        .spi_miso  (spi_miso),
        .wr_en     (wr_en),
        .wr_addr   (wr_addr),
        .wr_data   (wr_data),
        .rd_addr   (rd_addr),
        .rd_data   (rd_data),
        .l0_rx_pop (l0_rx_pop),
        .l1_rx_pop (l1_rx_pop)
    );

    // -----------------------------------------------------------------------
    // Global & Crossbar Configuration Registers
    // -----------------------------------------------------------------------
    reg [1:0]  global_en;
    reg [7:0]  od_mask;
    reg [31:0] xbar_sel;

    // Lane 0 config registers
    reg [7:0]  l0_cfg;
    reg [7:0]  l0_in_sel;
    reg [15:0] l0_div_int;
    reg [7:0]  l0_div_frac;
    reg [5:0]  l0_imem_addr;
    reg [7:0]  l0_imem_lo;

    // Lane 1 config registers
    reg [7:0]  l1_cfg;
    reg [7:0]  l1_in_sel;
    reg [15:0] l1_div_int;
    reg [7:0]  l1_div_frac;
    reg [5:0]  l1_imem_addr;
    reg [7:0]  l1_imem_lo;

    // 1-cycle strobe pulses decoded from SPI writes
    wire l0_soft_rst   = wr_en && (wr_addr == 7'h00) && wr_data[2];
    wire l1_soft_rst   = wr_en && (wr_addr == 7'h00) && wr_data[3];
    wire l0_irq_clr    = wr_en && (wr_addr == 7'h00) && wr_data[4];
    wire l1_irq_clr    = wr_en && (wr_addr == 7'h00) && wr_data[5];
    wire l0_fifo_clr   = wr_en && (wr_addr == 7'h00) && wr_data[6];
    wire l1_fifo_clr   = wr_en && (wr_addr == 7'h00) && wr_data[7];

    wire l0_imem_wr_en = wr_en && (wr_addr == 7'h17);
    wire l1_imem_wr_en = wr_en && (wr_addr == 7'h27);
    wire l0_tx_push    = wr_en && (wr_addr == 7'h18);
    wire l1_tx_push    = wr_en && (wr_addr == 7'h28);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            global_en    <= 2'b00;
            od_mask      <= 8'h00;
            xbar_sel     <= {4'd7, 4'd6, 4'd5, 4'd4, 4'd3, 4'd2, 4'd1, 4'd0};
            l0_cfg       <= 8'h40; // IRQ_EN default 1
            l0_in_sel    <= 8'h10; // in0=uio0, in1=uio1
            l0_div_int   <= 16'd1;
            l0_div_frac  <= 8'd0;
            l0_imem_addr <= 6'd0;
            l0_imem_lo   <= 8'h00;
            l1_cfg       <= 8'h40; // IRQ_EN default 1
            l1_in_sel    <= 8'h54; // in0=uio4, in1=uio5
            l1_div_int   <= 16'd1;
            l1_div_frac  <= 8'd0;
            l1_imem_addr <= 6'd0;
            l1_imem_lo   <= 8'h00;
        end else if (wr_en) begin
            case (wr_addr)
                7'h00: global_en       <= wr_data[1:0];
                7'h04: od_mask         <= wr_data;
                7'h05: xbar_sel[7:0]   <= wr_data;
                7'h06: xbar_sel[15:8]  <= wr_data;
                7'h07: xbar_sel[23:16] <= wr_data;
                7'h08: xbar_sel[31:24] <= wr_data;

                7'h10: l0_cfg            <= wr_data;
                7'h11: l0_in_sel         <= wr_data;
                7'h12: l0_div_int[7:0]   <= wr_data;
                7'h13: l0_div_int[15:8]  <= wr_data;
                7'h14: l0_div_frac       <= wr_data;
                7'h15: l0_imem_addr      <= wr_data[5:0];
                7'h16: l0_imem_lo        <= wr_data;
                7'h17: l0_imem_addr      <= l0_imem_addr + 6'd1;

                7'h20: l1_cfg            <= wr_data;
                7'h21: l1_in_sel         <= wr_data;
                7'h22: l1_div_int[7:0]   <= wr_data;
                7'h23: l1_div_int[15:8]  <= wr_data;
                7'h24: l1_div_frac       <= wr_data;
                7'h25: l1_imem_addr      <= wr_data[5:0];
                7'h26: l1_imem_lo        <= wr_data;
                7'h27: l1_imem_addr      <= l1_imem_addr + 6'd1;

                default: ;
            endcase
        end
    end

    // -----------------------------------------------------------------------
    // Interconnect between Crossbar and Protocol Lanes
    // -----------------------------------------------------------------------
    wire [3:0]  l0_out_val, l0_out_oe, l1_out_val, l1_out_oe;
    wire        l0_in0, l0_in1, l0_sync_in;
    wire        l1_in0, l1_in1, l1_sync_in;
    wire        l0_sync_pulse, l1_sync_pulse;
    wire        l0_irq, l1_irq;
    wire [7:0]  l0_rx_data, l1_rx_data;
    wire        l0_tx_full, l0_tx_empty, l0_rx_full, l0_rx_empty;
    wire        l1_tx_full, l1_tx_empty, l1_rx_full, l1_rx_empty;
    wire [3:0]  l0_tx_cnt, l0_rx_cnt, l1_tx_cnt, l1_rx_cnt;
    wire [15:0] l0_crc, l1_crc;
    wire [5:0]  l0_pc, l1_pc;
    wire [7:0]  l0_x, l0_y, l1_x, l1_y;

    wire l0_run = global_en[0] | l0_cfg[0];
    wire l1_run = global_en[1] | l1_cfg[0];

    pin_crossbar u_xbar (
        .clk            (clk),
        .rst_n          (rst_n),
        .uio_in         (uio_in),
        .ext_in         (ui_in[7:3]),
        .uio_out        (uio_out),
        .uio_oe         (uio_oe),
        .od_mask        (od_mask),
        .xbar_sel       (xbar_sel),
        .l0_out_val     (l0_out_val),
        .l0_out_oe      (l0_out_oe),
        .l1_out_val     (l1_out_val),
        .l1_out_oe      (l1_out_oe),
        .l0_in0_sel     (l0_in_sel[3:0]),
        .l0_in1_sel     (l0_in_sel[7:4]),
        .l0_sync_bypass (l0_cfg[3]),
        .l1_in0_sel     (l1_in_sel[3:0]),
        .l1_in1_sel     (l1_in_sel[7:4]),
        .l1_sync_bypass (l1_cfg[3]),
        .l0_in0         (l0_in0),
        .l0_in1         (l0_in1),
        .l0_sync_in     (l0_sync_in),
        .l1_in0         (l1_in0),
        .l1_in1         (l1_in1),
        .l1_sync_in     (l1_sync_in)
    );

    protocol_lane #(.IMEM_DEPTH(IMEM_DEPTH)) u_lane0 (
        .clk             (clk),
        .rst_n           (rst_n),
        .lane_en         (l0_run),
        .soft_rst        (l0_soft_rst),
        .fifo_clr        (l0_fifo_clr),
        .irq_clr         (l0_irq_clr),
        .shift_out_msb   (l0_cfg[1]),
        .shift_in_msb    (l0_cfg[2]),
        .crc_mode        ({l0_cfg[7], l0_cfg[5:4]}),
        .div_int         (l0_div_int),
        .div_frac        (l0_div_frac),
        .sys_timer       (sys_timer),
        .imem_wr_en      (l0_imem_wr_en),
        .imem_wr_addr    (l0_imem_addr),
        .imem_wr_data    ({wr_data, l0_imem_lo}),
        .tx_fifo_wr_en   (l0_tx_push),
        .tx_fifo_wr_data (wr_data),
        .rx_fifo_rd_en   (l0_rx_pop),
        .rx_fifo_rd_data (l0_rx_data),
        .in0             (l0_in0),
        .in1             (l0_in1),
        .sync_in         (l0_sync_in),
        .out_val         (l0_out_val),
        .out_oe          (l0_out_oe),
        .peer_irq        (l1_irq),
        .peer_sync_in    (l1_sync_pulse),
        .peer_sync_pulse (l0_sync_pulse),
        .irq_flag        (l0_irq),
        .tx_full         (l0_tx_full),
        .tx_empty        (l0_tx_empty),
        .rx_full         (l0_rx_full),
        .rx_empty        (l0_rx_empty),
        .tx_count        (l0_tx_cnt),
        .rx_count        (l0_rx_cnt),
        .crc_out         (l0_crc),
        .pc_out          (l0_pc),
        .reg_x_out       (l0_x),
        .reg_y_out       (l0_y)
    );

    protocol_lane #(.IMEM_DEPTH(IMEM_DEPTH)) u_lane1 (
        .clk             (clk),
        .rst_n           (rst_n),
        .lane_en         (l1_run),
        .soft_rst        (l1_soft_rst),
        .fifo_clr        (l1_fifo_clr),
        .irq_clr         (l1_irq_clr),
        .shift_out_msb   (l1_cfg[1]),
        .shift_in_msb    (l1_cfg[2]),
        .crc_mode        ({l1_cfg[7], l1_cfg[5:4]}),
        .div_int         (l1_div_int),
        .div_frac        (l1_div_frac),
        .sys_timer       (sys_timer),
        .imem_wr_en      (l1_imem_wr_en),
        .imem_wr_addr    (l1_imem_addr),
        .imem_wr_data    ({wr_data, l1_imem_lo}),
        .tx_fifo_wr_en   (l1_tx_push),
        .tx_fifo_wr_data (wr_data),
        .rx_fifo_rd_en   (l1_rx_pop),
        .rx_fifo_rd_data (l1_rx_data),
        .in0             (l1_in0),
        .in1             (l1_in1),
        .sync_in         (l1_sync_in),
        .out_val         (l1_out_val),
        .out_oe          (l1_out_oe),
        .peer_irq        (l0_irq),
        .peer_sync_in    (l0_sync_pulse),
        .peer_sync_pulse (l1_sync_pulse),
        .irq_flag        (l1_irq),
        .tx_full         (l1_tx_full),
        .tx_empty        (l1_tx_empty),
        .rx_full         (l1_rx_full),
        .rx_empty        (l1_rx_empty),
        .tx_count        (l1_tx_cnt),
        .rx_count        (l1_rx_cnt),
        .crc_out         (l1_crc),
        .pc_out          (l1_pc),
        .reg_x_out       (l1_x),
        .reg_y_out       (l1_y)
    );

    // -----------------------------------------------------------------------
    // Readback Mux
    // -----------------------------------------------------------------------
    always @(*) begin
        case (rd_addr)
            7'h00: rd_data = {6'b000000, global_en};
            7'h01: rd_data = {l1_rx_empty, l1_rx_full, l1_tx_empty, l1_tx_full,
                              l0_rx_empty, l0_rx_full, l0_tx_empty, l0_tx_full};
            7'h02: rd_data = {2'b10, 2'b00, l1_run, l0_run, l1_irq, l0_irq}; // v2
            7'h03: rd_data = 8'hA5; // CHIP_ID
            7'h04: rd_data = od_mask;
            7'h05: rd_data = xbar_sel[7:0];
            7'h06: rd_data = xbar_sel[15:8];
            7'h07: rd_data = xbar_sel[23:16];
            7'h08: rd_data = xbar_sel[31:24];
            7'h09: rd_data = sys_timer[7:0];
            7'h0A: rd_data = sys_timer[15:8];

            7'h10: rd_data = l0_cfg;
            7'h11: rd_data = l0_in_sel;
            7'h12: rd_data = l0_div_int[7:0];
            7'h13: rd_data = l0_div_int[15:8];
            7'h14: rd_data = l0_div_frac;
            7'h15: rd_data = {2'b00, l0_imem_addr};
            7'h19: rd_data = l0_rx_data;
            7'h1A: rd_data = l0_crc[7:0];
            7'h1B: rd_data = l0_crc[15:8];
            7'h1C: rd_data = {2'b00, l0_pc};
            7'h1D: rd_data = l0_x;
            7'h1E: rd_data = l0_y;
            7'h1F: rd_data = {l0_rx_cnt, l0_tx_cnt};

            7'h20: rd_data = l1_cfg;
            7'h21: rd_data = l1_in_sel;
            7'h22: rd_data = l1_div_int[7:0];
            7'h23: rd_data = l1_div_int[15:8];
            7'h24: rd_data = l1_div_frac;
            7'h25: rd_data = {2'b00, l1_imem_addr};
            7'h29: rd_data = l1_rx_data;
            7'h2A: rd_data = l1_crc[7:0];
            7'h2B: rd_data = l1_crc[15:8];
            7'h2C: rd_data = {2'b00, l1_pc};
            7'h2D: rd_data = l1_x;
            7'h2E: rd_data = l1_y;
            7'h2F: rd_data = {l1_rx_cnt, l1_tx_cnt};

            default: rd_data = 8'h00;
        endcase
    end

    // -----------------------------------------------------------------------
    // Dedicated Output Pins
    // -----------------------------------------------------------------------
    wire irq_n = ~((l0_irq & l0_cfg[6]) | (l1_irq & l1_cfg[6]));

    assign uo_out = {
        l1_out_val[1:0],
        l0_out_val[1:0],
        l1_irq,
        l0_irq,
        irq_n,
        spi_miso
    };

    // Suppress unused input lint warning
    wire _unused = &{ena, 1'b0};

endmodule
