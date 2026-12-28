/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Module: sram_subsystem
 * Clock domain: single 60 MHz `clk`
 * Reset contract: active-low async `rst_n` resets ALL registered SRAM control/address/data
 *   outputs (`*_men`, `*_wen`, `*_ren`, `*_addr`, `*_din`) to 0, preventing any spurious
 *   macro writes across reset.
 * Invariants:
 *   - ZERO external chip pads drive any SRAM macro pin directly; every macro input is
 *     driven directly from a flip-flop in this module.
 *   - Bank-ownership arbitration:
 *       * For L0/L1 IMEM (512 x 16): host write while `lane_run == 1` is BLOCKED and
 *         asserts `imem_err` (feeds sticky CONFIG_ERR[0]/[1]). Read and write are never
 *         asserted simultaneously on a bank.
 *       * For shared Tape SRAM (1024 x 16):
 *           mode 2'b00 = HOST_RW (host reads/writes 16-bit words via TAPE_PTR)
 *           mode 2'b01 = CAPTURE_RLE (records {bus_sync_in[7:0], run_len[7:0]} on change
 *                        or max run 255, optional wrap or stop-on-full)
 *           mode 2'b10 = REPLAY (streams stored {pin_val[7:0], dur_ticks[7:0]} to owned pins)
 *         Host read/write while mode != 2'b00 && tape_active sets `tape_err` (CONFIG_ERR[2]).
 */

