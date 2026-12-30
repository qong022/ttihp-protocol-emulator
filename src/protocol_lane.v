/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Module: protocol_lane (v3-peak)
 * Clock domain: single 60 MHz `clk`
 * Reset contract: active-low async `rst_n` resets ALL registers (PC, IR, prefetch queue,
 *   timers, shifters, CRC-32, LCT/LCODE state, TS/WAIT_AT, outputs, IRQ, FIFO pair).
 *   `soft_rst` synchronously resets execution state (keeping IMEM SRAM & LCT tables intact).
 * Invariants:
 *   - 512 x 16-bit instruction memory backed by external foundry SRAM macro (`u_sram_l0`/`l1`)
 *     via registered inputs in `sram_subsystem.v`.
 *   - 2-entry instruction prefetch queue + registered `IR`:
 *       * Sequential instructions & inline delays: 1.0 CPI (zero bubbles).
 *       * Lane start (0 -> 1) and taken JMP/JMP9: exact 2-clk deterministic fetch bubble.
 *   - 16-bit ISA:
 *       0x0 NOP, 0x1 WAIT, 0x2 SET, 0x3 OUT, 0x4 IN, 0x5 PUSH, 0x6 PULL,
 *       0x7 JMP (6-bit 0..63), 0x8 MOV, 0x9 LDI, 0xA CRC (7 modes incl. CRC-32),
 *       0xB IRQ, 0xC LCODE (incl. sub-ops 6=LCT_TX, 7=LCT_RX),
 *       0xD TS (incl. sub-op 7=LOAD_WAIT_AT), 0xE JMP9 (9-bit 0..511),
 *       0xF EXT (WAIT_AT_TIME, WAIT_AT_EDGE, WAIT_REFLEX, LCT_RST, WAIT_AT_ADD,
 *                PUSH_CRC_B2, PUSH_CRC_B3, LCT_STAT).
 *   - `peer_sync_pulse` is REGISTERED (fixing v2 combinational pulse hazard).
 *   - `lane_fifo_pair` supports split 8+8, `fjoin_tx` (16 TX), or `fjoin_rx` (16 RX).
 */

