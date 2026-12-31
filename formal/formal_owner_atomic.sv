// Formal verification harness for owner_atomic.sby
// Proves atomic PIN_OWNER[15:0] non-interference across ALL 8 uio[7:0] pins
// including Lane 0 (0..3), Lane 1 (4..7), and Tape replay (sel == 10).
`default_nettype none

module formal_owner_atomic (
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

    reg        init = 1'b1;
    reg        prev_rst = 1'b0;
    reg [7:0]  prev_od = 8'h00;
    reg [31:0] prev_sel = 32'd0;
    reg [15:0] prev_owner = 16'd0;
    reg [7:0]  prev_tape_val = 8'h00;
    reg        prev_tape_oe = 1'b0;

    always @(*) if (init) assume(!rst_n);

    always @(posedge clk) begin
        init          <= 1'b0;
        prev_rst      <= rst_n;
        prev_od       <= od_mask;
        prev_sel      <= xbar_sel;
        prev_owner    <= pin_owner;
        prev_tape_val <= tape_out_val;
        prev_tape_oe  <= tape_out_oe;
    end

    integer k;

    always @(posedge clk) begin
        if (!init && prev_rst && rst_n) begin
            for (k = 0; k < 8; k = k + 1) begin
                // Lane 0 source (0..3) requires owner 2'b01
                if (prev_sel[k*4 +: 4] <= 4'd3 && prev_owner[k*2 +: 2] != 2'b01) begin
                    assert(uio_oe[k] == 1'b0);
                    assert(uio_out[k] == 1'b0);
                end
                // Lane 1 source (4..7) requires owner 2'b10
                if (prev_sel[k*4 +: 4] >= 4'd4 && prev_sel[k*4 +: 4] <= 4'd7 && prev_owner[k*2 +: 2] != 2'b10) begin
                    assert(uio_oe[k] == 1'b0);
                    assert(uio_out[k] == 1'b0);
                end
                // Tape source (10) requires owner 2'b11
                if (prev_sel[k*4 +: 4] == 4'd10 && prev_owner[k*2 +: 2] != 2'b11) begin
                    assert(uio_oe[k] == 1'b0);
                    assert(uio_out[k] == 1'b0);
                end
                // Valid Tape ownership passes through cleanly in push-pull mode
                if (prev_sel[k*4 +: 4] == 4'd10 && prev_owner[k*2 +: 2] == 2'b11 && !prev_od[k] && rst_sync_n) begin
                    assert(uio_oe[k]  == prev_tape_oe);
                    assert(uio_out[k] == prev_tape_val[k]);
                end
            end
            cover(rst_sync_n && owner_clash && (xbar_sel[31:28] == 4'd10) && (pin_owner[15:14] == 2'b01));
            cover(rst_sync_n && (uio_oe == 8'hFF) && (pin_owner == 16'hFFFF) && (xbar_sel == 32'hAAAA_AAAA));
        end
    end
endmodule
