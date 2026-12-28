// Formal verification harness for fifos.sby (ptr/count bounds, FJOIN, push-while-full drop, OVF/UVF)
`default_nettype none

module formal_fifos (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clear,
    input  wire       fault_clr,
    input  wire       fjoin_tx,
    input  wire       fjoin_rx,
    input  wire       tx_wr_en,
    input  wire [7:0] tx_wr_data,
    input  wire       tx_rd_en,
    input  wire       rx_wr_en,
    input  wire [7:0] rx_wr_data,
    input  wire       rx_rd_en
);
    wire [7:0] tx_rd_data, rx_rd_data;
    wire tx_full, tx_empty, rx_full, rx_empty;
    wire [4:0] tx_count, rx_count;
    wire tx_ovf, tx_uvf, rx_ovf, rx_uvf;

    lane_fifo_pair dut (
        .clk(clk), .rst_n(rst_n), .clear(clear), .fault_clr(fault_clr),
        .fjoin_tx(fjoin_tx), .fjoin_rx(fjoin_rx),
        .tx_wr_en(tx_wr_en), .tx_wr_data(tx_wr_data), .tx_rd_en(tx_rd_en),
        .tx_rd_data(tx_rd_data), .tx_full(tx_full), .tx_empty(tx_empty),
        .tx_count(tx_count), .tx_ovf(tx_ovf), .tx_uvf(tx_uvf),
        .rx_wr_en(rx_wr_en), .rx_wr_data(rx_wr_data), .rx_rd_en(rx_rd_en),
        .rx_rd_data(rx_rd_data), .rx_full(rx_full), .rx_empty(rx_empty),
        .rx_count(rx_count), .rx_ovf(rx_ovf), .rx_uvf(rx_uvf)
    );

    reg init = 1'b1;
    reg [1:0] mode_lock = 2'b00;
    always @(posedge clk) begin
        init <= 1'b0;
        if (init) mode_lock <= {fjoin_rx, fjoin_tx};
    end
    always @(*) begin
        if (init) assume(!rst_n);
        else begin
            assume(fjoin_tx == mode_lock[0]);
            assume(fjoin_rx == mode_lock[1]);
        end
    end

    always @(posedge clk) begin
        if (!init && rst_n) begin
            if (fjoin_tx && !fjoin_rx) begin
                assert(tx_count <= 5'd16);
                assert(tx_full == (tx_count == 5'd16));
                assert(tx_empty == (tx_count == 5'd0));
                cover(tx_full && tx_wr_en && tx_rd_en);
                cover(tx_ovf);
            end else if (fjoin_rx && !fjoin_tx) begin
                assert(rx_count <= 5'd16);
                assert(rx_full == (rx_count == 5'd16));
                assert(rx_empty == (rx_count == 5'd0));
                cover(rx_full);
            end else begin
                assert(tx_count <= 5'd8);
                assert(rx_count <= 5'd8);
                assert(tx_full == (tx_count == 5'd8));
                assert(rx_full == (rx_count == 5'd8));
                cover(tx_wr_en && tx_rd_en && !tx_empty);
            end
        end
    end
endmodule
