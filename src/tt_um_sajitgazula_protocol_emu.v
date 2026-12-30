/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Top module: Dual-Lane Protocol Synthesis Engine (v3-peak)
 * Target: Tiny Tapeout IHP sg13cmos5l, 8x4 tiles (1724.16 x 710.64 um), 60 MHz
 *
 * Clock domain: single 60 MHz `clk` (external SPI & pad inputs synchronized internally)
 * Reset contract: active-low async `rst_n` + 2-FF `rst_sync_n`; `uio_oe` clamped with
 *   both `rst_n` and `rst_sync_n` (`uio_oe == pad_oe & {8{rst_n & rst_sync_n}}`).
 * Foundry SRAM macros (2.5 KB total, strictly M1-M4, single right-edge X column):
 *   - u_sram_l0   : RM_IHPSG13_1P_512x16_c2_bm_bist  (Lane 0 IMEM, 512 x 16)
 *   - u_sram_l1   : RM_IHPSG13_1P_512x16_c2_bm_bist  (Lane 1 IMEM, 512 x 16)
 *   - u_sram_tape : RM_IHPSG13_1P_256x16_c2_bm_bist  (Shared RLE Capture/Replay Tape)
 *   All SRAM inputs are registered inside `sram_subsystem.v`. `A_DLY = 1'b1`, `A_BM = 16'hFFFF`,
 *   all BIST pins tied to 0.
 * `ena` contract: ignored (power-gating handled by Tiny Tapeout wrapper mux).
 * Epistemic notice: Unfabricated ASIC; see EVIDENCE_LEDGER.md for verification status.
 */

