/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Host SPI Mode 0 Slave Loader synchronized into the 60 MHz system clock domain.
 * Frame format (active-low CS_N, MSB-first):
 *   Byte 0: [7] RW (1=Write, 0=Read), [6:0] ADDR
 *   Byte 1+: Data bytes
 *     - IMEM LO/HI (0x16/0x17, 0x26/0x27) auto-toggle for burst program loads
 *     - FIFO regs  (0x18/0x19, 0x28/0x29) stay fixed for burst streaming
 *     - All other addresses auto-increment by 1
 * Reads use peek-then-pop on RX FIFOs so single-byte and burst reads never over-pop.
 */

`default_nettype none

module spi_loader (
    input  wire       clk,
    input  wire       rst_n,

    // SPI pins (asynchronous to clk; synchronized internally)
    input  wire       spi_cs_n,
    input  wire       spi_sclk,
    input  wire       spi_mosi,
    output wire       spi_miso,

    // Register / FIFO bus
    output reg        wr_en,
    output reg  [6:0] wr_addr,
    output reg  [7:0] wr_data,
    output reg  [6:0] rd_addr,
    input  wire [7:0] rd_data,
    output reg        l0_rx_pop,
    output reg        l1_rx_pop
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

    // SPI shift/command state
    reg [2:0] bit_cnt;
    reg       byte_idx;     // 0 = command header, 1 = payload byte(s)
    reg       cmd_rw;
    reg [6:0] cmd_addr;
    reg [7:0] rx_shift;
    reg [7:0] tx_shift;
    reg [1:0] rd_reload_pipe;

    wire [7:0] rx_next = {rx_shift[6:0], mosi_sample};

    function [6:0] next_burst_addr;
        input [6:0] addr;
        begin
            case (addr)
                7'h16:   next_burst_addr = 7'h17; // L0 IMEM LO -> HI
                7'h17:   next_burst_addr = 7'h16; // L0 IMEM HI -> LO
                7'h26:   next_burst_addr = 7'h27; // L1 IMEM LO -> HI
                7'h27:   next_burst_addr = 7'h26; // L1 IMEM HI -> LO
                7'h18:   next_burst_addr = 7'h18; // L0 TX FIFO (fixed)
                7'h19:   next_burst_addr = 7'h19; // L0 RX FIFO (fixed)
                7'h28:   next_burst_addr = 7'h28; // L1 TX FIFO (fixed)
                7'h29:   next_burst_addr = 7'h29; // L1 RX FIFO (fixed)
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

    assign spi_miso = (cs_active && byte_idx && !cmd_rw) ? tx_shift[7] : 1'b0;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            bit_cnt   <= 3'd0;
            byte_idx  <= 1'b0;
            cmd_rw    <= 1'b0;
            cmd_addr  <= 7'd0;
            rx_shift       <= 8'h00;
            tx_shift       <= 8'h00;
            rd_reload_pipe <= 2'b00;
            wr_en          <= 1'b0;
            wr_addr        <= 7'd0;
            wr_data        <= 8'h00;
            l0_rx_pop      <= 1'b0;
            l1_rx_pop      <= 1'b0;
        end else begin
            // Default 1-cycle strobes
            wr_en          <= 1'b0;
            l0_rx_pop      <= 1'b0;
            l1_rx_pop      <= 1'b0;
            rd_reload_pipe <= {rd_reload_pipe[0], 1'b0};

            if (!cs_active) begin
                bit_cnt        <= 3'd0;
                byte_idx       <= 1'b0;
                cmd_rw         <= 1'b0;
                rx_shift       <= 8'h00;
                tx_shift       <= 8'h00;
                rd_reload_pipe <= 2'b00;
            end else begin
                // Reload MISO shift register 2 clk cycles after pop so FIFO rd_ptr has updated
                if (rd_reload_pipe[1]) begin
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
                                // Preload first read byte immediately (bit 7 ready on MISO)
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
                                // Peek-then-pop: pop RX FIFO now that host sampled all 8 bits
                                if (cmd_addr == 7'h19) l0_rx_pop <= 1'b1;
                                if (cmd_addr == 7'h29) l1_rx_pop <= 1'b1;
                                cmd_addr          <= next_burst_addr(cmd_addr);
                                rd_reload_pipe[0] <= 1'b1;
                            end
                        end
                    end else begin
                        bit_cnt <= bit_cnt + 3'd1;
                    end
                end else if (sclk_fall && byte_idx && !cmd_rw && (bit_cnt != 3'd0)) begin
                    // Advance MISO on falling edge for bits 6..0 (bit 7 held while bit_cnt==0)
                    tx_shift <= {tx_shift[6:0], 1'b0};
                end
            end
        end
    end

endmodule
