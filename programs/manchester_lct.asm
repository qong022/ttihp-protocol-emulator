; manchester_lct: Host-loadable LCT loopback (manchester) @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 6, 0
  .cfg shift_out=LSB, crc=CRC16_CCITT, sync_bypass=1
  .lct manchester
  LCT_RST
  SET oe, 0x1, 0x1
  PULL blk osr
  IRQ sync
  LDI X, 7
txl:
  LCODE lct_tx, pin0
  JMP X--, txl
done0:
  JMP done0
.lane 1
  .div 6, 0
  .cfg shift_in=LSB, crc=CRC16_CCITT, sync_bypass=1
  .lct manchester
  .in in0=L0_LOOP
  LCT_RST
  IRQ wait
  LDI X, 7
rxl:
  LCODE lct_rx, in0
  JMP X--, rxl
  PUSH isr
done1:
  JMP done1
