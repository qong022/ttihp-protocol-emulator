// Formal verification harness for hostport.sby (host_ready holdoff, CS_n abort, zero spurious writes)
`default_nettype none

module formal_hostport (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       rst_sync_n,
    input  wire       spi_cs_n,
    input  wire       spi_sclk,
    input  wire       spi_mosi,
    input  wire [7:0] rd_data
);
    wire spi_miso, host_ready, wr_en, l0_rx_pop, l1_rx_pop, tape_rd_adv;
    wire [3:0] cs_high_cnt;
    wire [6:0] wr_addr, rd_addr;
    wire [7:0] wr_data;

    spi_loader dut (
        .clk(clk), .rst_n(rst_n), .rst_sync_n(rst_sync_n),
        .spi_cs_n(spi_cs_n), .spi_sclk(spi_sclk), .spi_mosi(spi_mosi), .spi_miso(spi_miso),
        .host_ready(host_ready), .cs_high_cnt(cs_high_cnt),
        .wr_en(wr_en), .wr_addr(wr_addr), .wr_data(wr_data),
        .rd_addr(rd_addr), .rd_data(rd_data),
        .l0_rx_pop(l0_rx_pop), .l1_rx_pop(l1_rx_pop), .tape_rd_adv(tape_rd_adv)
    );

    reg init = 1'b1;
    reg prev_ready = 1'b0;
    reg prev_rst_sync_n = 1'b0;
    reg [1:0] ref_cs_sync = 2'b11;
    reg [3:0] ref_high_streak = 4'd0;
    always @(posedge clk) begin
        init <= 1'b0;
        prev_ready <= host_ready;
        prev_rst_sync_n <= rst_sync_n;
        if (!rst_n) begin
            ref_cs_sync     <= 2'b11;
            ref_high_streak <= 4'd0;
        end else begin
            ref_cs_sync <= {ref_cs_sync[0], spi_cs_n};
            if (!rst_sync_n || !ref_cs_sync[1]) begin
                ref_high_streak <= 4'd0;
            end else if (ref_high_streak < 4'd15) begin
                ref_high_streak <= ref_high_streak + 4'd1;
            end
        end
    end
    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        if (!init && rst_n) begin
            // Zero spurious writes or pops before host_ready asserts
            if (!prev_ready) begin
                assert(!wr_en);
                assert(!l0_rx_pop);
                assert(!l1_rx_pop);
                assert(!tape_rd_adv);
                assert(!spi_miso);
            end
            // Startup holdoff: host_ready cannot assert until cs_n_sync stayed high >= 8 clk after rst_sync_n
            if (!prev_ready && host_ready) begin
                assert(ref_high_streak >= 4'd8);
            end
            // If rst_sync_n was low on the previous edge, host_ready MUST be low now
            if (!prev_rst_sync_n) begin
                assert(!host_ready);
            end
            cover(host_ready && wr_en);
            cover(host_ready && !spi_cs_n && spi_miso);
        end
    end
endmodule
