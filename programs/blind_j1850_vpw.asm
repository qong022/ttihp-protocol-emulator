; blind_j1850_vpw: BLIND #2: SAE J1850 VPW automotive pulse-width @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0
.lane 0
  .div 40, 0
  .cfg shift_out=MSB, sync_bypass=1
  SET val, 0x1, 0x1
  SET oe,  0x1, 0x1 [2]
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
  .div 40, 0
  .cfg shift_in=MSB, sync_bypass=1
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
