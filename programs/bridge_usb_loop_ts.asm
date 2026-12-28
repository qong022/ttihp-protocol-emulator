; bridge_usb_loop_ts: Dual-lane USB-LS TX <-> RX + TS cycle-exact latency verifier
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 4, 0
  .cfg shift_out=LSB, crc=CRC16_USB, sync_bypass=1
  .lct usb_ls_nrzi_stuff
  LCT_RST
  TS cap
  SET oe, 0x1, 0x1
  PULL blk osr
  IRQ sync
  LDI X, 7
txb:
  LCODE lct_tx, pin0
  JMP X--, txb
  TS delta
  TS push_lo
  IRQ set
done0:
  JMP done0
.lane 1
  .div 4, 0
  .cfg shift_in=LSB, crc=CRC16_USB, sync_bypass=1
  .lct usb_ls_nrzi_stuff
  .in in0=L0_LOOP
  LCT_RST
  IRQ wait
  LDI X, 7
rxb:
  LCODE lct_rx, in0
  JMP X--, rxb
  PUSH isr
done1:
  JMP done1
