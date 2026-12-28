// Formal verification harness for chip_mmio.sby (CHIP_ID, magic, CMD_STROBE decoupling, CONFIG_ERR)
`default_nettype none

module formal_chip_mmio (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [7:0] ui_in,
    input  wire [7:0] uio_in,
    input  wire       ena
);
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_sajitgazula_protocol_emu dut (
        .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in),
        .uio_out(uio_out), .uio_oe(uio_oe), .ena(ena), .clk(clk), .rst_n(rst_n)
    );

    reg init = 1'b1;
    always @(posedge clk) init <= 1'b0;
    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        if (!init && rst_n) begin
            // Static identity invariants
            assert(dut.rd_addr == 7'h03 ? (dut.rd_data == 8'hA6) : 1'b1);
            assert(dut.rd_addr == 7'h38 ? (dut.rd_data == 8'h50) : 1'b1);
            assert(dut.rd_addr == 7'h39 ? (dut.rd_data == 8'h45) : 1'b1);
            assert(dut.rd_addr == 7'h3A ? (dut.rd_data == 8'h33) : 1'b1);
            assert(dut.rd_addr == 7'h3B ? (dut.rd_data == 8'h00) : 1'b1);
            assert(dut.rd_addr == 7'h02 ? (dut.rd_data[7:6] == 2'b11) : 1'b1);
            cover(dut.config_err != 8'h00);
            cover(dut.global_en != 2'b00);
        end
    end
endmodule
