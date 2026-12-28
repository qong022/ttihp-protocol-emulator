/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Module: spi_loader
 * Clock domain: single 60 MHz `clk` (SPI inputs synchronized via 2-FF/3-FF chains)
 * Reset contract: active-low async `rst_n` resets synchronizers, shift state, and
 *   `host_ready` to 0. Requires `cs_n` held high for >= 8 clk cycles after `rst_sync_n`
 *   rises before asserting `host_ready = 1`.
 * Invariants:
 *   - While `!host_ready`, zero register/FIFO writes and zero RX pops are emitted.
 *   - Rising edge of synchronized `cs_n` aborts any partial SPI frame cleanly with
 *     zero spurious writes or pops.
 *   - Frame format (active-low CS_N, MSB-first, Mode 0):
 *       Byte 0: [7] RW (1=Write, 0=Read), [6:0] ADDR
 *       Byte 1+: Payload bytes
 *         - IMEM LO/HI (0x16/0x17, 0x26/0x27) auto-toggle for burst program loads
 *         - TAPE LO/HI (0x55/0x56) auto-toggle for burst 16-bit tape access
 *         - FIFO regs  (0x18/0x19, 0x28/0x29) stay fixed for burst streaming
 *         - All other addresses auto-increment by 1
 *   - Peek-then-pop on RX FIFOs (0x19/0x29) and Tape high byte (0x56) avoids over-pop.
 */

