; i2c_100k: I2C 100 kHz Standard-Mode open-drain controller (SCL=uio0, SDA=uio1) @ 60 MHz
.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
.lane 0
  .div 75, 0
  .cfg shift_out=MSB, sync_bypass=1
  SET val, 0x3, 0x3
  SET oe,  0x3, 0x3 [3]
  SET val, 0x2, 0x0 [3]
  SET val, 0x1, 0x0 [2]
  PULL blk osr
  LDI X, 7
tx_bit:
  OUT pin1, 1 [1]
  SET val, 0x1, 0x1 [2]
  SET val, 0x1, 0x0 [1]
  JMP X--, tx_bit
  SET val, 0x2, 0x2 [1]
  SET val, 0x1, 0x1 [2]
  IN in1, 1
  SET val, 0x1, 0x0 [2]
  SET val, 0x2, 0x0 [2]
  SET val, 0x1, 0x1 [2]
  SET val, 0x2, 0x2 [3]
  PUSH isr
done:
  JMP done
