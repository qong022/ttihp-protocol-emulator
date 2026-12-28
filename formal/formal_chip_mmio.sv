// Formal verification harness for chip_mmio.sby (black-box top reset/SPI/IRQ invariants — zero hierarchical refs)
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
    reg [3:0] post_rst_cnt = 4'd0;
    always @(posedge clk) begin
        init <= 1'b0;
        if (!rst_n) post_rst_cnt <= 4'd0;
        else if (post_rst_cnt < 4'd15) post_rst_cnt <= post_rst_cnt + 4'd1;
    end
    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        if (!init) begin
            // Reset clamp holds across async reset entry and 2-FF sync release
            if (!rst_n || (post_rst_cnt < 4'd2)) begin
                assert(uio_oe == 8'h00);
            end
            // No spurious SPI MISO activity before CS_n holdoff completes
            if (!rst_n || (post_rst_cnt < 4'd8)) begin
                assert(uo_out[0] == 1'b0);
            end
            // IRQ_N stays deasserted (high) while no lane is running after reset
            if (rst_n && (post_rst_cnt < 4'd4)) begin
                assert(uo_out[1] == 1'b1);
                assert(uo_out[3:2] == 2'b00);
            end
            cover(rst_n && (post_rst_cnt >= 4'd10) && !ui_in[0]);
            cover(rst_n && (post_rst_cnt >= 4'd6) && ui_in[0]);
        end
    end
endmodule