`default_nettype none

module spi_loader (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       rst_sync_n,

    // SPI pins (asynchronous to clk; synchronized internally)
    input  wire       spi_cs_n,
    input  wire       spi_sclk,
    input  wire       spi_mosi,
    output wire       spi_miso,

    // Startup readiness diagnostics
    output reg        host_ready,
    output reg  [3:0] cs_high_cnt,

    // Register / FIFO bus
    output reg        wr_en,
    output reg  [6:0] wr_addr,
    output reg  [7:0] wr_data,
    output reg  [6:0] rd_addr,
    input  wire [7:0] rd_data,
    output reg        l0_rx_pop,
    output reg        l1_rx_pop,
    output reg        tape_rd_adv
);

    // 2-FF synchronizers + edge detect
    reg [1:0] cs_n_sync;
    reg [2:0] sclk_sync;
    reg [1:0] mosi_sync;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cs_n_sync <= 2'b11;
            sclk_sync <= 3'b000;
            mosi_sync <= 2'b00;
        end else begin
            cs_n_sync <= {cs_n_sync[0], spi_cs_n};
            sclk_sync <= {sclk_sync[1:0], spi_sclk};
            mosi_sync <= {mosi_sync[0], spi_mosi};
        end
    end

    wire cs_active   = ~cs_n_sync[1];
    wire sclk_rise   = (sclk_sync[2:1] == 2'b01);
    wire sclk_fall   = (sclk_sync[2:1] == 2'b10);
    wire mosi_sample = mosi_sync[1];

    // Startup holdoff: CS_n must stay high >= 8 clk cycles after rst_sync_n rises
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            host_ready  <= 1'b0;
            cs_high_cnt <= 4'd0;
        end else if (!rst_sync_n) begin
            host_ready  <= 1'b0;
            cs_high_cnt <= 4'd0;
        end else if (!host_ready) begin
            if (!cs_active) begin
                if (cs_high_cnt == 4'd7) begin
                    host_ready  <= 1'b1;
                    cs_high_cnt <= 4'd8;
                end else begin
                    cs_high_cnt <= cs_high_cnt + 4'd1;
                end
            end else begin
                cs_high_cnt <= 4'd0;
            end
        end
    end

    // SPI shift/command state
    reg [2:0] bit_cnt;
    reg       byte_idx;     // 0 = command header, 1 = payload byte(s)
    reg       cmd_rw;
    reg [6:0] cmd_addr;
    reg [7:0] rx_shift;
    reg [7:0] tx_shift;
    reg [3:0] rd_reload_pipe;

    wire [7:0] rx_next = {rx_shift[6:0], mosi_sample};

    function [6:0] next_burst_addr;
        input [6:0] addr;
        begin
            case (addr)
                7'h16:   next_burst_addr = 7'h17; // L0 IMEM LO -> HI
                7'h17:   next_burst_addr = 7'h16; // L0 IMEM HI -> LO
                7'h26:   next_burst_addr = 7'h27; // L1 IMEM LO -> HI
                7'h27:   next_burst_addr = 7'h26; // L1 IMEM HI -> LO
                7'h55:   next_burst_addr = 7'h56; // TAPE LO -> HI
                7'h56:   next_burst_addr = 7'h55; // TAPE HI -> LO
                7'h18:   next_burst_addr = 7'h18; // L0 TX FIFO (fixed)
                7'h19:   next_burst_addr = 7'h19; // L0 RX FIFO (fixed)
                7'h28:   next_burst_addr = 7'h28; // L1 TX FIFO (fixed)
                7'h29:   next_burst_addr = 7'h29; // L1 RX FIFO (fixed)
                7'h37:   next_burst_addr = 7'h37; // L0 LCT DATA (fixed, internal ptr inc)
                7'h3D:   next_burst_addr = 7'h3D; // L1 LCT DATA (fixed, internal ptr inc)
                default: next_burst_addr = addr + 7'd1;
            endcase
        end
    endfunction

    // Combinational read address so byte 0 end and reload see the right target
    always @(*) begin
        if (cs_active && sclk_rise && (bit_cnt == 3'd7) && (byte_idx == 1'b0) && !rx_next[7]) begin
            rd_addr = rx_next[6:0];
        end else begin
            rd_addr = cmd_addr;
        end
    end

    assign spi_miso = (host_ready && cs_active && byte_idx && !cmd_rw) ? tx_shift[7] : 1'b0;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            bit_cnt        <= 3'd0;
            byte_idx       <= 1'b0;
            cmd_rw         <= 1'b0;
            cmd_addr       <= 7'd0;
            rx_shift       <= 8'h00;
            tx_shift       <= 8'h00;
            rd_reload_pipe <= 4'b0000;
            wr_en          <= 1'b0;
            wr_addr        <= 7'd0;
            wr_data        <= 8'h00;
            l0_rx_pop      <= 1'b0;
            l1_rx_pop      <= 1'b0;
            tape_rd_adv    <= 1'b0;
        end else begin
            // Default 1-cycle strobes
            wr_en          <= 1'b0;
            l0_rx_pop      <= 1'b0;
            l1_rx_pop      <= 1'b0;
            tape_rd_adv    <= 1'b0;
            rd_reload_pipe <= {rd_reload_pipe[2:0], 1'b0};

            if (!host_ready || !cs_active) begin
                // Abort any partial frame cleanly on CS_n high or before host_ready
                bit_cnt        <= 3'd0;
                byte_idx       <= 1'b0;
                cmd_rw         <= 1'b0;
                rx_shift       <= 8'h00;
                tx_shift       <= 8'h00;
                rd_reload_pipe <= 4'b0000;
            end else begin
                // Reload MISO shift register 4 clk cycles after pop so FIFO AND Tape SRAM prefetch settle
                if (rd_reload_pipe[3]) begin
                    tx_shift <= rd_data;
                end

                if (sclk_rise) begin
                    rx_shift <= rx_next;
                    if (bit_cnt == 3'd7) begin
                        bit_cnt <= 3'd0;
                        if (byte_idx == 1'b0) begin
                            // Header byte completed
                            cmd_rw   <= rx_next[7];
                            cmd_addr <= rx_next[6:0];
                            byte_idx <= 1'b1;
                            if (!rx_next[7]) begin
                                tx_shift <= rd_data;
                            end
                        end else begin
                            // Payload byte completed
                            if (cmd_rw) begin
                                wr_en    <= 1'b1;
                                wr_addr  <= cmd_addr;
                                wr_data  <= rx_next;
                                cmd_addr <= next_burst_addr(cmd_addr);
                            end else begin
                                if (cmd_addr == 7'h19) l0_rx_pop   <= 1'b1;
                                if (cmd_addr == 7'h29) l1_rx_pop   <= 1'b1;
                                if (cmd_addr == 7'h56) tape_rd_adv <= 1'b1;
                                cmd_addr          <= next_burst_addr(cmd_addr);
                                rd_reload_pipe[0] <= 1'b1;
                            end
                        end
                    end else begin
                        bit_cnt <= bit_cnt + 3'd1;
                    end
                end else if (sclk_fall && byte_idx && !cmd_rw && (bit_cnt != 3'd0)) begin
                    tx_shift <= {tx_shift[6:0], 1'b0};
                end
            end
        end
    end

endmodule
