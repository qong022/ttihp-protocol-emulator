; vga_640x480_sync: Deterministic VGA HSYNC/VSYNC generator @ 60 MHz (div=4)
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 4, 0
  .cfg shift_out=LSB
  SET val, 0x03, 0x03
  SET oe,  0x03, 0x03
hs_lp:
  SET val, 0x01, 0x00 [7]    ; active-low HSYNC pulse
  SET val, 0x01, 0x01 [7]    ; back porch + active + front porch (compact demo)
  JMP hs_lp
