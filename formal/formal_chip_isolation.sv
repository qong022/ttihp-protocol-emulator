// Formal verification harness for chip_isolation.sby (PIN_OWNER, registered pads, OD safety)
`default_nettype none

module formal_chip_isolation (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [7:0]  uio_in,
    input  wire [4:0]  ext_in,
    input  wire [7:0]  od_mask,
    input  wire [31:0] xbar_sel,
    input  wire [15:0] pin_owner,
    input  wire [3:0]  l0_out_val,
    input  wire [3:0]  l0_out_oe,
    input  wire [3:0]  l1_out_val,
    input  wire [3:0]  l1_out_oe,
    input  wire [7:0]  tape_out_val,
    input  wire        tape_out_oe,
    input  wire [3:0]  l0_in0_sel,
    input  wire [3:0]  l0_in1_sel,
    input  wire        l0_sync_bypass,
    input  wire [3:0]  l1_in0_sel,
    input  wire [3:0]  l1_in1_sel,
    input  wire        l1_sync_bypass
);
    wire rst_sync_n, owner_clash;
    wire [7:0] uio_out, uio_oe, bus_sync_in;
    wire l0_in0, l0_in1, l0_sync_in, l1_in0, l1_in1, l1_sync_in, ext_rise_evt, ext_fall_evt;

    pin_crossbar dut (
        .clk(clk), .rst_n(rst_n), .rst_sync_n(rst_sync_n),
        .uio_in(uio_in), .ext_in(ext_in), .uio_out(uio_out), .uio_oe(uio_oe),
        .od_mask(od_mask), .xbar_sel(xbar_sel), .pin_owner(pin_owner), .owner_clash(owner_clash),
        .l0_out_val(l0_out_val), .l0_out_oe(l0_out_oe),
        .l1_out_val(l1_out_val), .l1_out_oe(l1_out_oe),
        .tape_out_val(tape_out_val), .tape_out_oe(tape_out_oe),
        .l0_in0_sel(l0_in0_sel), .l0_in1_sel(l0_in1_sel), .l0_sync_bypass(l0_sync_bypass),
        .l1_in0_sel(l1_in0_sel), .l1_in1_sel(l1_in1_sel), .l1_sync_bypass(l1_sync_bypass),
        .l0_in0(l0_in0), .l0_in1(l0_in1), .l0_sync_in(l0_sync_in),
        .l1_in0(l1_in0), .l1_in1(l1_in1), .l1_sync_in(l1_sync_in),
        .bus_sync_in(bus_sync_in), .ext_rise_evt(ext_rise_evt), .ext_fall_evt(ext_fall_evt)
    );

    reg init = 1'b1;
    reg [7:0] prev_od = 8'h00;
    reg [15:0] prev_owner = 16'h0000;
    reg [31:0] prev_sel = 32'h0;
    reg prev_rst_n = 1'b0;
    always @(posedge clk) begin
        init <= 1'b0;
        prev_od <= od_mask;
        prev_owner <= pin_owner;
        prev_sel <= xbar_sel;
        prev_rst_n <= rst_n;
    end
    always @(*) if (init) assume(!rst_n);

    integer k;
    always @(*) begin
        if (!rst_n || !rst_sync_n) begin
            assert(uio_oe == 8'h00);
        end
    end

    always @(posedge clk) begin
        if (!init) begin
            // Open-drain electrical safety: !(uio_oe[i] && uio_out[i]) AND pad_out forced 0
            for (k = 0; k < 8; k = k + 1) begin
                if (prev_od[k]) begin
                    assert(!(uio_oe[k] && uio_out[k]));
                    assert(uio_out[k] == 1'b0);
                    // Constant drive 0 (sel==8) must pull low (oe=1); constant 1 (sel==9) must release (oe=0)
                    if (prev_rst_n && rst_n && rst_sync_n) begin
                        if (prev_sel[k*4 +: 4] == 4'd8) assert(uio_oe[k] == 1'b1);
                        if (prev_sel[k*4 +: 4] == 4'd9) assert(uio_oe[k] == 1'b0);
                    end
                end
                // Unowned Lane 1 driving uio0 (owned by Lane 0) must stay clamped to 0
                if (prev_rst_n && (prev_sel[3:0] == 4'd4) && (prev_owner[1:0] == 2'b01)) begin
                    assert(uio_oe[0] == 1'b0);
                end
            end
            cover(rst_n && rst_sync_n && owner_clash);
            cover(rst_n && rst_sync_n && (od_mask != 8'h00) && (uio_oe != 8'h00));
        end
    end
endmodule