`default_nettype none

module tt_um_sajitgazula_protocol_emu (
    input  wire [7:0] ui_in,    // [0]=SPI_CS_N, [1]=SPI_SCLK, [2]=SPI_MOSI, [7:3]=EXT_IN[4:0]
    output wire [7:0] uo_out,   // [0]=SPI_MISO, [1]=IRQ_N, [2]=L0_IRQ, [3]=L1_IRQ, [7:4]={L1[1:0],L0[1:0]}
    input  wire [7:0] uio_in,   // Bidirectional input path
    output wire [7:0] uio_out,  // Bidirectional output path (registered)
    output wire [7:0] uio_oe,   // Bidirectional output enable (registered + raw/sync reset clamp)
    input  wire       ena,      // Ignored per TT mux contract
    input  wire       clk,      // 60 MHz system clock
    input  wire       rst_n     // Active-low async reset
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
    // SPI Host Loader (hardened: CS_n abort + >=8-clk host_ready holdoff)
    // -----------------------------------------------------------------------
    wire       rst_sync_n;
    wire       host_ready;
    wire [3:0] cs_high_cnt;
    wire       wr_en;
    wire [6:0] wr_addr;
    wire [7:0] wr_data;
    wire [6:0] rd_addr;
    reg  [7:0] rd_data;
    wire       l0_rx_pop;
    wire       l1_rx_pop;
    wire       tape_rd_adv;
    wire       spi_miso;

    spi_loader u_spi (
        .clk         (clk),
        .rst_n       (rst_n),
        .rst_sync_n  (rst_sync_n),
        .spi_cs_n    (ui_in[0]),
        .spi_sclk    (ui_in[1]),
        .spi_mosi    (ui_in[2]),
        .spi_miso    (spi_miso),
        .host_ready  (host_ready),
        .cs_high_cnt (cs_high_cnt),
        .wr_en       (wr_en),
        .wr_addr     (wr_addr),
        .wr_data     (wr_data),
        .rd_addr     (rd_addr),
        .rd_data     (rd_data),
        .l0_rx_pop   (l0_rx_pop),
        .l1_rx_pop   (l1_rx_pop),
        .tape_rd_adv (tape_rd_adv)
    );

    // -----------------------------------------------------------------------
    // Global, Lane, Crossbar, Reflex & Tape Configuration Registers
    // -----------------------------------------------------------------------
    reg [1:0]  global_en;
    reg [7:0]  od_mask;
    reg [31:0] xbar_sel;
    reg [15:0] pin_owner;
    reg [7:0]  config_err;

    reg [7:0]  l0_cfg, l0_cfg2, l0_in_sel;
    reg [15:0] l0_div_int;
    reg [7:0]  l0_div_frac;
    reg [8:0]  l0_imem_addr;
    reg [7:0]  l0_imem_lo;
    reg [5:0]  l0_lct_ptr;

    reg [7:0]  l1_cfg, l1_cfg2, l1_in_sel;
    reg [15:0] l1_div_int;
    reg [7:0]  l1_div_frac;
    reg [8:0]  l1_imem_addr;
    reg [7:0]  l1_imem_lo;
    reg [5:0]  l1_lct_ptr;

    reg [7:0]  reflex_cfg0, reflex_cfg1;

    reg [7:0]  tape_ctrl;      // [1:0]=mode, [2]=arm, [3]=wrap
    reg [9:0]  tape_ptr;
    reg [7:0]  tape_lo_stage;
    reg [7:0]  tape_div;

    // Dedicated CMD_STROBE (0x0B) — completely decoupled from GLOBAL_EN (0x00)
    wire cmd_strobe_wr  = wr_en && (wr_addr == 7'h0B);
    wire l0_soft_rst    = cmd_strobe_wr && wr_data[0];
    wire l1_soft_rst    = cmd_strobe_wr && wr_data[1];
    wire l0_irq_clr     = cmd_strobe_wr && wr_data[2];
    wire l1_irq_clr     = cmd_strobe_wr && wr_data[3];
    wire l0_fifo_clr    = cmd_strobe_wr && wr_data[4];
    wire l1_fifo_clr    = cmd_strobe_wr && wr_data[5];
    wire tape_clr       = cmd_strobe_wr && wr_data[6];
    wire fifo_fault_clr = cmd_strobe_wr && wr_data[7];

    wire l0_run = global_en[0] | l0_cfg[0];
    wire l1_run = global_en[1] | l1_cfg[0];

    wire l0_imem_wr_en  = wr_en && (wr_addr == 7'h17);
    wire l1_imem_wr_en  = wr_en && (wr_addr == 7'h27);
    wire l0_tx_push     = wr_en && (wr_addr == 7'h18);
    wire l1_tx_push     = wr_en && (wr_addr == 7'h28);
    wire l0_lct_wr_raw  = wr_en && (wr_addr == 7'h37);
    wire l1_lct_wr_raw  = wr_en && (wr_addr == 7'h3D);
    wire l0_lct_wr_en   = l0_lct_wr_raw && !l0_run;
    wire l1_lct_wr_en   = l1_lct_wr_raw && !l1_run;
    wire tape_wr_hi      = wr_en && (wr_addr == 7'h56);
    wire tape_ptr_wr     = wr_en && ((wr_addr == 7'h53) || (wr_addr == 7'h54));
    wire tape_rd_pref    = (tape_ptr_wr || tape_rd_adv) && (tape_ctrl[1:0] == 2'b00);
    wire [9:0] tape_next_ptr = tape_rd_adv ? (tape_ptr + 10'd1) :
                               (wr_en && (wr_addr == 7'h53)) ? {tape_ptr[9:8], wr_data} :
                               (wr_en && (wr_addr == 7'h54)) ? {wr_data[1:0], tape_ptr[7:0]} :
                               tape_ptr;

    // Submodule feedback flags feeding CONFIG_ERR
    wire l0_imem_err, l1_imem_err, tape_err, owner_clash;
    wire l0_invalid_op, l1_invalid_op;
    wire l0_tx_ovf, l0_tx_uvf, l0_rx_ovf, l0_rx_uvf;
    wire l1_tx_ovf, l1_tx_uvf, l1_rx_ovf, l1_rx_uvf;

    wire any_fifo_fault = l0_tx_ovf | l0_tx_uvf | l0_rx_ovf | l0_rx_uvf |
                          l1_tx_ovf | l1_tx_uvf | l1_rx_ovf | l1_rx_uvf;

    wire cfg2_fjoin_wr_l0_err = wr_en && (wr_addr == 7'h34) && l0_run && (wr_data[3:2] != l0_cfg2[3:2]);
    wire cfg2_fjoin_wr_l1_err = wr_en && (wr_addr == 7'h35) && l1_run && (wr_data[3:2] != l1_cfg2[3:2]);
    wire cfg_err_w1c          = wr_en && (wr_addr == 7'h0C);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            global_en     <= 2'b00;
            od_mask       <= 8'h00;
            xbar_sel      <= {4'd7, 4'd6, 4'd5, 4'd4, 4'd3, 4'd2, 4'd1, 4'd0};
            pin_owner     <= 16'hAA55; // uio[3:0]=Lane0 (01), uio[7:4]=Lane1 (10)
            config_err    <= 8'h00;
            l0_cfg        <= 8'h40;    // IRQ_EN default 1
            l0_cfg2       <= 8'h00;
            l0_in_sel     <= 8'h10;    // in0=uio0, in1=uio1
            l0_div_int    <= 16'd1;
            l0_div_frac   <= 8'd0;
            l0_imem_addr  <= 9'd0;
            l0_imem_lo    <= 8'h00;
            l0_lct_ptr    <= 6'd0;
            l1_cfg        <= 8'h40;
            l1_cfg2       <= 8'h00;
            l1_in_sel     <= 8'h54;    // in0=uio4, in1=uio5
            l1_div_int    <= 16'd1;
            l1_div_frac   <= 8'd0;
            l1_imem_addr  <= 9'd0;
            l1_imem_lo    <= 8'h00;
            l1_lct_ptr    <= 6'd0;
            reflex_cfg0   <= 8'h00;
            reflex_cfg1   <= 8'h00;
            tape_ctrl     <= 8'h00;
            tape_ptr      <= 10'd0;
            tape_lo_stage <= 8'h00;
            tape_div      <= 8'd0;
        end else begin
            // Sticky CONFIG_ERR updates (W1C cleared, new hardware faults win)
            if (cfg_err_w1c) begin
                config_err <= config_err & ~wr_data;
            end
            if (l0_imem_err)                                  config_err[0] <= 1'b1;
            if (l1_imem_err)                                  config_err[1] <= 1'b1;
            if (tape_err)                                     config_err[2] <= 1'b1;
            if (cfg2_fjoin_wr_l0_err || cfg2_fjoin_wr_l1_err) config_err[3] <= 1'b1;
            if (owner_clash)                                  config_err[4] <= 1'b1;
            if (any_fifo_fault)                               config_err[5] <= 1'b1;
            if (l0_invalid_op || (l0_lct_wr_raw && l0_run))   config_err[6] <= 1'b1;
            if (l1_invalid_op || (l1_lct_wr_raw && l1_run))   config_err[7] <= 1'b1;

            if (tape_rd_adv) begin
                tape_ptr <= tape_ptr + 10'd1;
            end

            if (wr_en) begin
                case (wr_addr)
                    7'h00: global_en          <= wr_data[1:0];
                    7'h04: od_mask            <= wr_data;
                    7'h05: xbar_sel[7:0]      <= wr_data;
                    7'h06: xbar_sel[15:8]     <= wr_data;
                    7'h07: xbar_sel[23:16]    <= wr_data;
                    7'h08: xbar_sel[31:24]    <= wr_data;
                    7'h0D: pin_owner[7:0]     <= wr_data;
                    7'h0E: pin_owner[15:8]    <= wr_data;

                    7'h10: l0_cfg             <= wr_data;
                    7'h11: l0_in_sel          <= wr_data;
                    7'h12: l0_div_int[7:0]    <= wr_data;
                    7'h13: l0_div_int[15:8]   <= wr_data;
                    7'h14: l0_div_frac        <= wr_data;
                    7'h15: l0_imem_addr[7:0]  <= wr_data;
                    7'h16: l0_imem_lo         <= wr_data;
                    7'h17: l0_imem_addr       <= l0_imem_addr + 9'd1;

                    7'h20: l1_cfg             <= wr_data;
                    7'h21: l1_in_sel          <= wr_data;
                    7'h22: l1_div_int[7:0]    <= wr_data;
                    7'h23: l1_div_int[15:8]   <= wr_data;
                    7'h24: l1_div_frac        <= wr_data;
                    7'h25: l1_imem_addr[7:0]  <= wr_data;
                    7'h26: l1_imem_lo         <= wr_data;
                    7'h27: l1_imem_addr       <= l1_imem_addr + 9'd1;

                    7'h30: l0_imem_addr[8]    <= wr_data[0];
                    7'h31: l1_imem_addr[8]    <= wr_data[0];
                    7'h34: begin
                        l0_cfg2[1:0] <= wr_data[1:0];
                        l0_cfg2[7:4] <= wr_data[7:4];
                        if (!l0_run) l0_cfg2[3:2] <= wr_data[3:2];
                    end
                    7'h35: begin
                        l1_cfg2[1:0] <= wr_data[1:0];
                        l1_cfg2[7:4] <= wr_data[7:4];
                        if (!l1_run) l1_cfg2[3:2] <= wr_data[3:2];
                    end
                    7'h36: l0_lct_ptr         <= wr_data[5:0];
                    7'h37: if (!l0_run) l0_lct_ptr <= l0_lct_ptr + 6'd1;
                    7'h3C: l1_lct_ptr         <= wr_data[5:0];
                    7'h3D: if (!l1_run) l1_lct_ptr <= l1_lct_ptr + 6'd1;

                    7'h4C: reflex_cfg0        <= wr_data;
                    7'h4D: reflex_cfg1        <= wr_data;
                    7'h52: tape_ctrl          <= wr_data;
                    7'h53: tape_ptr[7:0]      <= wr_data;
                    7'h54: tape_ptr[9:8]      <= wr_data[1:0];
                    7'h55: tape_lo_stage      <= wr_data;
                    7'h56: tape_ptr           <= tape_ptr + 10'd1;
                    7'h57: tape_div           <= wr_data;
                    default: ;
                endcase
            end
        end
    end

    // -----------------------------------------------------------------------
    // Interconnect Wires
    // -----------------------------------------------------------------------
    wire [3:0]  l0_out_val, l0_out_oe, l1_out_val, l1_out_oe;
    wire        l0_in0, l0_in1, l0_sync_in;
    wire        l1_in0, l1_in1, l1_sync_in;
    wire [7:0]  bus_sync_in;
    wire        ext_rise_evt, ext_fall_evt;
    wire        l0_sync_pulse, l1_sync_pulse;
    wire        l0_irq, l1_irq;
    wire        l0_crc_match, l1_crc_match;
    wire        l0_reflex_trig, l0_reflex_ts, l1_reflex_trig, l1_reflex_ts;
    wire        raw_tape_start, tape_stop_trig;

    wire [7:0]  l0_rx_data, l1_rx_data;
    wire [7:0]  l0_lct_rd, l1_lct_rd;
    wire        l0_tx_full, l0_tx_empty, l0_rx_full, l0_rx_empty;
    wire        l1_tx_full, l1_tx_empty, l1_rx_full, l1_rx_empty;
    wire [4:0]  l0_tx_cnt, l0_rx_cnt, l1_tx_cnt, l1_rx_cnt;
    wire [31:0] l0_crc, l1_crc;
    wire [8:0]  l0_pc, l1_pc;
    wire        l0_ir_valid, l1_ir_valid;
    wire        l0_stalled, l1_stalled;
    wire        l0_wait_at_act, l1_wait_at_act;
    wire [7:0]  l0_x, l0_y, l1_x, l1_y;
    wire [15:0] l0_ts_cap, l1_ts_cap;
    wire [15:0] l0_wait_at, l1_wait_at;

    wire        l0_fetch_ren, l1_fetch_ren;
    wire [8:0]  l0_fetch_addr, l1_fetch_addr;
    wire        l0_dout_valid, l1_dout_valid;

    // Registered SRAM control wires
    wire        sram_l0_men, sram_l0_wen, sram_l0_ren;
    wire [8:0]  sram_l0_addr;
    wire [15:0] sram_l0_din, sram_l0_dout;

    wire        sram_l1_men, sram_l1_wen, sram_l1_ren;
    wire [8:0]  sram_l1_addr;
    wire [15:0] sram_l1_din, sram_l1_dout;

    wire        sram_tape_men, sram_tape_wen, sram_tape_ren;
    wire [7:0]  sram_tape_addr;
    wire [15:0] sram_tape_din, sram_tape_dout;

    wire [15:0] tape_host_rd_buf;
    wire [7:0]  tape_ptr_status, tape_last_addr;
    wire        tape_full, tape_active;
    wire [7:0]  tape_out_val;
    wire        tape_out_oe;

    wire eff_tape_start = (reflex_cfg1[2:0] == 3'd0) ? 1'b1 : raw_tape_start;

    // -----------------------------------------------------------------------
    // 0-Cycle Autonomous Inter-Lane Reflex Crossbar
    // -----------------------------------------------------------------------
    reflex_crossbar u_reflex (
        .reflex_cfg0     (reflex_cfg0),
        .reflex_cfg1     (reflex_cfg1),
        .l0_irq          (l0_irq),
        .l1_irq          (l1_irq),
        .l0_crc_match    (l0_crc_match),
        .l1_crc_match    (l1_crc_match),
        .ext_rise        (ext_rise_evt),
        .ext_fall        (ext_fall_evt),
        .l0_sync_evt     (l0_sync_pulse),
        .l1_sync_evt     (l1_sync_pulse),
        .l0_reflex_trig  (l0_reflex_trig),
        .l0_reflex_ts    (l0_reflex_ts),
        .l1_reflex_trig  (l1_reflex_trig),
        .l1_reflex_ts    (l1_reflex_ts),
        .tape_start_trig (raw_tape_start),
        .tape_stop_trig  (tape_stop_trig)
    );

    // -----------------------------------------------------------------------
    // Registered SRAM Arbiter + Shared Tape SRAM FSM
    // -----------------------------------------------------------------------
    sram_subsystem u_sram_ctrl (
        .clk              (clk),
        .rst_n            (rst_n),
        .l0_run           (l0_run),
        .l0_host_wr_en    (l0_imem_wr_en),
        .l0_host_wr_addr  (l0_imem_addr),
        .l0_host_wr_data  ({wr_data, l0_imem_lo}),
        .l0_fetch_ren     (l0_fetch_ren),
        .l0_fetch_addr    (l0_fetch_addr),
        .l0_imem_err      (l0_imem_err),
        .l1_run           (l1_run),
        .l1_host_wr_en    (l1_imem_wr_en),
        .l1_host_wr_addr  (l1_imem_addr),
        .l1_host_wr_data  ({wr_data, l1_imem_lo}),
        .l1_fetch_ren     (l1_fetch_ren),
        .l1_fetch_addr    (l1_fetch_addr),
        .l1_imem_err      (l1_imem_err),
        .sram_l0_men      (sram_l0_men),
        .sram_l0_wen      (sram_l0_wen),
        .sram_l0_ren      (sram_l0_ren),
        .sram_l0_addr     (sram_l0_addr),
        .sram_l0_din      (sram_l0_din),
        .l0_dout_valid    (l0_dout_valid),
        .sram_l1_men      (sram_l1_men),
        .sram_l1_wen      (sram_l1_wen),
        .sram_l1_ren      (sram_l1_ren),
        .sram_l1_addr     (sram_l1_addr),
        .sram_l1_din      (sram_l1_din),
        .l1_dout_valid    (l1_dout_valid),
        .tape_mode        (tape_ctrl[1:0]),
        .tape_arm         (tape_ctrl[2]),
        .tape_wrap        (tape_ctrl[3]),
        .tape_clr         (tape_clr),
        .tape_div         (tape_div),
        .tape_start_trig  (eff_tape_start),
        .tape_stop_trig   (tape_stop_trig),
        .tape_host_wr_en  (tape_wr_hi),
        .tape_host_rd_req (tape_rd_pref),
        .tape_host_addr   (tape_wr_hi ? tape_ptr[7:0] : tape_next_ptr[7:0]),
        .tape_host_din    ({wr_data, tape_lo_stage}),
        .bus_sync_in      (bus_sync_in),
        .tape_dout        (sram_tape_dout),
        .tape_host_rd_buf (tape_host_rd_buf),
        .tape_ptr_status  (tape_ptr_status),
        .tape_last_addr   (tape_last_addr),
        .tape_full        (tape_full),
        .tape_active      (tape_active),
        .tape_err         (tape_err),
        .tape_out_val     (tape_out_val),
        .tape_out_oe      (tape_out_oe),
        .sram_tape_men    (sram_tape_men),
        .sram_tape_wen    (sram_tape_wen),
        .sram_tape_ren    (sram_tape_ren),
        .sram_tape_addr   (sram_tape_addr),
        .sram_tape_din    (sram_tape_din)
    );

    // -----------------------------------------------------------------------
    // Foundry SRAM Macros (2.5 KB total, single right-edge X column for clean M4 routing)
    // -----------------------------------------------------------------------
    RM_IHPSG13_1P_512x16_c2_bm_bist u_sram_l0 (
        .A_CLK       (clk),
        .A_MEN       (sram_l0_men),
        .A_WEN       (sram_l0_wen),
        .A_REN       (sram_l0_ren),
        .A_ADDR      (sram_l0_addr),
        .A_DIN       (sram_l0_din),
        .A_DLY       (1'b1),
        .A_DOUT      (sram_l0_dout),
        .A_BM        (16'hFFFF),
        .A_BIST_CLK  (1'b0),
        .A_BIST_EN   (1'b0),
        .A_BIST_MEN  (1'b0),
        .A_BIST_WEN  (1'b0),
        .A_BIST_REN  (1'b0),
        .A_BIST_ADDR (9'd0),
        .A_BIST_DIN  (16'h0000),
        .A_BIST_BM   (16'h0000)
    );

    RM_IHPSG13_1P_512x16_c2_bm_bist u_sram_l1 (
        .A_CLK       (clk),
        .A_MEN       (sram_l1_men),
        .A_WEN       (sram_l1_wen),
        .A_REN       (sram_l1_ren),
        .A_ADDR      (sram_l1_addr),
        .A_DIN       (sram_l1_din),
        .A_DLY       (1'b1),
        .A_DOUT      (sram_l1_dout),
        .A_BM        (16'hFFFF),
        .A_BIST_CLK  (1'b0),
        .A_BIST_EN   (1'b0),
        .A_BIST_MEN  (1'b0),
        .A_BIST_WEN  (1'b0),
        .A_BIST_REN  (1'b0),
        .A_BIST_ADDR (9'd0),
        .A_BIST_DIN  (16'h0000),
        .A_BIST_BM   (16'h0000)
    );

    RM_IHPSG13_1P_256x16_c2_bm_bist u_sram_tape (
        .A_CLK       (clk),
        .A_MEN       (sram_tape_men),
        .A_WEN       (sram_tape_wen),
        .A_REN       (sram_tape_ren),
        .A_ADDR      (sram_tape_addr),
        .A_DIN       (sram_tape_din),
        .A_DLY       (1'b1),
        .A_DOUT      (sram_tape_dout),
        .A_BM        (16'hFFFF),
        .A_BIST_CLK  (1'b0),
        .A_BIST_EN   (1'b0),
        .A_BIST_MEN  (1'b0),
        .A_BIST_WEN  (1'b0),
        .A_BIST_REN  (1'b0),
        .A_BIST_ADDR (8'd0),
        .A_BIST_DIN  (16'h0000),
        .A_BIST_BM   (16'h0000)
    );

    // -----------------------------------------------------------------------
    // Pin Crossbar (registered pad_out/pad_oe + raw/sync OD reset clamp + PIN_OWNER)
    // -----------------------------------------------------------------------
    pin_crossbar u_xbar (
        .clk            (clk),
        .rst_n          (rst_n),
        .rst_sync_n     (rst_sync_n),
        .uio_in         (uio_in),
        .ext_in         (ui_in[7:3]),
        .uio_out        (uio_out),
        .uio_oe         (uio_oe),
        .od_mask        (od_mask),
        .xbar_sel       (xbar_sel),
        .pin_owner      (pin_owner),
        .owner_clash    (owner_clash),
        .l0_out_val     (l0_out_val),
        .l0_out_oe      (l0_out_oe),
        .l1_out_val     (l1_out_val),
        .l1_out_oe      (l1_out_oe),
        .tape_out_val   (tape_out_val),
        .tape_out_oe    (tape_out_oe),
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
        .l1_sync_in     (l1_sync_in),
        .bus_sync_in    (bus_sync_in),
        .ext_rise_evt   (ext_rise_evt),
        .ext_fall_evt   (ext_fall_evt)
    );

    // -----------------------------------------------------------------------
    // Dual Protocol Lanes (registered IR, 512x16 SRAM backend, LCT, CDR, CRC-32)
    // -----------------------------------------------------------------------
    protocol_lane u_lane0 (
        .clk                (clk),
        .rst_n              (rst_n),
        .lane_en            (l0_run),
        .soft_rst           (l0_soft_rst),
        .fifo_clr           (l0_fifo_clr),
        .fifo_fault_clr     (fifo_fault_clr),
        .irq_clr            (l0_irq_clr),
        .shift_out_msb      (l0_cfg[1]),
        .shift_in_msb       (l0_cfg[2]),
        .crc_mode           ({l0_cfg[7], l0_cfg[5:4]}),
        .lct_en             (l0_cfg2[0]),
        .cdr_en             (l0_cfg2[1]),
        .fjoin_tx           (l0_cfg2[2]),
        .fjoin_rx           (l0_cfg2[3]),
        .div_int            (l0_div_int),
        .div_frac           (l0_div_frac),
        .sys_timer          (sys_timer),
        .wait_at_wr_lo      (wr_en && (wr_addr == 7'h4E)),
        .wait_at_wr_hi      (wr_en && (wr_addr == 7'h4F)),
        .wait_at_wr_data    (wr_data),
        .fetch_ren          (l0_fetch_ren),
        .fetch_addr         (l0_fetch_addr),
        .imem_dout          (sram_l0_dout),
        .imem_dout_valid    (l0_dout_valid),
        .lct_wr_en          (l0_lct_wr_en),
        .lct_ptr            (l0_lct_ptr),
        .lct_wr_data        (wr_data),
        .lct_rd_data        (l0_lct_rd),
        .tx_fifo_wr_en      (l0_tx_push),
        .tx_fifo_wr_data    (wr_data),
        .rx_fifo_rd_en      (l0_rx_pop),
        .rx_fifo_rd_data    (l0_rx_data),
        .in0                (l0_in0),
        .in1                (l0_in1),
        .sync_in            (l0_sync_in),
        .out_val            (l0_out_val),
        .out_oe             (l0_out_oe),
        .peer_irq           (l1_irq),
        .peer_sync_in       (l1_sync_pulse),
        .reflex_trig        (l0_reflex_trig),
        .reflex_to_ts       (l0_reflex_ts),
        .peer_sync_pulse    (l0_sync_pulse),
        .irq_flag           (l0_irq),
        .tx_full            (l0_tx_full),
        .tx_empty           (l0_tx_empty),
        .rx_full            (l0_rx_full),
        .rx_empty           (l0_rx_empty),
        .tx_count           (l0_tx_cnt),
        .rx_count           (l0_rx_cnt),
        .tx_ovf             (l0_tx_ovf),
        .tx_uvf             (l0_tx_uvf),
        .rx_ovf             (l0_rx_ovf),
        .rx_uvf             (l0_rx_uvf),
        .crc_out            (l0_crc),
        .crc_match          (l0_crc_match),
        .pc_out             (l0_pc),
        .ir_valid_out       (l0_ir_valid),
        .stalled_out        (l0_stalled),
        .wait_at_active_out (l0_wait_at_act),
        .reg_x_out          (l0_x),
        .reg_y_out          (l0_y),
        .ts_cap_out         (l0_ts_cap),
        .wait_at_out        (l0_wait_at),
        .invalid_op_err     (l0_invalid_op)
    );

    protocol_lane u_lane1 (
        .clk                (clk),
        .rst_n              (rst_n),
        .lane_en            (l1_run),
        .soft_rst           (l1_soft_rst),
        .fifo_clr           (l1_fifo_clr),
        .fifo_fault_clr     (fifo_fault_clr),
        .irq_clr            (l1_irq_clr),
        .shift_out_msb      (l1_cfg[1]),
        .shift_in_msb       (l1_cfg[2]),
        .crc_mode           ({l1_cfg[7], l1_cfg[5:4]}),
        .lct_en             (l1_cfg2[0]),
        .cdr_en             (l1_cfg2[1]),
        .fjoin_tx           (l1_cfg2[2]),
        .fjoin_rx           (l1_cfg2[3]),
        .div_int            (l1_div_int),
        .div_frac           (l1_div_frac),
        .sys_timer          (sys_timer),
        .wait_at_wr_lo      (wr_en && (wr_addr == 7'h50)),
        .wait_at_wr_hi      (wr_en && (wr_addr == 7'h51)),
        .wait_at_wr_data    (wr_data),
        .fetch_ren          (l1_fetch_ren),
        .fetch_addr         (l1_fetch_addr),
        .imem_dout          (sram_l1_dout),
        .imem_dout_valid    (l1_dout_valid),
        .lct_wr_en          (l1_lct_wr_en),
        .lct_ptr            (l1_lct_ptr),
        .lct_wr_data        (wr_data),
        .lct_rd_data        (l1_lct_rd),
        .tx_fifo_wr_en      (l1_tx_push),
        .tx_fifo_wr_data    (wr_data),
        .rx_fifo_rd_en      (l1_rx_pop),
        .rx_fifo_rd_data    (l1_rx_data),
        .in0                (l1_in0),
        .in1                (l1_in1),
        .sync_in            (l1_sync_in),
        .out_val            (l1_out_val),
        .out_oe             (l1_out_oe),
        .peer_irq           (l0_irq),
        .peer_sync_in       (l0_sync_pulse),
        .reflex_trig        (l1_reflex_trig),
        .reflex_to_ts       (l1_reflex_ts),
        .peer_sync_pulse    (l1_sync_pulse),
        .irq_flag           (l1_irq),
        .tx_full            (l1_tx_full),
        .tx_empty           (l1_tx_empty),
        .rx_full            (l1_rx_full),
        .rx_empty           (l1_rx_empty),
        .tx_count           (l1_tx_cnt),
        .rx_count           (l1_rx_cnt),
        .tx_ovf             (l1_tx_ovf),
        .tx_uvf             (l1_tx_uvf),
        .rx_ovf             (l1_rx_ovf),
        .rx_uvf             (l1_rx_uvf),
        .crc_out            (l1_crc),
        .crc_match          (l1_crc_match),
        .pc_out             (l1_pc),
        .ir_valid_out       (l1_ir_valid),
        .stalled_out        (l1_stalled),
        .wait_at_active_out (l1_wait_at_act),
        .reg_x_out          (l1_x),
        .reg_y_out          (l1_y),
        .ts_cap_out         (l1_ts_cap),
        .wait_at_out        (l1_wait_at),
        .invalid_op_err     (l1_invalid_op)
    );

    // -----------------------------------------------------------------------
    // Readback Mux (hierarchical per-bank 8-bit sub-muxes -> 6:1 page select
    // to localize routing and minimize top-level wire congestion)
    // -----------------------------------------------------------------------
    reg [7:0] rd_page0, rd_page1, rd_page2, rd_page3, rd_page4, rd_page5;

    always @(*) begin
        case (rd_addr[3:0])
            4'h0: rd_page0 = {6'b000000, global_en};
            4'h1: rd_page0 = {l1_rx_empty, l1_rx_full, l1_tx_empty, l1_tx_full,
                              l0_rx_empty, l0_rx_full, l0_tx_empty, l0_tx_full};
            4'h2: rd_page0 = {2'b11, host_ready, tape_full, l1_run, l0_run, l1_irq, l0_irq}; // v3
            4'h3: rd_page0 = 8'hA6; // CHIP_ID v3
            4'h4: rd_page0 = od_mask;
            4'h5: rd_page0 = xbar_sel[7:0];
            4'h6: rd_page0 = xbar_sel[15:8];
            4'h7: rd_page0 = xbar_sel[23:16];
            4'h8: rd_page0 = xbar_sel[31:24];
            4'h9: rd_page0 = sys_timer[7:0];
            4'hA: rd_page0 = sys_timer[15:8];
            4'hB: rd_page0 = 8'h00; // CMD_STROBE write-only
            4'hC: rd_page0 = config_err;
            4'hD: rd_page0 = pin_owner[7:0];
            4'hE: rd_page0 = pin_owner[15:8];
            default: rd_page0 = 8'h00;
        endcase
    end

    always @(*) begin
        case (rd_addr[3:0])
            4'h0: rd_page1 = l0_cfg;
            4'h1: rd_page1 = l0_in_sel;
            4'h2: rd_page1 = l0_div_int[7:0];
            4'h3: rd_page1 = l0_div_int[15:8];
            4'h4: rd_page1 = l0_div_frac;
            4'h5: rd_page1 = l0_imem_addr[7:0];
            4'h9: rd_page1 = l0_rx_data;
            4'hA: rd_page1 = l0_crc[7:0];
            4'hB: rd_page1 = l0_crc[15:8];
            4'hC: rd_page1 = l0_pc[7:0];
            4'hD: rd_page1 = l0_x;
            4'hE: rd_page1 = l0_y;
            4'hF: rd_page1 = {l0_rx_cnt[3:0], l0_tx_cnt[3:0]};
            default: rd_page1 = 8'h00;
        endcase
    end

    always @(*) begin
        case (rd_addr[3:0])
            4'h0: rd_page2 = l1_cfg;
            4'h1: rd_page2 = l1_in_sel;
            4'h2: rd_page2 = l1_div_int[7:0];
            4'h3: rd_page2 = l1_div_int[15:8];
            4'h4: rd_page2 = l1_div_frac;
            4'h5: rd_page2 = l1_imem_addr[7:0];
            4'h9: rd_page2 = l1_rx_data;
            4'hA: rd_page2 = l1_crc[7:0];
            4'hB: rd_page2 = l1_crc[15:8];
            4'hC: rd_page2 = l1_pc[7:0];
            4'hD: rd_page2 = l1_x;
            4'hE: rd_page2 = l1_y;
            4'hF: rd_page2 = {l1_rx_cnt[3:0], l1_tx_cnt[3:0]};
            default: rd_page2 = 8'h00;
        endcase
    end

    always @(*) begin
        case (rd_addr[3:0])
            4'h0: rd_page3 = {7'd0, l0_imem_addr[8]};
            4'h1: rd_page3 = {7'd0, l1_imem_addr[8]};
            4'h2: rd_page3 = {l0_stalled, l0_wait_at_act, l0_cfg2[3], l0_cfg2[2], l0_cfg2[1], l0_cfg2[0], l0_ir_valid, l0_pc[8]};
            4'h3: rd_page3 = {l1_stalled, l1_wait_at_act, l1_cfg2[3], l1_cfg2[2], l1_cfg2[1], l1_cfg2[0], l1_ir_valid, l1_pc[8]};
            4'h4: rd_page3 = l0_cfg2;
            4'h5: rd_page3 = l1_cfg2;
            4'h6: rd_page3 = {2'b00, l0_lct_ptr};
            4'h7: rd_page3 = l0_lct_rd;
            4'h8: rd_page3 = 8'h50; // 'P'
            4'h9: rd_page3 = 8'h45; // 'E'
            4'hA: rd_page3 = 8'h33; // '3'
            4'hB: rd_page3 = 8'h00; // '\0' => magic 0x50453300
            4'hC: rd_page3 = {2'b00, l1_lct_ptr};
            4'hD: rd_page3 = l1_lct_rd;
            4'hE: rd_page3 = {l1_rx_uvf, l1_rx_ovf, l1_tx_uvf, l1_tx_ovf,
                              l0_rx_uvf, l0_rx_ovf, l0_tx_uvf, l0_tx_ovf};
            default: rd_page3 = {host_ready, 3'b000, cs_high_cnt};
        endcase
    end

    always @(*) begin
        case (rd_addr[3:0])
            4'h0: rd_page4 = l0_crc[7:0];
            4'h1: rd_page4 = l0_crc[15:8];
            4'h2: rd_page4 = l0_crc[23:16];
            4'h3: rd_page4 = l0_crc[31:24];
            4'h4: rd_page4 = l1_crc[7:0];
            4'h5: rd_page4 = l1_crc[15:8];
            4'h6: rd_page4 = l1_crc[23:16];
            4'h7: rd_page4 = l1_crc[31:24];
            4'h8: rd_page4 = {3'b000, l0_tx_cnt};
            4'h9: rd_page4 = {3'b000, l0_rx_cnt};
            4'hA: rd_page4 = {3'b000, l1_tx_cnt};
            4'hB: rd_page4 = {3'b000, l1_rx_cnt};
            4'hC: rd_page4 = reflex_cfg0;
            4'hD: rd_page4 = reflex_cfg1;
            4'hE: rd_page4 = l0_wait_at[7:0];
            default: rd_page4 = l0_wait_at[15:8];
        endcase
    end

    always @(*) begin
        case (rd_addr[3:0])
            4'h0: rd_page5 = l1_wait_at[7:0];
            4'h1: rd_page5 = l1_wait_at[15:8];
            4'h2: rd_page5 = tape_ctrl;
            4'h3: rd_page5 = tape_ptr_status;
            4'h4: rd_page5 = {tape_full, tape_active, tape_ctrl[2], 5'b00000};
            4'h5: rd_page5 = tape_host_rd_buf[7:0];
            4'h6: rd_page5 = tape_host_rd_buf[15:8];
            4'h7: rd_page5 = tape_div;
            4'h8: rd_page5 = tape_last_addr;
            4'h9: rd_page5 = 8'h00; // upper bits [9:8] unused for 256x16 Tape SRAM
            4'hA: rd_page5 = l0_ts_cap[7:0];
            4'hB: rd_page5 = l0_ts_cap[15:8];
            4'hC: rd_page5 = l1_ts_cap[7:0];
            4'hD: rd_page5 = l1_ts_cap[15:8];
            default: rd_page5 = 8'h00;
        endcase
    end

    always @(*) begin
        case (rd_addr[6:4])
            3'd0: rd_data = rd_page0;
            3'd1: rd_data = rd_page1;
            3'd2: rd_data = rd_page2;
            3'd3: rd_data = rd_page3;
            3'd4: rd_data = rd_page4;
            3'd5: rd_data = rd_page5;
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

    wire _unused = &{ena, 1'b0};

endmodule
