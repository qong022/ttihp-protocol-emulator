// Formal verification harness for pwm_deadtime.sby
// Proves same-cycle registered output update on pin_crossbar.v:
// complementary Lane 0 PWM signals with dead-time NEVER suffer a 1-cycle
// shoot-through glitch on uio_out[1:0], and channels are never swapped.
`default_nettype none

module formal_pwm_deadtime (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [7:0]  uio_in,
    input  wire [4:0]  ext_in,
    input  wire [3:0]  l0_out_val,
    input  wire [3:0]  l0_out_oe,
    input  wire [3:0]  l1_out_val,
    input  wire [3:0]  l1_out_oe
);
    // Map uio[0] = L0_0 (high-side), uio[1] = L0_1 (low-side), pins 2..7 idle (4'hF), push-pull, owned by Lane 0
    wire [7:0]  od_mask   = 8'h00;
    wire [31:0] xbar_sel  = 32'hFFFF_FF10;
    wire [15:0] pin_owner = 16'h0005;

    wire        rst_sync_n, owner_clash;
    wire [7:0]  uio_out, uio_oe, bus_sync_in;
    wire        l0_in0, l0_in1, l0_sync_in, l1_in0, l1_in1, l1_sync_in, ext_rise_evt, ext_fall_evt;

    pin_crossbar dut (
        .clk(clk), .rst_n(rst_n), .rst_sync_n(rst_sync_n),
        .uio_in(uio_in), .ext_in(ext_in), .uio_out(uio_out), .uio_oe(uio_oe),
        .od_mask(od_mask), .xbar_sel(xbar_sel), .pin_owner(pin_owner), .owner_clash(owner_clash),
        .l0_out_val(l0_out_val), .l0_out_oe(l0_out_oe),
        .l1_out_val(l1_out_val), .l1_out_oe(l1_out_oe),
        .tape_out_val(8'h00), .tape_out_oe(1'b0),
        .l0_in0_sel(4'd0), .l0_in1_sel(4'd1), .l0_sync_bypass(1'b0),
        .l1_in0_sel(4'd0), .l1_in1_sel(4'd1), .l1_sync_bypass(1'b0),
        .l0_in0(l0_in0), .l0_in1(l0_in1), .l0_sync_in(l0_sync_in),
        .l1_in0(l1_in0), .l1_in1(l1_in1), .l1_sync_in(l1_sync_in),
        .bus_sync_in(bus_sync_in), .ext_rise_evt(ext_rise_evt), .ext_fall_evt(ext_fall_evt)
    );

    // Constrain source to valid non-overlapping complementary PWM (H && L never both 1)
    always @(*) begin
        assume(!(l0_out_val[0] && l0_out_val[1]));
    end

    reg init = 1'b1;
    reg [1:0] prev_val = 2'b00;
    reg [1:0] prev_oe  = 2'b00;
    reg       prev_rst = 1'b0;
    reg       saw_h = 1'b0;
    reg       saw_l = 1'b0;
    reg       saw_dead = 1'b0;

    always @(posedge clk) begin
        init     <= 1'b0;
        prev_val <= l0_out_val[1:0];
        prev_oe  <= l0_out_oe[1:0];
        prev_rst <= rst_n;
        if (!init && rst_n && rst_sync_n && (uio_oe[1:0] == 2'b11)) begin
            if (uio_out[1:0] == 2'b01) saw_h <= 1'b1;
            if (uio_out[1:0] == 2'b10) saw_l <= 1'b1;
            if (uio_out[1:0] == 2'b00) saw_dead <= 1'b1;
        end
    end
    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        if (!init) begin
            // Unconditional no shoot-through across all transitions and resets
            assert(!(uio_out[0] && uio_out[1]));
            if (prev_rst && rst_n && rst_sync_n) begin
                // Exact same-cycle channel fidelity (no swap, no skew)
                assert(uio_out[0] == prev_val[0]);
                assert(uio_out[1] == prev_val[1]);
                assert(uio_oe[0]  == prev_oe[0]);
                assert(uio_oe[1]  == prev_oe[1]);
                assert(!owner_clash);
            end
            cover(saw_h && saw_l && saw_dead);
        end
    end
endmodule
