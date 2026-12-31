// Formal verification harness for reset_glitch.sby
// Proves BOTH immediate async clamp on reset entry AND full 2-cycle synchronized
// release holdoff across arbitrary unconstrained rst_n pulses on pin_crossbar.v.
`default_nettype none

module formal_reset_glitch (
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
    input  wire        tape_out_oe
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
        .l0_in0_sel(4'd0), .l0_in1_sel(4'd1), .l0_sync_bypass(1'b0),
        .l1_in0_sel(4'd0), .l1_in1_sel(4'd1), .l1_sync_bypass(1'b0),
        .l0_in0(l0_in0), .l0_in1(l0_in1), .l0_sync_in(l0_sync_in),
        .l1_in0(l1_in0), .l1_in1(l1_in1), .l1_sync_in(l1_sync_in),
        .bus_sync_in(bus_sync_in), .ext_rise_evt(ext_rise_evt), .ext_fall_evt(ext_fall_evt)
    );

    reg init = 1'b1;
    reg [1:0] rst_hist = 2'b00; // {rst_n 2 cycles ago, rst_n 1 cycle ago}
    reg       saw_active1 = 1'b0;
    reg       saw_rereset = 1'b0;

    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        init     <= 1'b0;
        rst_hist <= {rst_hist[0], rst_n};
        if (!init && rst_n && rst_sync_n && uio_oe != 8'h00) saw_active1 <= 1'b1;
        if (!init && saw_active1 && !rst_n && uio_oe == 8'h00) saw_rereset <= 1'b1;
    end

    // Combinational clamp checks
    always @(*) begin
        if (!rst_n || !rst_sync_n) begin
            assert(uio_oe == 8'h00);
        end
    end

    always @(posedge clk) begin
        if (!init) begin
            // 2-FF synchronized release: rst_sync_n MUST remain 0 for 2 full cycles after !rst_n
            if (!rst_hist[0] || !rst_hist[1]) begin
                assert(!rst_sync_n);
                assert(uio_oe == 8'h00);
            end
            cover(saw_rereset && rst_n && rst_sync_n && uio_oe != 8'h00);
        end
    end
endmodule
