; biphase_mark_lct: Bi-phase mark (AES3 / S/PDIF) TX+RX via LCT @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 6, 0
  .cfg shift_out=LSB, sync_bypass=1
  .lct biphase_mark
  LCT_RST
  SET val, 0x1, 0x1
  SET oe,  0x1, 0x1
  PULL blk osr
  IRQ sync
  LDI X, 15
txl:
  LCODE lct_tx, pin0
  JMP X--, txl
done0:
  JMP done0
.lane 1
  .div 6, 0
  .cfg shift_in=LSB, sync_bypass=1
  .lct biphase_mark
  .in in0=L0_LOOP
  LCT_RST
  IRQ wait
  LDI X, 15
rxl:
  LCODE lct_rx, in0
  JMP X--, rxl
  PUSH isr
done1:
  JMP done1
