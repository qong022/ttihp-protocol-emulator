// Formal verification harness for core_isa.sby (SRAM bank non-collision & registered outputs)
`default_nettype none

module formal_core_isa (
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
    input  wire [9:0]  tape_host_addr,
    input  wire [15:0] tape_host_din,
    input  wire [7:0]  bus_sync_in,
    input  wire [15:0] tape_dout
);
    wire l0_imem_err, l1_imem_err, tape_err, l0_dout_valid, l1_dout_valid;
    wire sram_l0_men, sram_l0_wen, sram_l0_ren;
    wire [8:0] sram_l0_addr;
    wire [15:0] sram_l0_din;
    wire sram_l1_men, sram_l1_wen, sram_l1_ren;
    wire [8:0] sram_l1_addr;
    wire [15:0] sram_l1_din;
    wire [15:0] tape_host_rd_buf;
    wire [9:0] tape_ptr_status, tape_last_addr;
    wire tape_full, tape_active, tape_out_oe;
    wire [7:0] tape_out_val;
    wire sram_tape_men, sram_tape_wen, sram_tape_ren;
    wire [9:0] sram_tape_addr;
    wire [15:0] sram_tape_din;

    sram_subsystem dut (
        .clk(clk), .rst_n(rst_n),
        .l0_run(l0_run), .l0_host_wr_en(l0_host_wr_en), .l0_host_wr_addr(l0_host_wr_addr),
        .l0_host_wr_data(l0_host_wr_data), .l0_fetch_ren(l0_fetch_ren), .l0_fetch_addr(l0_fetch_addr),
        .l0_imem_err(l0_imem_err),
        .l1_run(l1_run), .l1_host_wr_en(l1_host_wr_en), .l1_host_wr_addr(l1_host_wr_addr),
        .l1_host_wr_data(l1_host_wr_data), .l1_fetch_ren(l1_fetch_ren), .l1_fetch_addr(l1_fetch_addr),
        .l1_imem_err(l1_imem_err),
        .sram_l0_men(sram_l0_men), .sram_l0_wen(sram_l0_wen), .sram_l0_ren(sram_l0_ren),
        .sram_l0_addr(sram_l0_addr), .sram_l0_din(sram_l0_din), .l0_dout_valid(l0_dout_valid),
        .sram_l1_men(sram_l1_men), .sram_l1_wen(sram_l1_wen), .sram_l1_ren(sram_l1_ren),
        .sram_l1_addr(sram_l1_addr), .sram_l1_din(sram_l1_din), .l1_dout_valid(l1_dout_valid),
        .tape_mode(tape_mode), .tape_arm(tape_arm), .tape_wrap(tape_wrap), .tape_clr(tape_clr),
        .tape_div(tape_div), .tape_start_trig(tape_start_trig), .tape_stop_trig(tape_stop_trig),
        .tape_host_wr_en(tape_host_wr_en), .tape_host_rd_req(tape_host_rd_req),
        .tape_host_addr(tape_host_addr), .tape_host_din(tape_host_din),
        .bus_sync_in(bus_sync_in), .tape_dout(tape_dout),
        .tape_host_rd_buf(tape_host_rd_buf), .tape_ptr_status(tape_ptr_status),
        .tape_last_addr(tape_last_addr), .tape_full(tape_full), .tape_active(tape_active),
        .tape_err(tape_err), .tape_out_val(tape_out_val), .tape_out_oe(tape_out_oe),
        .sram_tape_men(sram_tape_men), .sram_tape_wen(sram_tape_wen), .sram_tape_ren(sram_tape_ren),
        .sram_tape_addr(sram_tape_addr), .sram_tape_din(sram_tape_din)
    );

    reg init = 1'b1;
    reg prev_rst_n = 1'b0, prev_l0_run = 1'b0, prev_l0_wr = 1'b0;
    always @(posedge clk) begin
        init <= 1'b0;
        prev_rst_n <= rst_n;
        prev_l0_run <= l0_run;
        prev_l0_wr <= l0_host_wr_en;
    end
    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        if (!init && rst_n) begin
            // Never read and write the same SRAM macro simultaneously
            assert(!(sram_l0_wen && sram_l0_ren));
            assert(!(sram_l1_wen && sram_l1_ren));
            assert(!(sram_tape_wen && sram_tape_ren));
            // Illegal host IMEM write while running MUST NOT assert WEN and MUST flag err
            if (prev_rst_n && prev_l0_run && prev_l0_wr) begin
                assert(!sram_l0_wen);
                assert(l0_imem_err);
            end
            cover(sram_l0_wen && !sram_l0_ren);
            cover(sram_tape_wen && (tape_mode == 2'b01));
        end
    end
endmodule
