/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Single deterministic protocol lane matching docs/isa.md and sw/sim.py.
 * v2 additions:
 *   - 3-bit CRC mode (adds CRC-5/USB and CRC-16/USB with zero extra flops)
 *   - Opcode 0xC (LCODE): 1-cycle NRZI TX/RX, auto bit-stuff/unstuff,
 *     differential Manchester TX/RX (IEEE 802.3 & G.E. Thomas)
 *   - Opcode 0xD (TS): 16-bit shared-timer edge-timestamping & delta capture
 * Pure Verilog-2005, parameterized IMEM_DEPTH, active-low async reset,
 * zero inferred latches, no initial blocks for state.
 */

`default_nettype none

module protocol_lane #(
    parameter IMEM_DEPTH = 64
) (
    input  wire        clk,
    input  wire        rst_n,

    // Control & configuration
    input  wire        lane_en,
    input  wire        soft_rst,
    input  wire        fifo_clr,
    input  wire        irq_clr,
    input  wire        shift_out_msb,
    input  wire        shift_in_msb,
    input  wire [2:0]  crc_mode,
    input  wire [15:0] div_int,
    input  wire [7:0]  div_frac,
    input  wire [15:0] sys_timer,

    // IMEM host write port
    input  wire        imem_wr_en,
    input  wire [5:0]  imem_wr_addr,
    input  wire [15:0] imem_wr_data,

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

    // Inter-lane synchronization & IRQ
    input  wire        peer_irq,
    input  wire        peer_sync_in,
    output wire        peer_sync_pulse,
    output reg         irq_flag,

    // Status & debug readback
    output wire        tx_full,
    output wire        tx_empty,
    output wire        rx_full,
    output wire        rx_empty,
    output wire [3:0]  tx_count,
    output wire [3:0]  rx_count,
    output wire [15:0] crc_out,
    output wire [5:0]  pc_out,
    output wire [7:0]  reg_x_out,
    output wire [7:0]  reg_y_out
);

    localparam ADDR_W = (IMEM_DEPTH <= 32) ? 5 : 6;
    localparam [5:0] LAST_PC = IMEM_DEPTH - 1;

    // Instruction memory (64 or 32 x 16-bit)
    reg [15:0] imem [0:IMEM_DEPTH-1];

    // Architectural registers
    reg [5:0]  pc;
    reg [2:0]  delay_cnt;
    reg [15:0] int_cnt;
    reg [7:0]  frac_acc;
    reg [7:0]  osr;
    reg [3:0]  osr_cnt;
    reg [7:0]  isr;
    reg [3:0]  isr_cnt;
    reg [7:0]  reg_x;
    reg [7:0]  reg_y;
    reg [15:0] crc_reg;
    reg        peer_sync_latch;

    // v2 line-coding / bit-stuffing & timestamp capture state
    reg        nrzi_state;
    reg [2:0]  stuff_cnt;
    reg        manch_phase;
    reg        last_in_bit;
    reg [15:0] ts_cap;

    // Edge-history latches updated on each lane tick
    reg        prev_in0;
    reg        prev_in1;
    reg        prev_sync;
    reg        prev_peer_irq;

    // Opcodes (match docs/isa.md)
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

    // FIFOs (8 x 8-bit)
    reg        lane_rx_wr_en;
    reg [7:0]  lane_rx_wr_data;
    reg        lane_tx_rd_en;
    wire [7:0] lane_tx_rd_data;

    fifo #(.WIDTH(8), .DEPTH(8)) u_tx_fifo (
        .clk     (clk),
        .rst_n   (rst_n),
        .clear   (fifo_clr),
        .wr_en   (tx_fifo_wr_en),
        .wr_data (tx_fifo_wr_data),
        .rd_en   (lane_tx_rd_en),
        .rd_data (lane_tx_rd_data),
        .full    (tx_full),
        .empty   (tx_empty),
        .count   (tx_count)
    );

    fifo #(.WIDTH(8), .DEPTH(8)) u_rx_fifo (
        .clk     (clk),
        .rst_n   (rst_n),
        .clear   (fifo_clr),
        .wr_en   (lane_rx_wr_en),
        .wr_data (lane_rx_wr_data),
        .rd_en   (rx_fifo_rd_en),
        .rd_data (rx_fifo_rd_data),
        .full    (rx_full),
        .empty   (rx_empty),
        .count   (rx_count)
    );

    // Output assignments
    assign crc_out   = crc_reg;
    assign pc_out    = pc;
    assign reg_x_out = reg_x;
    assign reg_y_out = reg_y;

    // Fractional clock divider (16.8 fixed point)
    wire        div_fast     = (div_int == 16'd0) && (div_frac == 8'd0);
    wire        tick         = lane_en && (div_fast || (int_cnt == 16'd0));
    wire [8:0]  frac_sum     = {1'b0, frac_acc} + {1'b0, div_frac};
    wire [15:0] eff_int      = (div_int == 16'd0) ? 16'd1 : div_int;
    wire [15:0] next_int_cnt = (eff_int - 16'd1) + {15'd0, frac_sum[8]};

    // Fetch current instruction
    wire [15:0] inst   = imem[pc[ADDR_W-1:0]];
    wire [3:0]  opcode = inst[15:12];
    wire [2:0]  delay  = inst[11:9];
    wire [8:0]  op     = inst[8:0];

    // Bit-reverse helper for MOV rev
    function [7:0] bit_rev8;
        input [7:0] d;
        begin
            bit_rev8 = {d[0], d[1], d[2], d[3], d[4], d[5], d[6], d[7]};
        end
    endfunction

    // CRC reset value helper
    function [15:0] crc_init_for_mode;
        input [2:0] mode;
        begin
            case (mode)
                3'b001:  crc_init_for_mode = 16'hFFFF;
                3'b100:  crc_init_for_mode = 16'h001F;
                3'b101:  crc_init_for_mode = 16'hFFFF;
                default: crc_init_for_mode = 16'h0000;
            endcase
        end
    endfunction

    // Hardware CRC engine (combinational next-state)
    wire [1:0]  crc_op_field  = op[8:7];
    wire [1:0]  crc_src_field = op[6:5];
    reg         crc_bit_in;
    reg [7:0]   crc_byte_in;
    wire [15:0] crc_next;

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

    // Combinational execute next-state calculation
    reg [5:0]  next_pc;
    reg [2:0]  next_delay_cnt;
    reg [7:0]  next_osr;
    reg [3:0]  next_osr_cnt;
    reg [7:0]  next_isr;
    reg [3:0]  next_isr_cnt;
    reg [7:0]  next_x;
    reg [7:0]  next_y;
    reg [3:0]  next_out_val;
    reg [3:0]  next_out_oe;
    reg [15:0] next_crc;
    reg        next_irq;
    reg        next_peer_sync_latch;
    reg        next_peer_sync_pulse;
    reg        next_nrzi_state;
    reg [2:0]  next_stuff_cnt;
    reg        next_manch_phase;
    reg        next_last_in_bit;
    reg [15:0] next_ts_cap;
    reg        stalled;

    assign peer_sync_pulse = next_peer_sync_pulse;

    // Temporaries (all defaulted at top of always @(*) to guarantee zero latches)
    integer    i;
    reg        wait_pol;
    reg        wait_edge;
    reg        wait_cur;
    reg        wait_prv;
    reg        wait_cond;
    reg [3:0]  shift_cnt;
    reg [7:0]  osr_tmp;
    reg [7:0]  isr_tmp;
    reg [7:0]  shifted_val;
    reg        last_bit;
    reg        cur_bit;
    reg [7:0]  in_word;
    reg [3:0]  in_bit_idx;
    reg        take_jmp;
    reg [7:0]  status_byte;
    reg [7:0]  mov_src_val;
    reg [7:0]  mov_res;
    reg [7:0]  push_val;
    reg [3:0]  raw_cnt;
    reg [4:0]  tmp_cnt5;
    reg        lc_bit;
    reg        lc_out;
    reg        lc_in;
    reg        lc_dec;
    reg [15:0] ts_delta;

    wire [5:0] pc_plus1 = (pc == LAST_PC) ? 6'd0 : (pc + 6'd1);

    always @(*) begin
        // Default hold state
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
        next_ts_cap          = ts_cap;
        lane_rx_wr_en        = 1'b0;
        lane_rx_wr_data      = 8'h00;
        lane_tx_rd_en        = 1'b0;
        stalled              = 1'b0;

        // Default temp assignments (prevent latches)
        wait_pol    = 1'b0;
        wait_edge   = 1'b0;
        wait_cur    = 1'b0;
        wait_prv    = 1'b0;
        wait_cond   = 1'b0;
        shift_cnt   = 4'd0;
        osr_tmp     = osr;
        isr_tmp     = isr;
        shifted_val = 8'h00;
        last_bit    = 1'b0;
        cur_bit     = 1'b0;
        in_word     = 8'h00;
        in_bit_idx  = 4'd0;
        take_jmp    = 1'b0;
        status_byte = {tx_empty, tx_full, rx_empty, rx_full, in1, in0, sync_in, peer_sync_latch};
        mov_src_val = 8'h00;
        mov_res     = 8'h00;
        push_val    = 8'h00;
        raw_cnt     = 4'd0;
        tmp_cnt5    = 5'd0;
        lc_bit      = 1'b0;
        lc_out      = 1'b0;
        lc_in       = 1'b0;
        lc_dec      = 1'b0;
        ts_delta    = 16'h0000;

        if (tick && (delay_cnt == 3'd0)) begin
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
                    next_isr = isr_tmp;
                    tmp_cnt5 = {1'b0, isr_cnt} + {1'b0, shift_cnt};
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
                        next_pc = op[5:0];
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
                            next_nrzi_state  = op[0];
                            next_last_in_bit = op[0];
                            next_stuff_cnt   = 3'd0;
                            next_manch_phase = 1'b0;
                        end
                        3'd1: begin // NRZI_TX (op[5]=stuff, op[4]=diff, op[1:0]=pin)
                            if (op[5] && (stuff_cnt == 3'd6)) begin
                                lc_out          = ~nrzi_state;
                                next_stuff_cnt  = 3'd0;
                            end else begin
                                lc_out          = lc_bit ? nrzi_state : ~nrzi_state;
                                next_osr        = shift_out_msb ? {osr[6:0], 1'b0} : {1'b0, osr[7:1]};
                                next_osr_cnt    = (osr_cnt > 4'd0) ? (osr_cnt - 4'd1) : 4'd0;
                                next_stuff_cnt  = lc_bit ? ((stuff_cnt == 3'd7) ? 3'd7 : (stuff_cnt + 3'd1))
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
                        3'd2: begin // NRZI_RX (op[5]=unstuff, op[0]=in_sel)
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
                        3'd3: begin // MANCH_TX (op[5]=G.E.Thomas, op[4]=diff, op[1:0]=pin)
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
                        3'd4: begin // MANCH_RX (op[5]=G.E.Thomas, op[0]=in_sel)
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
                            next_x = {manch_phase, nrzi_state, last_in_bit, 2'b00, stuff_cnt};
                        end
                        default: begin
                            // Reserved
                        end
                    endcase
                end

                OP_TS: begin
                    ts_delta = sys_timer - ts_cap;
                    case (op[8:6])
                        3'd0: begin // CAP
                            next_ts_cap = sys_timer;
                        end
                        3'd1: begin // WAIT_CAP (op[5]=edge, op[4]=pol, op[3:2]=src)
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
                                next_ts_cap = sys_timer;
                            end else begin
                                stalled = 1'b1;
                            end
                        end
                        3'd2: begin // PUSH_LO (op[5]=blk)
                            if (rx_full) begin
                                if (op[5]) stalled = 1'b1;
                            end else begin
                                lane_rx_wr_en   = 1'b1;
                                lane_rx_wr_data = ts_cap[7:0];
                            end
                        end
                        3'd3: begin // PUSH_HI (op[5]=blk)
                            if (rx_full) begin
                                if (op[5]) stalled = 1'b1;
                            end else begin
                                lane_rx_wr_en   = 1'b1;
                                lane_rx_wr_data = ts_cap[15:8];
                            end
                        end
                        3'd4: begin // DELTA
                            next_ts_cap = ts_delta;
                        end
                        3'd5: begin // MOV_XY
                            next_x = ts_cap[7:0];
                            next_y = ts_cap[15:8];
                        end
                        3'd6: begin // SUB_XY (non-destructive elapsed time -> X:Y)
                            next_x = ts_delta[7:0];
                            next_y = ts_delta[15:8];
                        end
                        default: begin
                            // Reserved
                        end
                    endcase
                end

                default: begin
                    // Reserved opcodes act as NOP
                end
            endcase
        end
    end

    // Sequential state update
    integer m;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pc              <= 6'd0;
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
            crc_reg         <= 16'h0000;
            irq_flag        <= 1'b0;
            peer_sync_latch <= 1'b0;
            nrzi_state      <= 1'b1;
            stuff_cnt       <= 3'd0;
            manch_phase     <= 1'b0;
            last_in_bit     <= 1'b1;
            ts_cap          <= 16'h0000;
            prev_in0        <= 1'b0;
            prev_in1        <= 1'b0;
            prev_sync       <= 1'b0;
            prev_peer_irq   <= 1'b0;
            for (m = 0; m < IMEM_DEPTH; m = m + 1) begin
                imem[m] <= 16'h0000;
            end
        end else begin
            // Host IMEM write always allowed
            if (imem_wr_en) begin
                imem[imem_wr_addr[ADDR_W-1:0]] <= imem_wr_data;
            end

            if (soft_rst) begin
                pc              <= 6'd0;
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
                ts_cap          <= 16'h0000;
                prev_in0        <= 1'b0;
                prev_in1        <= 1'b0;
                prev_sync       <= 1'b0;
                prev_peer_irq   <= 1'b0;
            end else begin
                // Update divider counters when lane enabled
                if (lane_en) begin
                    if (div_fast) begin
                        int_cnt  <= 16'd0;
                        frac_acc <= 8'd0;
                    end else if (int_cnt == 16'd0) begin
                        frac_acc <= frac_sum[7:0];
                        int_cnt  <= next_int_cnt;
                    end else begin
                        int_cnt  <= int_cnt - 16'd1;
                    end
                end

                // Execute on tick
                if (tick) begin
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
                        nrzi_state      <= next_nrzi_state;
                        stuff_cnt       <= next_stuff_cnt;
                        manch_phase     <= next_manch_phase;
                        last_in_bit     <= next_last_in_bit;
                        ts_cap          <= next_ts_cap;
                        if (!stalled) begin
                            pc        <= next_pc;
                            delay_cnt <= next_delay_cnt;
                        end
                    end

                    // Update edge history at end of tick
                    prev_in0      <= in0;
                    prev_in1      <= in1;
                    prev_sync     <= sync_in;
                    prev_peer_irq <= peer_irq;
                end

                // Host IRQ clear has priority when pulsed
                if (irq_clr) begin
                    irq_flag <= 1'b0;
                end

                // Incoming peer sync latch always wins so pulses are never lost
                if (peer_sync_in) begin
                    peer_sync_latch <= 1'b1;
                end
            end
        end
    end

endmodule
