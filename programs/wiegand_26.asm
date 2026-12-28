; wiegand_26: Dual-wire D0/D1 open-drain access control pulses
.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
.lane 0
  .div 10, 0
  .cfg shift_out=MSB, sync_bypass=1
  SET val, 0x3, 0x3
  SET oe,  0x3, 0x3
  PULL blk osr
  LDI X, 7
txw:
  OUT pin0, 1 [2]
  SET val, 0x3, 0x3 [2]
  JMP X--, txw
  IRQ set
done:
  JMP done
