; ir_nec: NEC IR pulse-distance transmitter (AGC burst + 8-bit byte) @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 60, 0
  .cfg shift_out=LSB, sync_bypass=1
  SET val, 0x1, 0x0
  SET oe,  0x1, 0x1
  PULL blk osr
  SET val, 0x1, 0x1 [7]
  SET val, 0x1, 0x0 [3]
  LDI X, 7
txb:
  SET val, 0x1, 0x1 [1]
  SET val, 0x1, 0x0 [1]
  OUT pin0, 1 [1]
  SET val, 0x1, 0x0
  JMP X--, txb
  IRQ set
done:
  JMP done
