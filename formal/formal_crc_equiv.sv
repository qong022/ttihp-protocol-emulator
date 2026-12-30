// Formal verification harness for crc_equiv.sby (8-bit parallel == 8 x 1-bit for all 7 modes)
`default_nettype none

module formal_crc_equiv (
    input  wire [31:0] state,
    input  wire [2:0]  mode,
    input  wire [7:0]  data_byte
);
    wire [31:0] par_next;
    crc_unit u_par (
        .crc_state(state), .crc_mode(mode), .crc_op(2'b10),
        .bit_in(1'b0), .byte_in(data_byte), .crc_next(par_next)
    );

    wire refl = (mode == 3'd3) || (mode == 3'd4) || (mode == 3'd5) || (mode == 3'd6);
    wire [31:0] s0 = state;
    wire [31:0] s1, s2, s3, s4, s5, s6, s7, s8;

    crc_unit b0 (.crc_state(s0), .crc_mode(mode), .crc_op(2'b01), .bit_in(refl ? data_byte[0] : data_byte[7]), .byte_in(8'd0), .crc_next(s1));
    crc_unit b1 (.crc_state(s1), .crc_mode(mode), .crc_op(2'b01), .bit_in(refl ? data_byte[1] : data_byte[6]), .byte_in(8'd0), .crc_next(s2));
    crc_unit b2 (.crc_state(s2), .crc_mode(mode), .crc_op(2'b01), .bit_in(refl ? data_byte[2] : data_byte[5]), .byte_in(8'd0), .crc_next(s3));
    crc_unit b3 (.crc_state(s3), .crc_mode(mode), .crc_op(2'b01), .bit_in(refl ? data_byte[3] : data_byte[4]), .byte_in(8'd0), .crc_next(s4));
    crc_unit b4 (.crc_state(s4), .crc_mode(mode), .crc_op(2'b01), .bit_in(refl ? data_byte[4] : data_byte[3]), .byte_in(8'd0), .crc_next(s5));
    crc_unit b5 (.crc_state(s5), .crc_mode(mode), .crc_op(2'b01), .bit_in(refl ? data_byte[5] : data_byte[2]), .byte_in(8'd0), .crc_next(s6));
    crc_unit b6 (.crc_state(s6), .crc_mode(mode), .crc_op(2'b01), .bit_in(refl ? data_byte[6] : data_byte[1]), .byte_in(8'd0), .crc_next(s7));
    crc_unit b7 (.crc_state(s7), .crc_mode(mode), .crc_op(2'b01), .bit_in(refl ? data_byte[7] : data_byte[0]), .byte_in(8'd0), .crc_next(s8));

    always @(*) begin
        assume(mode <= 3'd6);
        assert(par_next == s8);
        // Independent known-answer vectors (prevents equivalent-mutant poly cancellation)
        if (mode == 3'd6 && state == 32'hFFFFFFFF && data_byte == 8'h31) assert(par_next == 32'h7C231048);
        if (mode == 3'd5 && state == 32'h0000FFFF && data_byte == 8'h31) assert(par_next == 32'h0000947E);
        if (mode == 3'd2 && state == 32'h00000000 && data_byte == 8'h81) assert(par_next == 32'h0000678A);
        cover(mode == 3'd6 && data_byte != 8'd0 && par_next != state);
    end
endmodule
