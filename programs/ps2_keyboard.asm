; ps2_keyboard: 8042-style PS/2 TX (CLK=uio0 OD, DATA=uio1 OD) @ 60 MHz
.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
.lane 0
  .div 150, 0
  .cfg shift_out=LSB, sync_bypass=1
  SET val, 0x3, 0x3
  SET oe,  0x3, 0x3
  PULL blk osr
  SET val, 0x2, 0x0 [1]
  SET val, 0x1, 0x0 [2]
  SET val, 0x1, 0x1 [1]
  LDI X, 7
txb:
  OUT pin1, 1 [1]
  SET val, 0x1, 0x0 [2]
  SET val, 0x1, 0x1 [1]
  JMP X--, txb
  SET val, 0x2, 0x2 [1]
  SET val, 0x1, 0x0 [2]
  SET val, 0x1, 0x1 [2]
  IRQ set
done:
  JMP done
