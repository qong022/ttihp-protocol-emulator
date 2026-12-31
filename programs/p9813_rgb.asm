; p9813_rgb: P9813 clocked 32-bit chainable RGB LED driver @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 6, 0
  .cfg shift_out=MSB
  SET oe, 0x03, 0x03
  LDI X, 31
lp:
  SET val, 0x02, 0x02 [1]
  SET val, 0x02, 0x00 [1]
  JMP X--, lp
done:
  JMP done
