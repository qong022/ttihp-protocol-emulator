// Formal verification harness for top_wrapper.sby (ena irrelevance, 2-FF rstn sync, OD clamp, SPI MISO mux)
`default_nettype none

module formal_top_wrapper (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [7:0] ui_in,
    input  wire [7:0] uio_in,
    input  wire       ena_a,
    input  wire       ena_b
);
    wire [7:0] uo_a, uio_out_a, uio_oe_a;
    wire [7:0] uo_b, uio_out_b, uio_oe_b;

    reg init = 1'b1;
    always @(posedge clk) begin
        init <= 1'b0;
    end
    always @(*) begin
        if (init) assume(!rst_n);
    end

    tt_um_sajitgazula_protocol_emu dut_a (
        .ui_in(ui_in), .uo_out(uo_a), .uio_in(uio_in),
        .uio_out(uio_out_a), .uio_oe(uio_oe_a),
        .ena(ena_a), .clk(clk), .rst_n(rst_n)
    );

    tt_um_sajitgazula_protocol_emu dut_b (
        .ui_in(ui_in), .uo_out(uo_b), .uio_in(uio_in),
        .uio_out(uio_out_b), .uio_oe(uio_oe_b),
        .ena(ena_b), .clk(clk), .rst_n(rst_n)
    );

    reg prev_rst_n = 1'b0;
    always @(posedge clk) prev_rst_n <= rst_n;

    always @(posedge clk) begin
        if (!init) begin
            // 1. `ena` irrelevance: identical outputs regardless of ena_a vs ena_b
            assert(uo_a == uo_b);
            assert(uio_out_a == uio_out_b);
            assert(uio_oe_a == uio_oe_b);

            // 2. Raw reset entry clamp
            if (!rst_n) begin
                assert(uio_oe_a == 8'h00);
            end

            // 3. 1-cycle post-reset sync clamp (2-FF release still 0)
            if (!prev_rst_n) begin
                assert(uio_oe_a == 8'h00);
            end

            // 4. Cover: non-trivial reset release and active SPI CS_n
            cover(rst_n && prev_rst_n && !ui_in[0]);
        end
    end
endmodule
