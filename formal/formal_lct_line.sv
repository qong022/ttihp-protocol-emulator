// Formal verification harness for lct_line.sby (LCT read/write isolation & reset NRZ default)
`default_nettype none

module formal_lct_line (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       wr_en,
    input  wire [5:0] ptr,
    input  wire [7:0] wr_data,
    input  wire [3:0] tx_state,
    input  wire       tx_sym,
    input  wire [3:0] rx_state,
    input  wire       rx_sym
);
    wire [7:0] rd_data, tx_entry, rx_entry;
    lct_unit dut (
        .clk(clk), .rst_n(rst_n), .host_rd_mode(1'b0), .wr_en(wr_en), .ptr(ptr),
        .wr_data(wr_data), .rd_data(rd_data),
        .tx_state(tx_state), .tx_sym(tx_sym), .tx_entry(tx_entry),
        .rx_state(rx_state), .rx_sym(rx_sym), .rx_entry(rx_entry)
    );

    reg init = 1'b1;
    reg ever_wr = 1'b0;
    always @(posedge clk) begin
        init <= 1'b0;
        if (!rst_n) ever_wr <= 1'b0;
        else if (wr_en) ever_wr <= 1'b1;
    end
    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        if (!init && rst_n) begin
            // Before any host write, LCT behaves strictly as transparent NRZ identity
            if (!ever_wr) begin
                assert(tx_entry == {4'd0, tx_sym, tx_sym, 1'b0, 1'b1});
                assert(rx_entry == {4'd0, rx_sym, 1'b1, 1'b0, 1'b0});
            end
            cover(ever_wr && (tx_entry != {4'd0, tx_sym, tx_sym, 1'b0, 1'b1}));
        end
    end
endmodule
