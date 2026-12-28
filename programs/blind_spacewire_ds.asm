; blind_spacewire_ds: BLIND #4: SpaceWire Data-Strobe (D=uio0, S=uio1) @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 4, 0
  .cfg shift_out=LSB, sync_bypass=1
  SET val, 0x3, 0x0
  SET oe,  0x3, 0x3
  PULL blk osr
  IRQ sync
  LDI X, 7
tx_ds:
  OUT pin0, 1
  SET val, 0x2, 0x2
  OUT pin0, 1
  SET val, 0x2, 0x0
  JMP X--, tx_ds
  IRQ set
done0:
  JMP done0
.lane 1
  .div 4, 0
  .cfg shift_in=LSB, sync_bypass=1
  .in in0=L0_LOOP
  IRQ wait
  LDI X, 7
rx_ds:
  IN in0, 1
  NOP [2]
  JMP X--, rx_ds
  PUSH isr
done1:
  JMP done1