`default_nettype none

module protocol_lane (
    input  wire        clk,
    input  wire        rst_n,

    // Control & configuration
    input  wire        lane_en,
    input  wire        soft_rst,
    input  wire        fifo_clr,
    input  wire        fifo_fault_clr,
    input  wire        irq_clr,
    input  wire        shift_out_msb,
    input  wire        shift_in_msb,
    input  wire [2:0]  crc_mode,
    input  wire        lct_en,
    input  wire        cdr_en,
    input  wire        fjoin_tx,
    input  wire        fjoin_rx,
    input  wire [15:0] div_int,
    input  wire [7:0]  div_frac,
    input  wire [15:0] sys_timer,

    // External WAIT_AT target write from MMIO
    input  wire        wait_at_wr_lo,
    input  wire        wait_at_wr_hi,
    input  wire [7:0]  wait_at_wr_data,

    // External SRAM fetch port (512 x 16, registered downstream in sram_subsystem)
    output wire        fetch_ren,
    output wire [8:0]  fetch_addr,
    input  wire [15:0] imem_dout,
    input  wire        imem_dout_valid,

    // LCT host programming port
    input  wire        lct_wr_en,
    input  wire [5:0]  lct_ptr,
    input  wire [7:0]  lct_wr_data,
    output wire [7:0]  lct_rd_data,

    // Host TX FIFO write / RX FIFO read ports
    input  wire        tx_fifo_wr_en,
    input  wire [7:0]  tx_fifo_wr_data,
    input  wire        rx_fifo_rd_en,
    output wire [7:0]  rx_fifo_rd_data,

    // Crossbar pin I/O
    input  wire        in0,
    input  wire        in1,
    input  wire        sync_in,
    output reg  [3:0]  out_val,
    output reg  [3:0]  out_oe,

    // Inter-lane synchronization, Reflex & IRQ
    input  wire        peer_irq,
    input  wire        peer_sync_in,
    input  wire        reflex_trig,
    input  wire        reflex_to_ts,
    output reg         peer_sync_pulse,
    output reg         irq_flag,

    // Status & debug readback
    output wire        tx_full,
    output wire        tx_empty,
    output wire        rx_full,
    output wire        rx_empty,
    output wire [4:0]  tx_count,
    output wire [4:0]  rx_count,
    output wire        tx_ovf,
    output wire        tx_uvf,
    output wire        rx_ovf,
    output wire        rx_uvf,
    output wire [31:0] crc_out,
    output wire        crc_match,
    output wire [8:0]  pc_out,
    output wire        ir_valid_out,
    output wire        stalled_out,
    output wire        wait_at_active_out,
    output wire [7:0]  reg_x_out,
    output wire [7:0]  reg_y_out,
    output wire [15:0] ts_cap_out,
    output wire [15:0] wait_at_out,
    output reg         invalid_op_err
);

    // Opcodes (match docs/isa.md v3)
    localparam OP_NOP   = 4'h0;
    localparam OP_WAIT  = 4'h1;
    localparam OP_SET   = 4'h2;
    localparam OP_OUT   = 4'h3;
    localparam OP_IN    = 4'h4;
    localparam OP_PUSH  = 4'h5;
    localparam OP_PULL  = 4'h6;
    localparam OP_JMP   = 4'h7;
    localparam OP_MOV   = 4'h8;
    localparam OP_LDI   = 4'h9;
    localparam OP_CRC   = 4'hA;
    localparam OP_IRQ   = 4'hB;
    localparam OP_LCODE = 4'hC;
    localparam OP_TS    = 4'hD;
    localparam OP_JMP9  = 4'hE;
    localparam OP_EXT   = 4'hF;

    // -----------------------------------------------------------------------
    // Registered IR + 3-entry prefetch queue (512 x 16 SRAM backend)
    // -----------------------------------------------------------------------
    reg [15:0] ir;
    reg        ir_valid;
    reg [15:0] pbuf0, pbuf1, pbuf2;
    reg [1:0]  pbuf_cnt;     // 0, 1, 2, or 3
    reg [8:0]  fetch_pc;
    reg        good_d1;      // SRAM req sent last edge is on current epoch
    reg        good_d2;      // imem_dout valid THIS cycle is on current epoch

    // 4-entry zero-overhead loop history buffer (covers 1..5-inst tight loops at 0 bubbles)
    // Invariant: h_valid[k] => h_ir_k == imem[h_pc_k] (flushed on soft_rst / !lane_en;
    // host IMEM writes are strictly blocked while lane_en == 1).
    reg [3:0]  h_valid;
    reg [8:0]  h_pc0, h_pc1, h_pc2, h_pc3;
    reg [15:0] h_ir0, h_ir1, h_ir2, h_ir3;

    reg [8:0]  pc;
    reg [2:0]  delay_cnt;
    reg [15:0] int_cnt;
    reg [7:0]  frac_acc;
    reg [7:0]  osr;
    reg [3:0]  osr_cnt;
    reg [7:0]  isr;
    reg [3:0]  isr_cnt;
    reg [7:0]  reg_x;
    reg [7:0]  reg_y;
    reg [31:0] crc_reg;
    reg        peer_sync_latch;

    // Line-coding / bit-stuffing / LCT / timestamp / WAIT_AT state
    reg        nrzi_state;
    reg [2:0]  stuff_cnt;
    reg        manch_phase;
    reg        last_in_bit;
    reg [3:0]  lct_tx_state;
    reg [3:0]  lct_rx_state;
    reg        lct_tx_phase;
    reg        lct_err;
    reg [15:0] ts_cap;
    reg [15:0] wait_at_target;
    reg        wait_at_active;

    // Edge-history latches
    reg        prev_in0;
    reg        prev_in1;
    reg        prev_sync;
    reg        prev_peer_irq;
    reg        cdr_prev_in0;

    // -----------------------------------------------------------------------
    // Joinable FIFO Pair (16 x 8 backing store)
    // -----------------------------------------------------------------------
    reg        lane_rx_wr_en;
    reg [7:0]  lane_rx_wr_data;
    reg        lane_tx_rd_en;
    wire [7:0] lane_tx_rd_data;

    lane_fifo_pair u_fifos (
        .clk        (clk),
        .rst_n      (rst_n),
        .clear      (fifo_clr),
        .fault_clr  (fifo_fault_clr),
        .fjoin_tx   (fjoin_tx),
        .fjoin_rx   (fjoin_rx),
        .tx_wr_en   (tx_fifo_wr_en),
        .tx_wr_data (tx_fifo_wr_data),
        .tx_rd_en   (lane_tx_rd_en),
        .tx_rd_data (lane_tx_rd_data),
        .tx_full    (tx_full),
        .tx_empty   (tx_empty),
        .tx_count   (tx_count),
        .tx_ovf     (tx_ovf),
        .tx_uvf     (tx_uvf),
        .rx_wr_en   (lane_rx_wr_en),
        .rx_wr_data (lane_rx_wr_data),
        .rx_rd_en   (rx_fifo_rd_en),
        .rx_rd_data (rx_fifo_rd_data),
        .rx_full    (rx_full),
        .rx_empty   (rx_empty),
        .rx_count   (rx_count),
        .rx_ovf     (rx_ovf),
        .rx_uvf     (rx_uvf)
    );

    // -----------------------------------------------------------------------
    // Host-loadable LCT Lookup Table
    // -----------------------------------------------------------------------
    wire       lct_tx_sym = shift_out_msb ? osr[7] : osr[0];
    wire [8:0] op_cur     = ir[8:0];
    wire       lct_rx_sym = op_cur[0] ? in1 : in0;
    wire [7:0] lct_tx_ent;
    wire [7:0] lct_rx_ent;

    lct_unit u_lct (
        .clk          (clk),
        .rst_n        (rst_n),
        .host_rd_mode (!lane_en),
        .wr_en        (lct_wr_en),
        .ptr          (lct_ptr),
        .wr_data      (lct_wr_data),
        .rd_data      (lct_rd_data),
        .tx_state     (lct_tx_state),
        .tx_sym       (lct_tx_sym),
        .tx_entry     (lct_tx_ent),
        .rx_state     (lct_rx_state),
        .rx_sym       (lct_rx_sym),
        .rx_entry     (lct_rx_ent)
    );

    // -----------------------------------------------------------------------
    // Outputs
    // -----------------------------------------------------------------------
    assign crc_out            = crc_reg;
    assign crc_match          = (crc_mode == 3'b110) ? (crc_reg == 32'hDEBB20E3) :
                                (crc_mode == 3'b101) ? (crc_reg[15:0] == 16'hB001) :
                                (crc_mode == 3'b100) ? (crc_reg[4:0]  == 5'h06) :
                                                       (crc_reg[15:0] == 16'h0000);
    assign pc_out             = pc;
    assign ir_valid_out       = ir_valid;
    assign wait_at_active_out = wait_at_active;
    assign reg_x_out          = reg_x;
    assign reg_y_out          = reg_y;
    assign ts_cap_out         = ts_cap;
    assign wait_at_out        = wait_at_target;

    // -----------------------------------------------------------------------
    // Fractional clock divider (16.8 fixed point)
    // -----------------------------------------------------------------------
    wire        div_fast     = (div_int == 16'd0) && (div_frac == 8'd0);
    wire        tick         = lane_en && (div_fast || (int_cnt == 16'd0));
    wire [8:0]  frac_sum     = {1'b0, frac_acc} + {1'b0, div_frac};
    wire [15:0] eff_int      = (div_int == 16'd0) ? 16'd1 : div_int;
    wire [15:0] next_int_cnt = (eff_int - 16'd1) + {15'd0, frac_sum[8]};

    // Decode from registered IR
    wire [3:0] opcode = ir[15:12];
    wire [2:0] delay  = ir[11:9];
    wire [8:0] op     = ir[8:0];

    function [7:0] bit_rev8;
        input [7:0] d;
        begin
            bit_rev8 = {d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7]};
        end
    endfunction

    function [31:0] crc_init_for_mode;
        input [2:0] mode;
        begin
            case (mode)
                3'b001:  crc_init_for_mode = 32'h0000FFFF;
                3'b100:  crc_init_for_mode = 32'h0000001F;
                3'b101:  crc_init_for_mode = 32'h0000FFFF;
                3'b110:  crc_init_for_mode = 32'hFFFFFFFF;
                default: crc_init_for_mode = 32'h00000000;
            endcase
        end
    endfunction

    // 7-mode 1-cycle CRC engine
    wire [1:0]  crc_op_field  = op[8:7];
    wire [1:0]  crc_src_field = op[6:5];
    reg         crc_bit_in;
    reg [7:0]   crc_byte_in;
    wire [31:0] crc_next;

    always @(*) begin
        case (crc_src_field)
            2'd0:    crc_bit_in = shift_out_msb ? osr[7] : osr[0];
            2'd1:    crc_bit_in = shift_in_msb  ? isr[7] : isr[0];
            2'd2:    crc_bit_in = in0;
            default: crc_bit_in = in1;
        endcase
        case (crc_src_field)
            2'd0:    crc_byte_in = osr;
            2'd1:    crc_byte_in = isr;
            2'd2:    crc_byte_in = reg_x;
            default: crc_byte_in = reg_y;
        endcase
    end

    crc_unit u_crc (
        .crc_state (crc_reg),
        .crc_mode  (crc_mode),
        .crc_op    (crc_op_field),
        .bit_in    (crc_bit_in),
        .byte_in   (crc_byte_in),
        .crc_next  (crc_next)
    );

    // -----------------------------------------------------------------------
    // Combinational Execute Stage (runs only when `tick && ir_valid && delay==0`)
    // -----------------------------------------------------------------------
    reg [8:0]  next_pc;
    reg [2:0]  next_delay_cnt;
    reg [7:0]  next_osr;
    reg [3:0]  next_osr_cnt;
    reg [7:0]  next_isr;
    reg [3:0]  next_isr_cnt;
    reg [7:0]  next_x;
    reg [7:0]  next_y;
    reg [3:0]  next_out_val;
    reg [3:0]  next_out_oe;
    reg [31:0] next_crc;
    reg        next_irq;
    reg        next_peer_sync_latch;
    reg        next_peer_sync_pulse;
    reg        next_nrzi_state;
    reg [2:0]  next_stuff_cnt;
    reg        next_manch_phase;
    reg        next_last_in_bit;
    reg [3:0]  next_lct_tx_state;
    reg [3:0]  next_lct_rx_state;
    reg        next_lct_tx_phase;
    reg        next_lct_err;
    reg [15:0] next_ts_cap;
    reg [15:0] next_wait_at_target;
    reg        next_wait_at_active;
    reg        next_invalid_op;
    reg        stalled;
    reg        take_jmp_flag;

    assign stalled_out = stalled;

    // Temporaries (all defaulted at top of always @(*) -> zero latches)
    integer    i;
    reg        wait_pol, wait_edge, wait_cur, wait_prv, wait_cond;
    reg [3:0]  shift_cnt, in_bit_idx, raw_cnt;
    reg [4:0]  tmp_cnt5;
    reg [7:0]  osr_tmp, isr_tmp, shifted_val, in_word, status_byte, mov_src_val, mov_res, push_val;
    reg        last_bit, cur_bit, take_jmp;
    reg        lc_bit, lc_out, lc_in, lc_dec;
    reg [15:0] ts_delta;
    reg [15:0] timer_diff;
    reg        lct_out_bit;

    wire [8:0] pc_plus1 = pc + 9'd1;
    wire       can_exec = tick && ir_valid && (delay_cnt == 3'd0);

    always @(*) begin
        next_pc              = pc_plus1;
        next_delay_cnt       = delay;
        next_osr             = osr;
        next_osr_cnt         = osr_cnt;
        next_isr             = isr;
        next_isr_cnt         = isr_cnt;
        next_x               = reg_x;
        next_y               = reg_y;
        next_out_val         = out_val;
        next_out_oe          = out_oe;
        next_crc             = crc_reg;
        next_irq             = irq_flag;
        next_peer_sync_latch = peer_sync_latch;
        next_peer_sync_pulse = 1'b0;
        next_nrzi_state      = nrzi_state;
        next_stuff_cnt       = stuff_cnt;
        next_manch_phase     = manch_phase;
        next_last_in_bit     = last_in_bit;
        next_lct_tx_state    = lct_tx_state;
        next_lct_rx_state    = lct_rx_state;
        next_lct_tx_phase    = lct_tx_phase;
        next_lct_err         = lct_err;
        next_ts_cap          = ts_cap;
        next_wait_at_target  = wait_at_target;
        next_wait_at_active  = 1'b0;
        next_invalid_op      = 1'b0;
        lane_rx_wr_en        = 1'b0;
        lane_rx_wr_data      = 8'h00;
        lane_tx_rd_en        = 1'b0;
        stalled              = 1'b0;
        take_jmp_flag        = 1'b0;

        wait_pol    = 1'b0;
        wait_edge   = 1'b0;
        wait_cur    = 1'b0;
        wait_prv    = 1'b0;
        wait_cond   = 1'b0;
        shift_cnt   = 4'd0;
        in_bit_idx  = 4'd0;
        raw_cnt     = 4'd0;
        tmp_cnt5    = 5'd0;
        osr_tmp     = osr;
        isr_tmp     = isr;
        shifted_val = 8'h00;
        in_word     = 8'h00;
        status_byte = {tx_empty, tx_full, rx_empty, rx_full, in1, in0, sync_in, peer_sync_latch};
        mov_src_val = 8'h00;
        mov_res     = 8'h00;
        push_val    = 8'h00;
        last_bit    = 1'b0;
        cur_bit     = 1'b0;
        take_jmp    = 1'b0;
        lc_bit      = 1'b0;
        lc_out      = 1'b0;
        lc_in       = 1'b0;
        lc_dec      = 1'b0;
        ts_delta    = 16'h0000;
        timer_diff  = sys_timer - wait_at_target;
        lct_out_bit = 1'b0;

        if (can_exec) begin
            case (opcode)
                OP_NOP: begin
                    // Pure 1 + delay tick wait
                end

                OP_WAIT: begin
                    wait_pol  = op[8];
                    wait_edge = op[5];
                    case (op[7:6])
                        2'd0:    begin wait_cur = in0;      wait_prv = prev_in0;      end
                        2'd1:    begin wait_cur = in1;      wait_prv = prev_in1;      end
                        2'd2:    begin wait_cur = sync_in;  wait_prv = prev_sync;     end
                        default: begin wait_cur = peer_irq; wait_prv = prev_peer_irq; end
                    endcase
                    wait_cond = wait_edge ? ((wait_prv != wait_pol) && (wait_cur == wait_pol))
                                          : (wait_cur == wait_pol);
                    if (!wait_cond) begin
                        stalled = 1'b1;
                    end
                end

                OP_SET: begin
                    if (!op[8]) begin
                        for (i = 0; i < 4; i = i + 1) begin
                            if (op[4 + i]) next_out_val[i] = op[i];
                        end
                    end else begin
                        for (i = 0; i < 4; i = i + 1) begin
                            if (op[4 + i]) next_out_oe[i] = op[i];
                        end
                    end
                end

                OP_OUT: begin
                    shift_cnt   = (op[4:0] == 5'd0) ? 4'd8 :
                                  (op[4:0] >  5'd8) ? 4'd8 : op[3:0];
                    osr_tmp     = osr;
                    shifted_val = 8'h00;
                    last_bit    = 1'b0;
                    for (i = 0; i < 8; i = i + 1) begin
                        if (i < {28'd0, shift_cnt}) begin
                            if (shift_out_msb) begin
                                cur_bit = osr_tmp[7];
                                osr_tmp = {osr_tmp[6:0], 1'b0};
                            end else begin
                                cur_bit = osr_tmp[0];
                                osr_tmp = {1'b0, osr_tmp[7:1]};
                            end
                            shifted_val = {shifted_val[6:0], cur_bit};
                            last_bit    = cur_bit;
                        end
                    end
                    next_osr     = osr_tmp;
                    next_osr_cnt = (osr_cnt > shift_cnt) ? (osr_cnt - shift_cnt) : 4'd0;
                    case (op[8:7])
                        2'd0:    next_out_val[op[6:5]] = last_bit;
                        2'd1:    next_x                = shifted_val;
                        2'd2:    next_y                = shifted_val;
                        default: next_out_oe[op[6:5]]  = last_bit;
                    endcase
                end

                OP_IN: begin
                    shift_cnt = (op[4:0] == 5'd0) ? 4'd8 :
                                (op[4:0] >  5'd8) ? 4'd8 : op[3:0];
                    isr_tmp   = isr;
                    in_word   = (op[8:7] == 2'd2) ? reg_x : reg_y;
                    for (i = 0; i < 8; i = i + 1) begin
                        if (i < {28'd0, shift_cnt}) begin
                            in_bit_idx = shift_in_msb ? (shift_cnt - 4'd1 - i[3:0]) : i[3:0];
                            case (op[8:7])
                                2'd0:    cur_bit = in0;
                                2'd1:    cur_bit = in1;
                                default: cur_bit = in_word[in_bit_idx[2:0]];
                            endcase
                            if (shift_in_msb) begin
                                isr_tmp = {isr_tmp[6:0], cur_bit};
                            end else begin
                                isr_tmp = {cur_bit, isr_tmp[7:1]};
                            end
                        end
                    end
                    next_isr     = isr_tmp;
                    tmp_cnt5     = {1'b0, isr_cnt} + {1'b0, shift_cnt};
                    next_isr_cnt = (tmp_cnt5 > 5'd8) ? 4'd8 : tmp_cnt5[3:0];
                end

                OP_PUSH: begin
                    if (!(op[8] && (isr_cnt < 4'd8))) begin
                        if (rx_full) begin
                            if (op[7]) stalled = 1'b1;
                        end else begin
                            case (op[6:5])
                                2'd0:    push_val = isr;
                                2'd1:    push_val = crc_reg[7:0];
                                2'd2:    push_val = crc_reg[15:8];
                                default: push_val = reg_x;
                            endcase
                            lane_rx_wr_en   = 1'b1;
                            lane_rx_wr_data = push_val;
                            if (op[6:5] == 2'd0) begin
                                next_isr     = 8'h00;
                                next_isr_cnt = 4'd0;
                            end
                        end
                    end
                end

                OP_PULL: begin
                    if (!(op[8] && (osr_cnt != 4'd0))) begin
                        if (tx_empty) begin
                            if (op[7]) begin
                                stalled = 1'b1;
                            end else begin
                                case (op[6:5])
                                    2'd0:    begin next_osr = reg_x; next_osr_cnt = 4'd8; end
                                    2'd1:    next_x = reg_x;
                                    2'd2:    next_y = reg_x;
                                    default: next_osr = reg_x;
                                endcase
                            end
                        end else begin
                            lane_tx_rd_en = 1'b1;
                            case (op[6:5])
                                2'd0:    begin next_osr = lane_tx_rd_data; next_osr_cnt = 4'd8; end
                                2'd1:    next_x = lane_tx_rd_data;
                                2'd2:    next_y = lane_tx_rd_data;
                                default: next_osr = lane_tx_rd_data;
                            endcase
                        end
                    end
                end

                OP_JMP: begin
                    case (op[8:6])
                        3'd0:    take_jmp = 1'b1;
                        3'd1:    take_jmp = (reg_x == 8'd0);
                        3'd2:    begin take_jmp = (reg_x != 8'd0); next_x = reg_x - 8'd1; end
                        3'd3:    begin take_jmp = (reg_y != 8'd0); next_y = reg_y - 8'd1; end
                        3'd4:    take_jmp = in0;
                        3'd5:    take_jmp = in1;
                        3'd6:    take_jmp = !tx_empty;
                        default: take_jmp = (osr_cnt != 4'd0);
                    endcase
                    if (take_jmp) begin
                        next_pc       = {3'b000, op[5:0]};
                        take_jmp_flag = 1'b1;
                    end
                end

                OP_MOV: begin
                    case (op[5:3])
                        3'd0:    mov_src_val = reg_x;
                        3'd1:    mov_src_val = reg_y;
                        3'd2:    mov_src_val = osr;
                        3'd3:    mov_src_val = isr;
                        3'd4:    mov_src_val = crc_reg[7:0];
                        3'd5:    mov_src_val = crc_reg[15:8];
                        3'd6:    mov_src_val = status_byte;
                        default: mov_src_val = 8'h00;
                    endcase
                    case (op[2:0])
                        3'd1:    mov_res = ~mov_src_val;
                        3'd2:    mov_res = bit_rev8(mov_src_val);
                        3'd3:    mov_res = mov_src_val - 8'd1;
                        3'd4:    mov_res = mov_src_val + 8'd1;
                        default: mov_res = mov_src_val;
                    endcase
                    raw_cnt = (mov_res[3:0] > 4'd8) ? 4'd8 : mov_res[3:0];
                    case (op[8:6])
                        3'd0:    next_x       = mov_res;
                        3'd1:    next_y       = mov_res;
                        3'd2:    begin next_osr = mov_res; next_osr_cnt = 4'd8; end
                        3'd3:    begin next_isr = mov_res; next_isr_cnt = 4'd0; end
                        3'd4:    next_out_val = mov_res[3:0];
                        3'd5:    next_out_oe  = mov_res[3:0];
                        3'd6:    next_osr_cnt = raw_cnt;
                        default: next_isr_cnt = raw_cnt;
                    endcase
                end

                OP_LDI: begin
                    if (!op[8]) next_x = op[7:0];
                    else        next_y = op[7:0];
                end

                OP_CRC: begin
                    next_crc = crc_next;
                end

                OP_IRQ: begin
                    case (op[8:7])
                        2'd0:    next_irq             = 1'b1;
                        2'd1:    next_irq             = 1'b0;
                        2'd2:    next_peer_sync_pulse = 1'b1;
                        default: begin
                            if (peer_sync_latch) next_peer_sync_latch = 1'b0;
                            else                 stalled = 1'b1;
                        end
                    endcase
                end

                OP_LCODE: begin
                    lc_bit = shift_out_msb ? osr[7] : osr[0];
                    lc_in  = op[0] ? in1 : in0;
                    case (op[8:6])
                        3'd0: begin // RESET
                            next_nrzi_state   = op[0];
                            next_last_in_bit  = op[0];
                            next_stuff_cnt    = 3'd0;
                            next_manch_phase  = 1'b0;
                            next_lct_tx_state = 4'd0;
                            next_lct_rx_state = 4'd0;
                            next_lct_tx_phase = 1'b0;
                            next_lct_err      = 1'b0;
                        end
                        3'd1: begin // NRZI_TX (or LCT_TX when lct_en=1)
                            if (lct_en) begin
                                lct_out_bit = lct_tx_phase ? lct_tx_ent[3] : lct_tx_ent[2];
                                if (op[4]) begin
                                    next_out_val[0] = lct_out_bit;
                                    next_out_val[1] = ~lct_out_bit;
                                end else begin
                                    next_out_val[op[1:0]] = lct_out_bit;
                                end
                                if (lct_tx_ent[1] && !lct_tx_phase) begin
                                    next_lct_tx_phase = 1'b1;
                                end else begin
                                    next_lct_tx_phase = 1'b0;
                                    next_lct_tx_state = lct_tx_ent[7:4];
                                    if (lct_tx_ent[0]) begin
                                        next_osr     = shift_out_msb ? {osr[6:0], 1'b0} : {1'b0, osr[7:1]};
                                        next_osr_cnt = (osr_cnt > 4'd0) ? (osr_cnt - 4'd1) : 4'd0;
                                    end
                                end
                            end else begin
                                if (op[5] && (stuff_cnt == 3'd6)) begin
                                    lc_out         = ~nrzi_state;
                                    next_stuff_cnt = 3'd0;
                                end else begin
                                    lc_out         = lc_bit ? nrzi_state : ~nrzi_state;
                                    next_osr       = shift_out_msb ? {osr[6:0], 1'b0} : {1'b0, osr[7:1]};
                                    next_osr_cnt   = (osr_cnt > 4'd0) ? (osr_cnt - 4'd1) : 4'd0;
                                    next_stuff_cnt = lc_bit ? ((stuff_cnt == 3'd7) ? 3'd7 : (stuff_cnt + 3'd1))
                                                            : 3'd0;
                                end
                                next_nrzi_state = lc_out;
                                if (op[4]) begin
                                    next_out_val[0] = lc_out;
                                    next_out_val[1] = ~lc_out;
                                end else begin
                                    next_out_val[op[1:0]] = lc_out;
                                end
                            end
                        end
                        3'd2: begin // NRZI_RX (or LCT_RX when lct_en=1)
                            if (lct_en) begin
                                next_lct_rx_state = lct_rx_ent[7:4];
                                if (lct_rx_ent[1]) next_lct_err = 1'b1;
                                if (lct_rx_ent[2]) begin
                                    next_isr     = shift_in_msb ? {isr[6:0], lct_rx_ent[3]} : {lct_rx_ent[3], isr[7:1]};
                                    next_isr_cnt = (isr_cnt < 4'd8) ? (isr_cnt + 4'd1) : 4'd8;
                                end
                            end else begin
                                lc_dec           = (lc_in == last_in_bit);
                                next_last_in_bit = lc_in;
                                if (op[5] && (stuff_cnt == 3'd6)) begin
                                    next_stuff_cnt = 3'd0;
                                end else begin
                                    next_isr       = shift_in_msb ? {isr[6:0], lc_dec} : {lc_dec, isr[7:1]};
                                    next_isr_cnt   = (isr_cnt < 4'd8) ? (isr_cnt + 4'd1) : 4'd8;
                                    next_stuff_cnt = lc_dec ? ((stuff_cnt == 3'd7) ? 3'd7 : (stuff_cnt + 3'd1))
                                                            : 3'd0;
                                end
                            end
                        end
                        3'd3: begin // MANCH_TX
                            if (!manch_phase) begin
                                lc_out           = op[5] ? lc_bit : ~lc_bit;
                                next_manch_phase = 1'b1;
                            end else begin
                                lc_out           = op[5] ? ~lc_bit : lc_bit;
                                next_osr         = shift_out_msb ? {osr[6:0], 1'b0} : {1'b0, osr[7:1]};
                                next_osr_cnt     = (osr_cnt > 4'd0) ? (osr_cnt - 4'd1) : 4'd0;
                                next_manch_phase = 1'b0;
                            end
                            if (op[4]) begin
                                next_out_val[0] = lc_out;
                                next_out_val[1] = ~lc_out;
                            end else begin
                                next_out_val[op[1:0]] = lc_out;
                            end
                        end
                        3'd4: begin // MANCH_RX
                            if (!manch_phase) begin
                                next_last_in_bit = lc_in;
                                next_manch_phase = 1'b1;
                            end else begin
                                lc_dec           = op[5] ? last_in_bit : lc_in;
                                next_isr         = shift_in_msb ? {isr[6:0], lc_dec} : {lc_dec, isr[7:1]};
                                next_isr_cnt     = (isr_cnt < 4'd8) ? (isr_cnt + 4'd1) : 4'd8;
                                next_manch_phase = 1'b0;
                            end
                        end
                        3'd5: begin // STAT -> X
                            next_x = {manch_phase, nrzi_state, last_in_bit, lct_err, lct_tx_phase, stuff_cnt};
                        end
                        3'd6: begin // Explicit LCT_TX (ignores lct_en)
                            lct_out_bit = lct_tx_phase ? lct_tx_ent[3] : lct_tx_ent[2];
                            if (op[4]) begin
                                next_out_val[0] = lct_out_bit;
                                next_out_val[1] = ~lct_out_bit;
                            end else begin
                                next_out_val[op[1:0]] = lct_out_bit;
                            end
                            if (lct_tx_ent[1] && !lct_tx_phase) begin
                                next_lct_tx_phase = 1'b1;
                            end else begin
                                next_lct_tx_phase = 1'b0;
                                next_lct_tx_state = lct_tx_ent[7:4];
                                if (lct_tx_ent[0]) begin
                                    next_osr     = shift_out_msb ? {osr[6:0], 1'b0} : {1'b0, osr[7:1]};
                                    next_osr_cnt = (osr_cnt > 4'd0) ? (osr_cnt - 4'd1) : 4'd0;
                                end
                            end
                        end
                        default: begin // 3'd7: Explicit LCT_RX
                            next_lct_rx_state = lct_rx_ent[7:4];
                            if (lct_rx_ent[1]) next_lct_err = 1'b1;
                            if (lct_rx_ent[2]) begin
                                next_isr     = shift_in_msb ? {isr[6:0], lct_rx_ent[3]} : {lct_rx_ent[3], isr[7:1]};
                                next_isr_cnt = (isr_cnt < 4'd8) ? (isr_cnt + 4'd1) : 4'd8;
                            end
                        end
                    endcase
                end

                OP_TS: begin
                    ts_delta = sys_timer - ts_cap;
                    case (op[8:6])
                        3'd0: next_ts_cap = sys_timer;
                        3'd1: begin
                            wait_edge = op[5];
                            wait_pol  = op[4];
                            case (op[3:2])
                                2'd0:    begin wait_cur = in0;      wait_prv = prev_in0;      end
                                2'd1:    begin wait_cur = in1;      wait_prv = prev_in1;      end
                                2'd2:    begin wait_cur = sync_in;  wait_prv = prev_sync;     end
                                default: begin wait_cur = peer_irq; wait_prv = prev_peer_irq; end
                            endcase
                            wait_cond = wait_edge ? ((wait_prv != wait_pol) && (wait_cur == wait_pol))
                                                  : (wait_cur == wait_pol);
                            if (wait_cond) next_ts_cap = sys_timer;
                            else           stalled     = 1'b1;
                        end
                        3'd2: begin
                            if (rx_full) begin
                                if (op[5]) stalled = 1'b1;
                            end else begin
                                lane_rx_wr_en   = 1'b1;
                                lane_rx_wr_data = ts_cap[7:0];
                            end
                        end
                        3'd3: begin
                            if (rx_full) begin
                                if (op[5]) stalled = 1'b1;
                            end else begin
                                lane_rx_wr_en   = 1'b1;
                                lane_rx_wr_data = ts_cap[15:8];
                            end
                        end
                        3'd4: next_ts_cap = ts_delta;
                        3'd5: begin next_x = ts_cap[7:0]; next_y = ts_cap[15:8]; end
                        3'd6: begin next_x = ts_delta[7:0]; next_y = ts_delta[15:8]; end
                        default: next_wait_at_target = {reg_y, reg_x}; // 3'd7: LOAD_WAIT_AT
                    endcase
                end

                OP_JMP9: begin
                    next_pc       = op;
                    take_jmp_flag = 1'b1;
                end

                OP_EXT: begin
                    case (op[8:6])
                        3'd0: begin // WAIT_AT_TIME
                            next_wait_at_active = 1'b1;
                            if (timer_diff[15]) begin
                                stalled = 1'b1;
                            end else begin
                                next_wait_at_active = 1'b0;
                            end
                        end
                        3'd1: begin // WAIT_AT_EDGE (op[5]=edge, op[4]=pol, op[3:2]=src)
                            next_wait_at_active = 1'b1;
                            wait_edge = op[5];
                            wait_pol  = op[4];
                            case (op[3:2])
                                2'd0:    begin wait_cur = in0;      wait_prv = prev_in0;      end
                                2'd1:    begin wait_cur = in1;      wait_prv = prev_in1;      end
                                2'd2:    begin wait_cur = sync_in;  wait_prv = prev_sync;     end
                                default: begin wait_cur = peer_irq; wait_prv = prev_peer_irq; end
                            endcase
                            wait_cond = wait_edge ? ((wait_prv != wait_pol) && (wait_cur == wait_pol))
                                                  : (wait_cur == wait_pol);
                            if (wait_cond) begin
                                next_x              = 8'd1;
                                next_ts_cap         = sys_timer;
                                next_wait_at_active = 1'b0;
                            end else if (!timer_diff[15]) begin
                                next_x              = 8'd0;
                                next_wait_at_active = 1'b0;
                            end else begin
                                stalled = 1'b1;
                            end
                        end
                        3'd2: begin // WAIT_REFLEX
                            if (!reflex_trig) begin
                                stalled = 1'b1;
                            end else if (reflex_to_ts) begin
                                next_ts_cap = sys_timer;
                            end
                        end
                        3'd3: begin // LCT_RST
                            next_lct_tx_state = 4'd0;
                            next_lct_rx_state = 4'd0;
                            next_lct_tx_phase = 1'b0;
                            next_lct_err      = 1'b0;
                        end
                        3'd4: begin // WAIT_AT_ADD (relative +1..63 cycles)
                            next_wait_at_target = sys_timer + {10'd0, op[5:0]};
                        end
                        3'd5: begin // PUSH_CRC_B2
                            if (rx_full) begin
                                if (op[5]) stalled = 1'b1;
                            end else begin
                                lane_rx_wr_en   = 1'b1;
                                lane_rx_wr_data = crc_reg[23:16];
                            end
                        end
                        3'd6: begin // PUSH_CRC_B3
                            if (rx_full) begin
                                if (op[5]) stalled = 1'b1;
                            end else begin
                                lane_rx_wr_en   = 1'b1;
                                lane_rx_wr_data = crc_reg[31:24];
                            end
                        end
                        default: begin // 3'd7: LCT_STAT -> X
                            next_x = op[0] ? {lct_err, 3'b000, lct_rx_state}
                                           : {lct_err, lct_tx_phase, 2'b00, lct_tx_state};
                        end
                    endcase
                end

                default: begin
                    next_invalid_op = 1'b1;
                end
            endcase
        end
    end

    // -----------------------------------------------------------------------
    // Fetch Request & Queue Control (exact 2-cycle registered-SRAM bubble)
    // -----------------------------------------------------------------------
    wire exec_advance  = can_exec && !stalled && !take_jmp_flag;
    wire exec_take_jmp = can_exec && !stalled && take_jmp_flag;

    // Keep up to 3 words in queue + in-flight so sequential execution sustains 1.0 CPI
    wire [8:0] tgt_p1      = next_pc + 9'd1;
    wire       hit_self    = (next_pc == pc);
    wire       hit_h0      = h_valid[0] && (h_pc0 == next_pc) && (pc == tgt_p1);
    wire       hit_h10     = h_valid[1] && h_valid[0] && (h_pc1 == next_pc) && (h_pc0 == tgt_p1);
    wire       hit_h21     = h_valid[2] && h_valid[1] && (h_pc2 == next_pc) && (h_pc1 == tgt_p1);
    wire       hit_h32     = h_valid[3] && h_valid[2] && (h_pc3 == next_pc) && (h_pc2 == tgt_p1);
    wire       loop_hit    = hit_self || hit_h0 || hit_h10 || hit_h21 || hit_h32;
    wire [15:0] hit_w0     = hit_self ? ir : (hit_h0 ? h_ir0 : (hit_h10 ? h_ir1 : (hit_h21 ? h_ir2 : h_ir3)));
    wire [15:0] hit_w1     = hit_self ? 16'h0000 : (hit_h0 ? ir : (hit_h10 ? h_ir0 : (hit_h21 ? h_ir1 : h_ir2)));
    wire       hit_has_w1  = !hit_self;

    wire [2:0] occ_now     = {1'b0, pbuf_cnt} + {2'b00, good_d1} + {2'b00, good_d2};
    wire       want_seq    = lane_en && !soft_rst && (occ_now < 3'd3);
    assign fetch_ren       = exec_take_jmp ? 1'b1 : want_seq;
    assign fetch_addr      = exec_take_jmp ? (loop_hit ? (hit_has_w1 ? (next_pc + 9'd2) : tgt_p1) : next_pc) : fetch_pc;

    wire incoming_valid    = good_d2 && imem_dout_valid;

    // -----------------------------------------------------------------------
    // Sequential Update
    // -----------------------------------------------------------------------
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ir              <= 16'h0000;
            ir_valid        <= 1'b0;
            pbuf0           <= 16'h0000;
            pbuf1           <= 16'h0000;
            pbuf2           <= 16'h0000;
            pbuf_cnt        <= 2'd0;
            fetch_pc        <= 9'd0;
            good_d1         <= 1'b0;
            good_d2         <= 1'b0;
            h_valid         <= 4'b0000;
            h_pc0           <= 9'd0; h_pc1 <= 9'd0; h_pc2 <= 9'd0; h_pc3 <= 9'd0;
            h_ir0           <= 16'h0; h_ir1 <= 16'h0; h_ir2 <= 16'h0; h_ir3 <= 16'h0;
            pc              <= 9'd0;
            delay_cnt       <= 3'd0;
            int_cnt         <= 16'd0;
            frac_acc        <= 8'd0;
            osr             <= 8'h00;
            osr_cnt         <= 4'd0;
            isr             <= 8'h00;
            isr_cnt         <= 4'd0;
            reg_x           <= 8'h00;
            reg_y           <= 8'h00;
            out_val         <= 4'h0;
            out_oe          <= 4'h0;
            crc_reg         <= 32'h00000000;
            irq_flag        <= 1'b0;
            peer_sync_latch <= 1'b0;
            peer_sync_pulse <= 1'b0;
            nrzi_state      <= 1'b1;
            stuff_cnt       <= 3'd0;
            manch_phase     <= 1'b0;
            last_in_bit     <= 1'b1;
            lct_tx_state    <= 4'd0;
            lct_rx_state    <= 4'd0;
            lct_tx_phase    <= 1'b0;
            lct_err         <= 1'b0;
            ts_cap          <= 16'h0000;
            wait_at_target  <= 16'h0000;
            wait_at_active  <= 1'b0;
            prev_in0        <= 1'b0;
            prev_in1        <= 1'b0;
            prev_sync       <= 1'b0;
            prev_peer_irq   <= 1'b0;
            cdr_prev_in0    <= 1'b0;
            invalid_op_err  <= 1'b0;
        end else begin
            peer_sync_pulse <= 1'b0;
            invalid_op_err  <= 1'b0;

            if (wait_at_wr_lo) wait_at_target[7:0]  <= wait_at_wr_data;
            if (wait_at_wr_hi) wait_at_target[15:8] <= wait_at_wr_data;

            if (soft_rst) begin
                ir              <= 16'h0000;
                ir_valid        <= 1'b0;
                pbuf0           <= 16'h0000;
                pbuf1           <= 16'h0000;
                pbuf2           <= 16'h0000;
                pbuf_cnt        <= 2'd0;
                fetch_pc        <= 9'd0;
                good_d1         <= 1'b0;
                good_d2         <= 1'b0;
                h_valid         <= 4'b0000;
                pc              <= 9'd0;
                delay_cnt       <= 3'd0;
                int_cnt         <= 16'd0;
                frac_acc        <= 8'd0;
                osr             <= 8'h00;
                osr_cnt         <= 4'd0;
                isr             <= 8'h00;
                isr_cnt         <= 4'd0;
                reg_x           <= 8'h00;
                reg_y           <= 8'h00;
                out_val         <= 4'h0;
                out_oe          <= 4'h0;
                crc_reg         <= crc_init_for_mode(crc_mode);
                irq_flag        <= 1'b0;
                peer_sync_latch <= 1'b0;
                nrzi_state      <= 1'b1;
                stuff_cnt       <= 3'd0;
                manch_phase     <= 1'b0;
                last_in_bit     <= 1'b1;
                lct_tx_state    <= 4'd0;
                lct_rx_state    <= 4'd0;
                lct_tx_phase    <= 1'b0;
                lct_err         <= 1'b0;
                ts_cap          <= 16'h0000;
                wait_at_active  <= 1'b0;
                prev_in0        <= 1'b0;
                prev_in1        <= 1'b0;
                prev_sync       <= 1'b0;
                prev_peer_irq   <= 1'b0;
                cdr_prev_in0    <= 1'b0;
            end else begin
                // ----- Fetch pipeline update -----
                if (!lane_en) begin
                    good_d1 <= 1'b0;
                    good_d2 <= 1'b0;
                    h_valid <= 4'b0000;
                    if (!ir_valid && (pbuf_cnt == 2'd0)) begin
                        fetch_pc <= pc;
                    end
                end else if (exec_take_jmp) begin
                    if (loop_hit) begin
                        ir       <= hit_w0;
                        ir_valid <= 1'b1;
                        if (hit_has_w1) begin
                            pbuf0    <= hit_w1;
                            pbuf_cnt <= 2'd1;
                            fetch_pc <= next_pc + 9'd3;
                        end else begin
                            pbuf_cnt <= 2'd0;
                            fetch_pc <= next_pc + 9'd2;
                        end
                    end else begin
                        ir_valid <= 1'b0;
                        pbuf_cnt <= 2'd0;
                        fetch_pc <= next_pc + 9'd1;
                    end
                    good_d1  <= 1'b1;
                    good_d2  <= 1'b0;
                end else begin
                    good_d2 <= good_d1;
                    good_d1 <= want_seq;
                    if (want_seq) begin
                        fetch_pc <= fetch_pc + 9'd1;
                    end

                    // Refill IR and 3-entry prefetch queue
                    case ({exec_advance || !ir_valid, incoming_valid})
                        2'b01: begin
                            if (pbuf_cnt == 2'd0) begin
                                pbuf0    <= imem_dout;
                                pbuf_cnt <= 2'd1;
                            end else if (pbuf_cnt == 2'd1) begin
                                pbuf1    <= imem_dout;
                                pbuf_cnt <= 2'd2;
                            end else if (pbuf_cnt == 2'd2) begin
                                pbuf2    <= imem_dout;
                                pbuf_cnt <= 2'd3;
                            end
                        end
                        2'b10: begin
                            if (pbuf_cnt == 2'd3) begin
                                ir       <= pbuf0;
                                pbuf0    <= pbuf1;
                                pbuf1    <= pbuf2;
                                pbuf_cnt <= 2'd2;
                                ir_valid <= 1'b1;
                            end else if (pbuf_cnt == 2'd2) begin
                                ir       <= pbuf0;
                                pbuf0    <= pbuf1;
                                pbuf_cnt <= 2'd1;
                                ir_valid <= 1'b1;
                            end else if (pbuf_cnt == 2'd1) begin
                                ir       <= pbuf0;
                                pbuf_cnt <= 2'd0;
                                ir_valid <= 1'b1;
                            end else if (exec_advance) begin
                                ir_valid <= 1'b0;
                            end
                        end
                        2'b11: begin
                            if (pbuf_cnt == 2'd3) begin
                                ir       <= pbuf0;
                                pbuf0    <= pbuf1;
                                pbuf1    <= pbuf2;
                                pbuf2    <= imem_dout;
                                ir_valid <= 1'b1;
                            end else if (pbuf_cnt == 2'd2) begin
                                ir       <= pbuf0;
                                pbuf0    <= pbuf1;
                                pbuf1    <= imem_dout;
                                ir_valid <= 1'b1;
                            end else if (pbuf_cnt == 2'd1) begin
                                ir       <= pbuf0;
                                pbuf0    <= imem_dout;
                                ir_valid <= 1'b1;
                            end else begin
                                ir       <= imem_dout;
                                ir_valid <= 1'b1;
                            end
                        end
                        default: ;
                    endcase
                end

                // ----- Divider + bounded Digital Phase-Tracking CDR -----
                cdr_prev_in0 <= in0;
                if (lane_en) begin
                    if (cdr_en && (in0 != cdr_prev_in0) && (eff_int >= 16'd4)) begin
                        // Re-center sampling phase cleanly without wrap or stall
                        int_cnt  <= {1'b0, eff_int[15:1]};
                        frac_acc <= 8'd0;
                    end else if (div_fast) begin
                        int_cnt  <= 16'd0;
                        frac_acc <= 8'd0;
                    end else if (int_cnt == 16'd0) begin
                        frac_acc <= frac_sum[7:0];
                        int_cnt  <= next_int_cnt;
                    end else begin
                        int_cnt  <= int_cnt - 16'd1;
                    end
                end

                // ----- Execute stage commit -----
                if (tick && ir_valid) begin
                    if (delay_cnt != 3'd0) begin
                        delay_cnt <= delay_cnt - 3'd1;
                    end else begin
                        osr             <= next_osr;
                        osr_cnt         <= next_osr_cnt;
                        isr             <= next_isr;
                        isr_cnt         <= next_isr_cnt;
                        reg_x           <= next_x;
                        reg_y           <= next_y;
                        out_val         <= next_out_val;
                        out_oe          <= next_out_oe;
                        crc_reg         <= next_crc;
                        irq_flag        <= next_irq;
                        peer_sync_latch <= next_peer_sync_latch;
                        peer_sync_pulse <= next_peer_sync_pulse;
                        nrzi_state      <= next_nrzi_state;
                        stuff_cnt       <= next_stuff_cnt;
                        manch_phase     <= next_manch_phase;
                        last_in_bit     <= next_last_in_bit;
                        lct_tx_state    <= next_lct_tx_state;
                        lct_rx_state    <= next_lct_rx_state;
                        lct_tx_phase    <= next_lct_tx_phase;
                        lct_err         <= next_lct_err;
                        ts_cap          <= next_ts_cap;
                        if (!(wait_at_wr_lo || wait_at_wr_hi)) begin
                            wait_at_target <= next_wait_at_target;
                        end
                        wait_at_active  <= next_wait_at_active;
                        invalid_op_err  <= next_invalid_op;
                        if (!stalled) begin
                            pc        <= next_pc;
                            delay_cnt <= next_delay_cnt;
                            h_valid   <= {h_valid[2:0], 1'b1};
                            h_pc3 <= h_pc2; h_pc2 <= h_pc1; h_pc1 <= h_pc0; h_pc0 <= pc;
                            h_ir3 <= h_ir2; h_ir2 <= h_ir1; h_ir1 <= h_ir0; h_ir0 <= ir;
                        end
                    end

                    prev_in0      <= in0;
                    prev_in1      <= in1;
                    prev_sync     <= sync_in;
                    prev_peer_irq <= peer_irq;
                end else if (reflex_trig && reflex_to_ts) begin
                    // 0-cycle autonomous Reflex timestamp capture
                    ts_cap <= sys_timer;
                end

                if (irq_clr) begin
                    irq_flag <= 1'b0;
                end
                if (peer_sync_in || (reflex_trig && !reflex_to_ts)) begin
                    peer_sync_latch <= 1'b1;
                end
            end
        end
    end

endmodule
