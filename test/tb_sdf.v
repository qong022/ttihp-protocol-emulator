// SPDX-FileCopyrightText: © 2026 Sajit Gazula
// SPDX-License-Identifier: Apache-2.0
//
// Post-route SDF back-annotated gate-level testbench (v4-crown)
// Modes:
//   Default (+PERIOD_PS=16666): CHIP_ID, MAGIC ("PE3\0"), SRAM L0 program load,
//     RX FIFO readback (0x5A), PWM dead-time shoot-through check, CONFIG_ERR==0,
//     and clk->uio_out[0] transition delay / pin skew measurement in ps.
//   +GLITCH_SWEEP=1: 256-phase async reset open-drain glitch sweep on uio[7:0].
//
// Honest SDF note: compiles WITHOUT -DFUNCTIONAL so specify blocks stay active.
// Check stdout/stderr verbatim for any Icarus Verilog $sdf_annotate warnings.

`timescale 1ps/1ps

module tb_sdf;
    integer period_ps;
    integer half_ps;
    integer glitch_sweep;
    integer errors;
    integer shoot_through;
    integer seen_mask;
    integer glitch_count;
    integer edge_cnt;
    integer edge_min_ps;
    integer edge_max_ps;
    integer skew_max_ps;
    integer last_clk_ps;
    integer t_uio0_ps;
    integer t_uio1_ps;
    integer meas_active;

    reg clk;
    reg rst_n;
    reg ena;
    reg [7:0] ui_in;
    reg [7:0] uio_in;
    wire [7:0] uo_out;
    wire [7:0] uio_out;
    wire [7:0] uio_oe;

    tt_um_sajitgazula_protocol_emu dut (
        .ui_in  (ui_in),
        .uo_out (uo_out),
        .uio_in (uio_in),
        .uio_out(uio_out),
        .uio_oe (uio_oe),
        .ena    (ena),
        .clk    (clk),
        .rst_n  (rst_n)
    );

`ifdef SDF_ANNOTATE
    initial begin
        $sdf_annotate(`SDF_PATH, dut, , , `SDF_MTM);
    end
