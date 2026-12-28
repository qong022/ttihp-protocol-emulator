; blind_mbus_en13757: BLIND #3: EN 13757 M-Bus 9600 baud metering (8E1) @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 781, 64
  .cfg shift_out=LSB, sync_bypass=1
  SET val, 0x1, 0x1
  SET oe,  0x1, 0x1 [7]
tx_loop:
  PULL blk osr
  SET val, 0x1, 0x0 [6]
  LDI X, 7
tx_bit:
  OUT pin0, 1 [6]
  JMP X--, tx_bit
  SET val, 0x1, 0x1 [6]
  JMP tx_loop
.lane 1
  .div 781, 64
  .cfg shift_in=LSB, sync_bypass=1
  .in in0=L0_LOOP
  WAIT 1, in0, level
rx_wait:
  WAIT 0, in0, edge
  LDI X, 7
  NOP [7]
  NOP [2]
rx_bit:
  IN in0, 1 [6]
  JMP X--, rx_bit
  PUSH isr
  WAIT 1, in0, level
  JMP rx_wait
