/*
 * Copyright (c) 2026 Sajit Gazula
 * SPDX-License-Identifier: Apache-2.0
 *
 * Module: fifo (plus lane_fifo_pair for FJOIN_TX / FJOIN_RX)
 * Clock domain: single 60 MHz `clk`
 * Reset contract: active-low async `rst_n` resets pointers, counts, memory, and sticky fault flags
 * Invariants:
 *   - Push-while-full without simultaneous pop drops the incoming write and latches `ovf_flag`.
 *   - Pop-while-empty leaves `rd_ptr` and `count` unchanged and latches `uvf_flag`.
 *   - `count` stays strictly within [0, DEPTH].
 *   - `lane_fifo_pair` shares 16 x 8-bit entries as 8+8 (default), 16 TX (`fjoin_tx`),
 *     or 16 RX (`fjoin_rx`), preserving strict FIFO ordering.
 */

`default_nettype none

module fifo #(
    parameter WIDTH = 8,
    parameter DEPTH = 8
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             clear,
    input  wire             fault_clr,
    input  wire             wr_en,
    input  wire [WIDTH-1:0] wr_data,
    input  wire             rd_en,
    output wire [WIDTH-1:0] rd_data,
    output wire             full,
    output wire             empty,
    output wire [4:0]       count,
    output reg              ovf_flag,
    output reg              uvf_flag
);

    localparam PTR_W = (DEPTH <= 2)  ? 1 :
                       (DEPTH <= 4)  ? 2 :
                       (DEPTH <= 8)  ? 3 :
                       (DEPTH <= 16) ? 4 : 5;

    localparam [PTR_W-1:0] LAST_PTR = DEPTH - 1;
    localparam [4:0]       FULL_CNT = DEPTH;

    reg [WIDTH-1:0] mem [0:DEPTH-1];
    reg [PTR_W-1:0] wr_ptr;
    reg [PTR_W-1:0] rd_ptr;
    reg [4:0]       cnt;

    wire do_wr = wr_en && (!full || rd_en);
    wire do_rd = rd_en && !empty;

    assign full    = (cnt == FULL_CNT);
    assign empty   = (cnt == 5'd0);
    assign count   = cnt;
    assign rd_data = mem[rd_ptr];

    integer i;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            wr_ptr   <= {PTR_W{1'b0}};
            rd_ptr   <= {PTR_W{1'b0}};
            cnt      <= 5'd0;
            ovf_flag <= 1'b0;
            uvf_flag <= 1'b0;
            for (i = 0; i < DEPTH; i = i + 1) begin
                mem[i] <= {WIDTH{1'b0}};
            end
        end else if (clear) begin
            wr_ptr <= {PTR_W{1'b0}};
            rd_ptr <= {PTR_W{1'b0}};
            cnt    <= 5'd0;
            if (fault_clr) begin
                ovf_flag <= 1'b0;
                uvf_flag <= 1'b0;
            end
        end else begin
            if (fault_clr) begin
                ovf_flag <= 1'b0;
                uvf_flag <= 1'b0;
            end
            if (wr_en && full && !rd_en) begin
                ovf_flag <= 1'b1;
            end
            if (rd_en && empty) begin
                uvf_flag <= 1'b1;
            end
            if (do_wr) begin
                mem[wr_ptr] <= wr_data;
                wr_ptr <= (wr_ptr == LAST_PTR) ? {PTR_W{1'b0}} : (wr_ptr + 1'b1);
            end
            if (do_rd) begin
                rd_ptr <= (rd_ptr == LAST_PTR) ? {PTR_W{1'b0}} : (rd_ptr + 1'b1);
            end
            case ({do_wr, do_rd})
                2'b10:   cnt <= cnt + 5'd1;
                2'b01:   cnt <= cnt - 5'd1;
                default: cnt <= cnt;
            endcase
        end
    end

endmodule

module lane_fifo_pair (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clear,
    input  wire       fault_clr,
    input  wire       fjoin_tx,
    input  wire       fjoin_rx,

    input  wire       tx_wr_en,
    input  wire [7:0] tx_wr_data,
    input  wire       tx_rd_en,
    output wire [7:0] tx_rd_data,
    output wire       tx_full,
    output wire       tx_empty,
    output wire [4:0] tx_count,
    output wire       tx_ovf,
    output wire       tx_uvf,

    input  wire       rx_wr_en,
    input  wire [7:0] rx_wr_data,
    input  wire       rx_rd_en,
    output wire [7:0] rx_rd_data,
    output wire       rx_full,
    output wire       rx_empty,
    output wire [4:0] rx_count,
    output wire       rx_ovf,
    output wire       rx_uvf
);

    // Split backing store: two 8x8 banks re-purposed without duplicating storage.
    // Bank 0 always backs the active primary side (TX in split/fjoin_tx, RX in fjoin_rx).
    // Bank 1 backs the secondary side or extends Bank 0 into a 16-entry ring.
    reg [7:0] mem [0:15];
    reg [2:0] tx_wr8, tx_rd8;
    reg [3:0] tx_cnt8;
    reg [2:0] rx_wr8, rx_rd8;
    reg [3:0] rx_cnt8;
    reg [3:0] j_wr16, j_rd16;
    reg [4:0] j_cnt16;

    reg tx_ovf_r, tx_uvf_r, rx_ovf_r, rx_uvf_r;
    assign tx_ovf = tx_ovf_r;
    assign tx_uvf = tx_uvf_r;
    assign rx_ovf = rx_ovf_r;
    assign rx_uvf = rx_uvf_r;

    wire join_tx_mode = fjoin_tx && !fjoin_rx;
    wire join_rx_mode = fjoin_rx && !fjoin_tx;

    wire tx_full8  = (tx_cnt8 == 4'd8);
    wire tx_empty8 = (tx_cnt8 == 4'd0);
    wire rx_full8  = (rx_cnt8 == 4'd8);
    wire rx_empty8 = (rx_cnt8 == 4'd0);
    wire j_full16  = (j_cnt16 == 5'd16);
    wire j_empty16 = (j_cnt16 == 5'd0);

    assign tx_full    = join_tx_mode ? j_full16  : (join_rx_mode ? 1'b1 : tx_full8);
    assign tx_empty   = join_tx_mode ? j_empty16 : (join_rx_mode ? 1'b1 : tx_empty8);
    assign tx_count   = join_tx_mode ? j_cnt16   : (join_rx_mode ? 5'd0 : {1'b0, tx_cnt8});
    assign tx_rd_data = join_tx_mode ? mem[j_rd16] : mem[{1'b0, tx_rd8}];

    assign rx_full    = join_rx_mode ? j_full16  : (join_tx_mode ? 1'b1 : rx_full8);
    assign rx_empty   = join_rx_mode ? j_empty16 : (join_tx_mode ? 1'b1 : rx_empty8);
    assign rx_count   = join_rx_mode ? j_cnt16   : (join_tx_mode ? 5'd0 : {1'b0, rx_cnt8});
    assign rx_rd_data = join_rx_mode ? mem[j_rd16] : mem[{1'b1, rx_rd8}];

    wire do_tx_wr8 = !join_tx_mode && !join_rx_mode && tx_wr_en && (!tx_full8 || tx_rd_en);
    wire do_tx_rd8 = !join_tx_mode && !join_rx_mode && tx_rd_en && !tx_empty8;
    wire do_rx_wr8 = !join_tx_mode && !join_rx_mode && rx_wr_en && (!rx_full8 || rx_rd_en);
    wire do_rx_rd8 = !join_tx_mode && !join_rx_mode && rx_rd_en && !rx_empty8;

    wire do_jt_wr  = join_tx_mode && tx_wr_en && (!j_full16 || tx_rd_en);
    wire do_jt_rd  = join_tx_mode && tx_rd_en && !j_empty16;
    wire do_jr_wr  = join_rx_mode && rx_wr_en && (!j_full16 || rx_rd_en);
    wire do_jr_rd  = join_rx_mode && rx_rd_en && !j_empty16;

    integer i;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tx_wr8   <= 3'd0;
            tx_rd8   <= 3'd0;
            tx_cnt8  <= 4'd0;
            rx_wr8   <= 3'd0;
            rx_rd8   <= 3'd0;
            rx_cnt8  <= 4'd0;
            j_wr16   <= 4'd0;
            j_rd16   <= 4'd0;
            j_cnt16  <= 5'd0;
            tx_ovf_r <= 1'b0;
            tx_uvf_r <= 1'b0;
            rx_ovf_r <= 1'b0;
            rx_uvf_r <= 1'b0;
            for (i = 0; i < 16; i = i + 1) begin
                mem[i] <= 8'h00;
            end
        end else if (clear) begin
            tx_wr8  <= 3'd0;
            tx_rd8  <= 3'd0;
            tx_cnt8 <= 4'd0;
            rx_wr8  <= 3'd0;
            rx_rd8  <= 3'd0;
            rx_cnt8 <= 4'd0;
            j_wr16  <= 4'd0;
            j_rd16  <= 4'd0;
            j_cnt16 <= 5'd0;
            if (fault_clr) begin
                tx_ovf_r <= 1'b0;
                tx_uvf_r <= 1'b0;
                rx_ovf_r <= 1'b0;
                rx_uvf_r <= 1'b0;
            end
        end else begin
            if (fault_clr) begin
                tx_ovf_r <= 1'b0;
                tx_uvf_r <= 1'b0;
                rx_ovf_r <= 1'b0;
                rx_uvf_r <= 1'b0;
            end

            if (join_tx_mode) begin
                if (tx_wr_en && j_full16 && !tx_rd_en) tx_ovf_r <= 1'b1;
                if (tx_rd_en && j_empty16)             tx_uvf_r <= 1'b1;
                if (rx_wr_en)                          rx_ovf_r <= 1'b1;
                if (rx_rd_en)                          rx_uvf_r <= 1'b1;
                if (do_jt_wr) begin
                    mem[j_wr16] <= tx_wr_data;
                    j_wr16 <= j_wr16 + 4'd1;
                end
                if (do_jt_rd) begin
                    j_rd16 <= j_rd16 + 4'd1;
                end
                case ({do_jt_wr, do_jt_rd})
                    2'b10:   j_cnt16 <= j_cnt16 + 5'd1;
                    2'b01:   j_cnt16 <= j_cnt16 - 5'd1;
                    default: j_cnt16 <= j_cnt16;
                endcase
            end else if (join_rx_mode) begin
                if (rx_wr_en && j_full16 && !rx_rd_en) rx_ovf_r <= 1'b1;
                if (rx_rd_en && j_empty16)             rx_uvf_r <= 1'b1;
                if (tx_wr_en)                          tx_ovf_r <= 1'b1;
                if (tx_rd_en)                          tx_uvf_r <= 1'b1;
                if (do_jr_wr) begin
                    mem[j_wr16] <= rx_wr_data;
                    j_wr16 <= j_wr16 + 4'd1;
                end
                if (do_jr_rd) begin
                    j_rd16 <= j_rd16 + 4'd1;
                end
                case ({do_jr_wr, do_jr_rd})
                    2'b10:   j_cnt16 <= j_cnt16 + 5'd1;
                    2'b01:   j_cnt16 <= j_cnt16 - 5'd1;
                    default: j_cnt16 <= j_cnt16;
                endcase
            end else begin
                if (tx_wr_en && tx_full8 && !tx_rd_en) tx_ovf_r <= 1'b1;
                if (tx_rd_en && tx_empty8)             tx_uvf_r <= 1'b1;
                if (rx_wr_en && rx_full8 && !rx_rd_en) rx_ovf_r <= 1'b1;
                if (rx_rd_en && rx_empty8)             rx_uvf_r <= 1'b1;
                if (do_tx_wr8) begin
                    mem[{1'b0, tx_wr8}] <= tx_wr_data;
                    tx_wr8 <= tx_wr8 + 3'd1;
                end
                if (do_tx_rd8) begin
                    tx_rd8 <= tx_rd8 + 3'd1;
                end
                case ({do_tx_wr8, do_tx_rd8})
                    2'b10:   tx_cnt8 <= tx_cnt8 + 4'd1;
                    2'b01:   tx_cnt8 <= tx_cnt8 - 4'd1;
                    default: tx_cnt8 <= tx_cnt8;
                endcase
                if (do_rx_wr8) begin
                    mem[{1'b1, rx_wr8}] <= rx_wr_data;
                    rx_wr8 <= rx_wr8 + 3'd1;
                end
                if (do_rx_rd8) begin
                    rx_rd8 <= rx_rd8 + 3'd1;
                end
                case ({do_rx_wr8, do_rx_rd8})
                    2'b10:   rx_cnt8 <= rx_cnt8 + 4'd1;
                    2'b01:   rx_cnt8 <= rx_cnt8 - 4'd1;
                    default: rx_cnt8 <= rx_cnt8;
                endcase
            end
        end
    end

endmodule