`default_nettype none

module sram_subsystem (
    input  wire        clk,
    input  wire        rst_n,

    // Lane 0 IMEM host + fetch interface
    input  wire        l0_run,
    input  wire        l0_host_wr_en,
    input  wire [8:0]  l0_host_wr_addr,
    input  wire [15:0] l0_host_wr_data,
    input  wire        l0_fetch_ren,
    input  wire [8:0]  l0_fetch_addr,
    output reg         l0_imem_err,

    // Lane 1 IMEM host + fetch interface
    input  wire        l1_run,
    input  wire        l1_host_wr_en,
    input  wire [8:0]  l1_host_wr_addr,
    input  wire [15:0] l1_host_wr_data,
    input  wire        l1_fetch_ren,
    input  wire [8:0]  l1_fetch_addr,
    output reg         l1_imem_err,

    // Registered outputs to u_sram_l0 (RM_IHPSG13_1P_512x16_c2_bm_bist)
    output reg         sram_l0_men,
    output reg         sram_l0_wen,
    output reg         sram_l0_ren,
    output reg  [8:0]  sram_l0_addr,
    output reg  [15:0] sram_l0_din,
    output reg         l0_dout_valid,

    // Registered outputs to u_sram_l1 (RM_IHPSG13_1P_512x16_c2_bm_bist)
    output reg         sram_l1_men,
    output reg         sram_l1_wen,
    output reg         sram_l1_ren,
    output reg  [8:0]  sram_l1_addr,
    output reg  [15:0] sram_l1_din,
    output reg         l1_dout_valid,

    // Tape SRAM control & host interface
    input  wire [1:0]  tape_mode,       // 00=HOST_RW, 01=CAPTURE_RLE, 10=REPLAY
    input  wire        tape_arm,        // arm/enable active mode
    input  wire        tape_wrap,       // wrap pointer on full/end
    input  wire        tape_clr,        // pulse clear pointers/status
    input  wire [7:0]  tape_div,        // divider minus 1
    input  wire        tape_start_trig, // reflex start trigger
    input  wire        tape_stop_trig,  // reflex stop trigger
    input  wire        tape_host_wr_en,
    input  wire        tape_host_rd_req,
    input  wire [9:0]  tape_host_addr,
    input  wire [15:0] tape_host_din,
    input  wire [7:0]  bus_sync_in,
    input  wire [15:0] tape_dout,       // from u_sram_tape A_DOUT

    output reg  [15:0] tape_host_rd_buf,
    output reg  [9:0]  tape_ptr_status,
    output reg  [9:0]  tape_last_addr,
    output reg         tape_full,
    output reg         tape_active,
    output reg         tape_err,
    output reg  [7:0]  tape_out_val,
    output reg         tape_out_oe,

    // Registered outputs to u_sram_tape (RM_IHPSG13_1P_1024x16_c2_bm_bist)
    output reg         sram_tape_men,
    output reg         sram_tape_wen,
    output reg         sram_tape_ren,
    output reg  [9:0]  sram_tape_addr,
    output reg  [15:0] sram_tape_din
);

    // -----------------------------------------------------------------------
    // L0 / L1 IMEM registered arbitration (host wr blocked while running)
    // -----------------------------------------------------------------------
    reg l0_ren_d1;
    reg l1_ren_d1;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sram_l0_men   <= 1'b0;
            sram_l0_wen   <= 1'b0;
            sram_l0_ren   <= 1'b0;
            sram_l0_addr  <= 9'd0;
            sram_l0_din   <= 16'h0000;
            l0_ren_d1     <= 1'b0;
            l0_dout_valid <= 1'b0;
            l0_imem_err   <= 1'b0;

            sram_l1_men   <= 1'b0;
            sram_l1_wen   <= 1'b0;
            sram_l1_ren   <= 1'b0;
            sram_l1_addr  <= 9'd0;
            sram_l1_din   <= 16'h0000;
            l1_ren_d1     <= 1'b0;
            l1_dout_valid <= 1'b0;
            l1_imem_err   <= 1'b0;
        end else begin
            // Track SRAM 1-edge read latency after registered request:
            // Cycle T: sram_*_ren=1 latched by SRAM at edge T->T+1
            // Cycle T+1: A_DOUT valid & *_dout_valid=1
            l0_ren_d1     <= sram_l0_ren;
            l0_dout_valid <= sram_l0_ren;
            l1_ren_d1     <= sram_l1_ren;
            l1_dout_valid <= sram_l1_ren;

            // Default idle
            sram_l0_men <= 1'b0;
            sram_l0_wen <= 1'b0;
            sram_l0_ren <= 1'b0;
            l0_imem_err <= 1'b0;

            if (l0_host_wr_en) begin
                if (l0_run) begin
                    l0_imem_err <= 1'b1; // illegal write while running
                end else begin
                    sram_l0_men  <= 1'b1;
                    sram_l0_wen  <= 1'b1;
                    sram_l0_ren  <= 1'b0;
                    sram_l0_addr <= l0_host_wr_addr;
                    sram_l0_din  <= l0_host_wr_data;
                end
            end else if (l0_run && l0_fetch_ren) begin
                sram_l0_men  <= 1'b1;
                sram_l0_wen  <= 1'b0;
                sram_l0_ren  <= 1'b1;
                sram_l0_addr <= l0_fetch_addr;
            end

            // Lane 1
            sram_l1_men <= 1'b0;
            sram_l1_wen <= 1'b0;
            sram_l1_ren <= 1'b0;
            l1_imem_err <= 1'b0;

            if (l1_host_wr_en) begin
                if (l1_run) begin
                    l1_imem_err <= 1'b1;
                end else begin
                    sram_l1_men  <= 1'b1;
                    sram_l1_wen  <= 1'b1;
                    sram_l1_ren  <= 1'b0;
                    sram_l1_addr <= l1_host_wr_addr;
                    sram_l1_din  <= l1_host_wr_data;
                end
            end else if (l1_run && l1_fetch_ren) begin
                sram_l1_men  <= 1'b1;
                sram_l1_wen  <= 1'b0;
                sram_l1_ren  <= 1'b1;
                sram_l1_addr <= l1_fetch_addr;
            end
        end
    end

    // -----------------------------------------------------------------------
    // Shared 1024 x 16 Tape SRAM Subsystem (HOST_RW / CAPTURE_RLE / REPLAY)
    // -----------------------------------------------------------------------
    reg [7:0] div_cnt;
    reg [7:0] cap_prev_bus;
    reg [7:0] cap_run_len;
    reg       cap_have_prev;
    reg [1:0] host_rd_pipe;
    reg [1:0] rep_state;     // 0=REQ, 1=WAIT, 2=HOLD
    reg [7:0] rep_dur_cnt;
    reg [9:0] rep_ptr;
    reg [9:0] cap_ptr;

    wire div_tick = (div_cnt == 8'd0);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sram_tape_men    <= 1'b0;
            sram_tape_wen    <= 1'b0;
            sram_tape_ren    <= 1'b0;
            sram_tape_addr   <= 10'd0;
            sram_tape_din    <= 16'h0000;
            tape_host_rd_buf <= 16'h0000;
            tape_ptr_status  <= 10'd0;
            tape_last_addr   <= 10'd0;
            tape_full        <= 1'b0;
            tape_active      <= 1'b0;
            tape_err         <= 1'b0;
            tape_out_val     <= 8'h00;
            tape_out_oe      <= 1'b0;
            div_cnt          <= 8'd0;
            cap_prev_bus     <= 8'h00;
            cap_run_len      <= 8'd0;
            cap_have_prev    <= 1'b0;
            host_rd_pipe     <= 2'b00;
            rep_state        <= 2'd0;
            rep_dur_cnt      <= 8'd0;
            rep_ptr          <= 10'd0;
            cap_ptr          <= 10'd0;
        end else begin
            sram_tape_men <= 1'b0;
            sram_tape_wen <= 1'b0;
            sram_tape_ren <= 1'b0;
            tape_err      <= 1'b0;
            host_rd_pipe  <= {host_rd_pipe[0], 1'b0};

            if (host_rd_pipe[1]) begin
                tape_host_rd_buf <= tape_dout;
            end

            if (tape_clr) begin
                tape_ptr_status <= 10'd0;
                tape_last_addr  <= 10'd0;
                tape_full       <= 1'b0;
                tape_active     <= 1'b0;
                tape_out_val    <= 8'h00;
                tape_out_oe     <= 1'b0;
                div_cnt         <= 8'd0;
                cap_run_len     <= 8'd0;
                cap_have_prev   <= 1'b0;
                rep_state       <= 2'd0;
                rep_dur_cnt     <= 8'd0;
                rep_ptr         <= 10'd0;
                cap_ptr         <= 10'd0;
            end else begin
                // Divider update
                if (div_cnt == 8'd0) begin
                    div_cnt <= tape_div;
                end else begin
                    div_cnt <= div_cnt - 8'd1;
                end

                case (tape_mode)
                    2'b00: begin
                        // HOST_RW
                        tape_active <= 1'b0;
                        tape_out_oe <= 1'b0;
                        tape_ptr_status <= tape_host_addr;
                        if (tape_host_wr_en) begin
                            sram_tape_men  <= 1'b1;
                            sram_tape_wen  <= 1'b1;
                            sram_tape_ren  <= 1'b0;
                            sram_tape_addr <= tape_host_addr;
                            sram_tape_din  <= tape_host_din;
                            if (tape_host_addr > tape_last_addr) begin
                                tape_last_addr <= tape_host_addr;
                            end
                        end else if (tape_host_rd_req) begin
                            sram_tape_men   <= 1'b1;
                            sram_tape_wen   <= 1'b0;
                            sram_tape_ren   <= 1'b1;
                            sram_tape_addr  <= tape_host_addr;
                            host_rd_pipe[0] <= 1'b1;
                        end
                    end

                    2'b01: begin
                        // CAPTURE_RLE: {bus_state[7:0], run_len[7:0]}
                        tape_out_oe     <= 1'b0;
                        tape_ptr_status <= cap_ptr;
                        if (tape_host_wr_en) begin
                            tape_err <= 1'b1; // illegal host write in capture mode
                        end
                        if (!tape_arm) begin
                            tape_active   <= 1'b0;
                            cap_have_prev <= 1'b0;
                        end else if (tape_stop_trig && tape_active) begin
                            // Flush final run on stop trigger
                            tape_active <= 1'b0;
                            if (cap_have_prev && (!tape_full || tape_wrap)) begin
                                sram_tape_men  <= 1'b1;
                                sram_tape_wen  <= 1'b1;
                                sram_tape_addr <= cap_ptr;
                                sram_tape_din  <= {cap_prev_bus, cap_run_len};
                                tape_last_addr <= cap_ptr;
                                cap_ptr        <= cap_ptr + 10'd1;
                                if (cap_ptr == 10'd1023 && !tape_wrap) tape_full <= 1'b1;
                            end
                            cap_have_prev <= 1'b0;
                        end else if (!tape_full || tape_wrap) begin
                            if (!tape_active && tape_start_trig) begin
                                tape_active <= 1'b1;
                            end
                            if (tape_active && div_tick) begin
                                if (!cap_have_prev) begin
                                    cap_prev_bus  <= bus_sync_in;
                                    cap_run_len   <= 8'd1;
                                    cap_have_prev <= 1'b1;
                                end else if ((bus_sync_in == cap_prev_bus) && (cap_run_len != 8'd255)) begin
                                    cap_run_len <= cap_run_len + 8'd1;
                                end else begin
                                    sram_tape_men  <= 1'b1;
                                    sram_tape_wen  <= 1'b1;
                                    sram_tape_addr <= cap_ptr;
                                    sram_tape_din  <= {cap_prev_bus, cap_run_len};
                                    tape_last_addr <= cap_ptr;
                                    cap_prev_bus   <= bus_sync_in;
                                    cap_run_len    <= 8'd1;
                                    if (cap_ptr == 10'd1023) begin
                                        if (tape_wrap) begin
                                            cap_ptr <= 10'd0;
                                        end else begin
                                            tape_full   <= 1'b1;
                                            tape_active <= 1'b0;
                                        end
                                    end else begin
                                        cap_ptr <= cap_ptr + 10'd1;
                                    end
                                end
                            end
                        end
                    end

                    2'b10: begin
                        // REPLAY: streams {pin_val[7:0], dur_ticks[7:0]}
                        tape_ptr_status <= rep_ptr;
                        if (tape_host_wr_en) begin
                            tape_err <= 1'b1;
                        end
                        if (!tape_arm) begin
                            tape_active <= 1'b0;
                            tape_out_oe <= 1'b0;
                            rep_state   <= 2'd0;
                        end else begin
                            tape_active <= 1'b1;
                            tape_out_oe <= 1'b1;
                            case (rep_state)
                                2'd0: begin
                                    sram_tape_men  <= 1'b1;
                                    sram_tape_ren  <= 1'b1;
                                    sram_tape_addr <= rep_ptr;
                                    rep_state      <= 2'd1;
                                end
                                2'd1: begin
                                    // SRAM latching address this edge
                                    rep_state <= 2'd2;
                                end
                                2'd2: begin
                                    // A_DOUT valid this cycle
                                    tape_out_val <= tape_dout[15:8];
                                    rep_dur_cnt  <= (tape_dout[7:0] == 8'd0) ? 8'd0 : (tape_dout[7:0] - 8'd1);
                                    rep_state    <= 2'd3;
                                end
                                default: begin
                                    if (div_tick) begin
                                        if (rep_dur_cnt == 8'd0) begin
                                            if (rep_ptr >= tape_last_addr) begin
                                                if (tape_wrap) begin
                                                    rep_ptr   <= 10'd0;
                                                    rep_state <= 2'd0;
                                                end else begin
                                                    tape_active <= 1'b0;
                                                    tape_out_oe <= 1'b0;
                                                    rep_state   <= 2'd0;
                                                end
                                            end else begin
                                                rep_ptr   <= rep_ptr + 10'd1;
                                                rep_state <= 2'd0;
                                            end
                                        end else begin
                                            rep_dur_cnt <= rep_dur_cnt - 8'd1;
                                        end
                                    end
                                end
                            endcase
                        end
                    end

                    default: begin
                        // Reserved mode 2'b11 flags CONFIG_ERR[2]
                        tape_active <= 1'b0;
                        tape_out_oe <= 1'b0;
                        tape_err    <= 1'b1;
                    end
                endcase
            end
        end
    end

endmodule