`endif

    // Clock generator
    initial begin
        if (!$value$plusargs("PERIOD_PS=%d", period_ps)) period_ps = 16666;
        if (!$value$plusargs("GLITCH_SWEEP=%d", glitch_sweep)) glitch_sweep = 0;
        half_ps = period_ps / 2;
        clk = 1'b0;
        forever begin
            #(half_ps) clk = 1'b1;
            last_clk_ps = $time;
            #(period_ps - half_ps) clk = 1'b0;
        end
    end

    // Edge-delay & skew monitor
    always @(uio_out[0]) begin
        if (meas_active && rst_n && (uio_oe[0] === 1'b1)) begin
            t_uio0_ps = $time;
            if ((t_uio0_ps - last_clk_ps) >= 0 && (t_uio0_ps - last_clk_ps) < period_ps) begin
                if ((t_uio0_ps - last_clk_ps) < edge_min_ps) edge_min_ps = t_uio0_ps - last_clk_ps;
                if ((t_uio0_ps - last_clk_ps) > edge_max_ps) edge_max_ps = t_uio0_ps - last_clk_ps;
                edge_cnt = edge_cnt + 1;
            end
        end
    end

    always @(uio_out[1]) begin
        if (meas_active && rst_n && (uio_oe[1] === 1'b1)) begin
            t_uio1_ps = $time;
            if (t_uio0_ps == t_uio1_ps) begin
                if (0 > skew_max_ps) skew_max_ps = 0;
            end else if ((t_uio1_ps - t_uio0_ps) > 0 && (t_uio1_ps - t_uio0_ps) < (period_ps / 2)) begin
                if ((t_uio1_ps - t_uio0_ps) > skew_max_ps) skew_max_ps = t_uio1_ps - t_uio0_ps;
            end
        end
    end

    task set_spi;
        input cs_n;
        input sclk;
        input mosi;
        begin
            ui_in = {5'b00000, mosi, sclk, cs_n};
        end
    endtask

    task wait_clks;
        input integer n;
        integer k;
        begin
            for (k = 0; k < n; k = k + 1) @(posedge clk);
        end
    endtask

    task spi_xfer;
        input  [7:0] tx;
        output [7:0] rx;
        integer b;
        begin
            rx = 8'h00;
            for (b = 7; b >= 0; b = b - 1) begin
                set_spi(1'b0, 1'b0, tx[b]);
                wait_clks(5);
                rx = {rx[6:0], uo_out[0]};
                set_spi(1'b0, 1'b1, tx[b]);
                wait_clks(5);
            end
            set_spi(1'b0, 1'b0, 1'b0);
        end
    endtask

    task spi_wr1;
        input [6:0] addr;
        input [7:0] val;
        reg [7:0] dummy;
        begin
            set_spi(1'b0, 1'b0, 1'b0);
            wait_clks(4);
            spi_xfer({1'b1, addr}, dummy);
            spi_xfer(val, dummy);
            wait_clks(4);
            set_spi(1'b1, 1'b0, 1'b0);
            wait_clks(4);
        end
    endtask

    task spi_rd1;
        input  [6:0] addr;
        output [7:0] val;
        reg [7:0] dummy;
        begin
            set_spi(1'b0, 1'b0, 1'b0);
            wait_clks(4);
            spi_xfer({1'b0, addr}, dummy);
            spi_xfer(8'h00, val);
            wait_clks(4);
            set_spi(1'b1, 1'b0, 1'b0);
            wait_clks(4);
        end
    endtask

    task spi_wr_word_l0;
        input [15:0] w;
        reg [7:0] dummy;
        begin
            set_spi(1'b0, 1'b0, 1'b0);
            wait_clks(4);
            spi_xfer(8'h96, dummy); // write addr 0x16 (L0 IMEM_DATA_LO, auto-inc)
            spi_xfer(w[7:0], dummy);
            spi_xfer(w[15:8], dummy);
            wait_clks(4);
            set_spi(1'b1, 1'b0, 1'b0);
            wait_clks(4);
        end
    endtask

    reg [7:0] chip_id, m0, m1, m2, m3, rx_b, cfg_err;
    integer p, off_ps, c;

    initial begin
        errors = 0;
        shoot_through = 0;
        seen_mask = 0;
        glitch_count = 0;
        edge_cnt = 0;
        edge_min_ps = 999999;
        edge_max_ps = -1;
        skew_max_ps = 0;
        last_clk_ps = 0;
        t_uio0_ps = 0;
        t_uio1_ps = 0;
        meas_active = 0;
        ena = 1'b1;
        uio_in = 8'hFF;
        set_spi(1'b1, 1'b0, 1'b0);
        rst_n = 1'b0;

        wait_clks(12);
        @(negedge clk);
        rst_n = 1'b1;
        wait_clks(16);

        if (glitch_sweep != 0) begin
            for (p = 0; p < 256; p = p + 1) begin
                // Configure all 8 pins Open-Drain pulling LOW (od_mask=0xFF, sel=8)
                spi_wr1(7'h04, 8'hFF); // od_mask
                spi_wr1(7'h05, 8'h88);
                spi_wr1(7'h06, 8'h88);
                spi_wr1(7'h07, 8'h88);
                spi_wr1(7'h08, 8'h88);
                wait_clks(4);
                // Align to posedge clk, wait phase offset p * period_ps / 256
                @(posedge clk);
                off_ps = (p * period_ps) / 256;
                #(off_ps);
                rst_n = 1'b0;
                // Sample across reset entry window (after small pad settle <= 2ns)
                #2000;
                if ((uio_oe & uio_out) !== 8'h00) glitch_count = glitch_count + 1;
                if (uio_oe !== 8'h00) glitch_count = glitch_count + 1;
                // Hold low 4 clocks, release, check 2-cycle sync holdoff
                wait_clks(4);
                @(negedge clk);
                rst_n = 1'b1;
                @(posedge clk);
                #1000;
                if ((uio_oe & uio_out) !== 8'h00) glitch_count = glitch_count + 1;
                if (uio_oe !== 8'h00) glitch_count = glitch_count + 1;
                wait_clks(16);
            end
            $display("GLITCH_SWEEP_PHASES=256 GLITCH_COUNT=%0d PERIOD_PS=%0d RESULT=%s",
                     glitch_count, period_ps, (glitch_count == 0) ? "PASS" : "FAIL");
            $finish;
        end

        // Standard 3-PVT / Overspeed functional check
        spi_rd1(7'h03, chip_id);
        spi_rd1(7'h38, m0);
        spi_rd1(7'h39, m1);
        spi_rd1(7'h3A, m2);
        spi_rd1(7'h3B, m3);
        if (chip_id !== 8'hA6) errors = errors + 1;
        if ({m0, m1, m2, m3} !== 32'h50453300) errors = errors + 1;

        // Load Lane 0 SRAM program (LDI X,0x5A; PUSH X; IRQ set; PWM dead-time loop)
        spi_wr1(7'h00, 8'h00); // halt
        spi_wr1(7'h0C, 8'hFF); // clear CONFIG_ERR
        spi_wr1(7'h04, 8'h00); // od_mask=0
        spi_wr1(7'h05, 8'h10); // uio0=L0_0, uio1=L0_1
        spi_wr1(7'h0D, 8'h55); // pin_owner lo
        spi_wr1(7'h0E, 8'hAA); // pin_owner hi
        spi_wr1(7'h30, 8'h00); // L0_IMEM_ADDR_HI=0
        spi_wr1(7'h10, 8'h40); // L0 CFG (irq_en=1)
        spi_wr1(7'h12, 8'h01); // div_int_lo = 1
        spi_wr1(7'h13, 8'h00); // div_int_hi = 0
        spi_wr1(7'h14, 8'h00); // div_frac = 0
        spi_wr1(7'h15, 8'h00); // IMEM addr = 0
        spi_wr1(7'h34, 8'h00); // L0 CFG2 = 0

        spi_wr_word_l0(16'h2030);
        spi_wr_word_l0(16'h2133);
        spi_wr_word_l0(16'h905A);
        spi_wr_word_l0(16'h5060);
        spi_wr_word_l0(16'hB000);
        spi_wr_word_l0(16'h2431);
        spi_wr_word_l0(16'h2030);
        spi_wr_word_l0(16'h2432);
        spi_wr_word_l0(16'h2030);
        spi_wr_word_l0(16'h7005);

        spi_wr1(7'h0B, 8'h15); // CMD_STROBE L0 soft_rst|irq_clr|fifo_clr
        meas_active = 1;
        spi_wr1(7'h00, 8'h01); // start Lane 0

        for (c = 0; c < 120; c = c + 1) begin
            @(negedge clk);
            if ((uio_oe[1:0] === 2'b11)) begin
                if ((uio_out[1:0] === 2'b11)) shoot_through = shoot_through + 1;
                if (uio_out[1:0] === 2'b00) seen_mask = seen_mask | 1;
                if (uio_out[1:0] === 2'b01) seen_mask = seen_mask | 2;
                if (uio_out[1:0] === 2'b10) seen_mask = seen_mask | 4;
            end
        end
        meas_active = 0;

        spi_rd1(7'h19, rx_b);
        spi_rd1(7'h0C, cfg_err);
        if (rx_b !== 8'h5A) errors = errors + 1;
        if (cfg_err !== 8'h00) errors = errors + 1;
        if (shoot_through !== 0) errors = errors + 1;
        if (seen_mask !== 7) errors = errors + 1;

        $display("PERIOD_PS=%0d CHIP_ID=0x%02X MAGIC=%02X%02X%02X%02X RX_BYTE=0x%02X CFG_ERR=0x%02X SHOOT_THROUGH=%0d SEEN_MASK=%0d EDGE_CNT=%0d EDGE_MIN_PS=%0d EDGE_MAX_PS=%0d SKEW_MAX_PS=%0d ERRORS=%0d RESULT=%s",
                 period_ps, chip_id, m0, m1, m2, m3, rx_b, cfg_err, shoot_through, seen_mask,
                 edge_cnt, edge_min_ps, edge_max_ps, skew_max_ps, errors,
                 (errors == 0) ? "PASS" : "FAIL");
        $finish;
    end
endmodule
