; ssi_encoder: SPI Mode 3 (CPOL=1, CPHA=1) @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1, uio2=L0_2
.lane 0
  .div 8, 0
  .cfg shift_out=MSB, shift_in=MSB, sync_bypass=1
  .in in0=UIO3
  SET val, 0x7, 5
  SET oe,  0x7, 0x7 [2]
frame:
  PULL blk osr
  SET val, 0x4, 0x0 [1]
  LDI X, 7
bit_loop:
  SET val, 0x1, 0
  OUT pin1, 1 [2]
  SET val, 0x1, 1 [1]
  IN in0, 1 [1]
  JMP X--, bit_loop
  PUSH isr
  SET val, 0x4, 0x4 [2]
  JMP frame
