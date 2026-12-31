// Formal verification harness for tape_sram.sby
// Proves SRAM bank RW mutual exclusion, MEN discipline, Tape RLE/REPLAY/reserved
// error enforcement, and Lane 1 IMEM write-while-running lockout on sram_subsystem.v.
`default_nettype none

module formal_tape_sram (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        l0_run,
    input  wire        l0_host_wr_en,
    input  wire [8:0]  l0_host_wr_addr,
    input  wire [15:0] l0_host_wr_data,
    input  wire        l0_fetch_ren,
    input  wire [8:0]  l0_fetch_addr,
    input  wire        l1_run,
    input  wire        l1_host_wr_en,
    input  wire [8:0]  l1_host_wr_addr,
    input  wire [15:0] l1_host_wr_data,
    input  wire        l1_fetch_ren,
    input  wire [8:0]  l1_fetch_addr,
    input  wire [1:0]  tape_mode,
    input  wire        tape_arm,
    input  wire        tape_wrap,
    input  wire        tape_clr,
    input  wire [7:0]  tape_div,
    input  wire        tape_start_trig,
    input  wire        tape_stop_trig,
    input  wire        tape_host_wr_en,
    input  wire        tape_host_rd_req,
    input  wire [7:0]  tape_host_addr,
    input  wire [15:0] tape_host_din,
    input  wire [7:0]  bus_sync_in,
    input  wire [15:0] tape_dout
);
    wire        l0_imem_err, l1_imem_err;
    wire        sram_l0_men, sram_l0_wen, sram_l0_ren, l0_dout_valid;
    wire [8:0]  sram_l0_addr;
    wire [15:0] sram_l0_din;
    wire        sram_l1_men, sram_l1_wen, sram_l1_ren, l1_dout_valid;
    wire [8:0]  sram_l1_addr;
    wire [15:0] sram_l1_din;
    wire [15:0] tape_host_rd_buf;
    wire [7:0]  tape_ptr_status, tape_last_addr, tape_out_val;
    wire        tape_full, tape_active, tape_err, tape_out_oe;
    wire        sram_tape_men, sram_tape_wen, sram_tape_ren;
    wire [7:0]  sram_tape_addr;
    wire [15:0] sram_tape_din;

    sram_subsystem dut (
        .clk(clk), .rst_n(rst_n),
        .l0_run(l0_run), .l0_host_wr_en(l0_host_wr_en),
        .l0_host_wr_addr(l0_host_wr_addr), .l0_host_wr_data(l0_host_wr_data),
        .l0_fetch_ren(l0_fetch_ren), .l0_fetch_addr(l0_fetch_addr),
        .l0_imem_err(l0_imem_err),
        .l1_run(l1_run), .l1_host_wr_en(l1_host_wr_en),
        .l1_host_wr_addr(l1_host_wr_addr), .l1_host_wr_data(l1_host_wr_data),
        .l1_fetch_ren(l1_fetch_ren), .l1_fetch_addr(l1_fetch_addr),
        .l1_imem_err(l1_imem_err),
        .sram_l0_men(sram_l0_men), .sram_l0_wen(sram_l0_wen), .sram_l0_ren(sram_l0_ren),
        .sram_l0_addr(sram_l0_addr), .sram_l0_din(sram_l0_din), .l0_dout_valid(l0_dout_valid),
        .sram_l1_men(sram_l1_men), .sram_l1_wen(sram_l1_wen), .sram_l1_ren(sram_l1_ren),
        .sram_l1_addr(sram_l1_addr), .sram_l1_din(sram_l1_din), .l1_dout_valid(l1_dout_valid),
        .tape_mode(tape_mode), .tape_arm(tape_arm), .tape_wrap(tape_wrap),
        .tape_clr(tape_clr), .tape_div(tape_div),
        .tape_start_trig(tape_start_trig), .tape_stop_trig(tape_stop_trig),
        .tape_host_wr_en(tape_host_wr_en), .tape_host_rd_req(tape_host_rd_req),
        .tape_host_addr(tape_host_addr), .tape_host_din(tape_host_din),
        .bus_sync_in(bus_sync_in), .tape_dout(tape_dout),
        .tape_host_rd_buf(tape_host_rd_buf), .tape_ptr_status(tape_ptr_status),
        .tape_last_addr(tape_last_addr), .tape_full(tape_full),
        .tape_active(tape_active), .tape_err(tape_err),
        .tape_out_val(tape_out_val), .tape_out_oe(tape_out_oe),
        .sram_tape_men(sram_tape_men), .sram_tape_wen(sram_tape_wen), .sram_tape_ren(sram_tape_ren),
        .sram_tape_addr(sram_tape_addr), .sram_tape_din(sram_tape_din)
    );

    reg init = 1'b1;
    reg       prev_rst = 1'b0;
    reg       prev_l1_run = 1'b0;
    reg       prev_l1_wr  = 1'b0;
    reg [1:0] prev_mode   = 2'b00;
    reg       prev_clr    = 1'b0;
    reg       prev_twr    = 1'b0;

    always @(posedge clk) begin
        init        <= 1'b0;
        prev_rst    <= rst_n;
        prev_l1_run <= l1_run;
        prev_l1_wr  <= l1_host_wr_en;
        prev_mode   <= tape_mode;
        prev_clr    <= tape_clr;
        prev_twr    <= tape_host_wr_en;
    end
    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        if (!init) begin
            // Unconditional SRAM protocol invariants across ALL 3 banks
            assert(!(sram_l0_wen && sram_l0_ren));
            assert(!(sram_l1_wen && sram_l1_ren));
            assert(!(sram_tape_wen && sram_tape_ren));
            if (sram_l0_wen || sram_l0_ren)     assert(sram_l0_men);
            if (sram_l1_wen || sram_l1_ren)     assert(sram_l1_men);
            if (sram_tape_wen || sram_tape_ren) assert(sram_tape_men);

            if (!rst_n) begin
                assert(!sram_l0_men && !sram_l1_men && !sram_tape_men);
                assert(!sram_l0_wen && !sram_l1_wen && !sram_tape_wen);
                assert(!tape_active && !tape_out_oe);
            end else if (prev_rst) begin
                // Lane 1 IMEM write-while-running lockout
                if (prev_l1_run && prev_l1_wr) begin
                    assert(l1_imem_err);
                    assert(!sram_l1_wen);
                end
                // Tape mode safety rules (when not cleared)
                if (!prev_clr) begin
                    if (prev_mode == 2'b01 && prev_twr) assert(tape_err);
                    if (prev_mode == 2'b10 && prev_twr) assert(tape_err);
                    if (prev_mode == 2'b11) begin
                        assert(tape_err);
                        assert(!tape_active);
                        assert(!tape_out_oe);
                    end
                    if (prev_mode == 2'b00) begin
                        assert(!tape_active);
                        assert(!tape_out_oe);
                    end
                end
            end

            // Reachability covers (non-vacuity)
            cover(rst_n && tape_mode == 2'b01 && sram_tape_wen);
            cover(rst_n && tape_mode == 2'b10 && tape_out_oe && sram_tape_ren);
            cover(rst_n && l1_imem_err);
            cover(rst_n && tape_err && tape_mode == 2'b11);
        end
    end
endmodule
