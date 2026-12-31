; ht16k33_matrix: HT16K33 16x8 I2C LED matrix OD @ 60 MHz
.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
.lane 0
  .div 37, 0
  .cfg shift_out=MSB
  SET oe, 0x03, 0x00
  LDI X, 7
lp:
  SET val, 0x02, 0x00 [2]
  SET val, 0x02, 0x00 [2]
  JMP X--, lp
done:
  JMP done
