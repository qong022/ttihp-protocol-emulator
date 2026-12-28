; USB 1.1 Low-Speed 1.500 Mbit/s TX + RX loopback via LCT (CRC-16/USB residual 0xB001)
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 10, 0
  .cfg shift_out=LSB, crc=CRC16_USB, sync_bypass=1
  .lct usb_ls_nrzi_stuff
  LCT_RST
  CRC reset
  SET val, 0x3, 0x1
  SET oe,  0x3, 0x3
  PULL blk osr
  CRC byte osr
  IRQ sync
  LDI X, 7
txb:
  LCODE lct_tx, diff [2]
  JMP X--, txb
  IRQ set
done0:
  JMP done0
.lane 1
  .div 10, 0
  .cfg shift_in=LSB, crc=CRC16_USB, sync_bypass=1
  .lct usb_ls_nrzi_stuff
  .in in0=L0_LOOP
  LCT_RST
  CRC reset
  IRQ wait
  NOP [1]
  LDI X, 7
rxb:
  LCODE lct_rx, in0 [2]
  JMP X--, rxb
  PUSH isr
  CRC byte isr
done1:
  JMP done1
