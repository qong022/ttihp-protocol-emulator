; sbus_rc: FrSky/Futaba SBUS 100 kbaud RC telemetry @ 60 MHz (div=75, frac=0)
.xbar od_mask=0x00, uio0=L0_0, uio4=L1_0
.lane 0
  .div 75, 0
  .cfg shift_out=LSB, sync_bypass=1
  SET val, 0x01, 0x01
  SET oe,  0x01, 0x01 [7]
tx_lp:
  PULL blk osr
  SET val, 0x01, 0x00 [6]
  LDI X, 7
tx_b:
  OUT pin0, 1 [6]
  JMP X--, tx_b
  SET val, 0x01, 0x01 [6]
  JMP tx_lp
.lane 1
  .div 75, 0
  .cfg shift_in=LSB, sync_bypass=1
  .in in0=L0_LOOP
  WAIT 1, in0, level
rx_lp:
  WAIT 0, in0, edge
  LDI X, 7
  NOP [7]
  NOP [2]
rx_b:
  IN in0, 1 [6]
  JMP X--, rx_b
  PUSH isr
  WAIT 1, in0, level
  JMP rx_lp
