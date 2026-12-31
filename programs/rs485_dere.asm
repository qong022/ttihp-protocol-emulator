; rs485_dere: RS-485 differential TX with explicit DE/RE control on uio[1] @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 65, 27
  .cfg shift_out=LSB, sync_bypass=1, irq_en=1
  SET val, 0x03, 0x01
  SET oe,  0x03, 0x03
tx_lp:
  PULL blk osr
  SET val, 0x02, 0x02 [3]    ; assert DE high
  SET val, 0x01, 0x00 [6]    ; start bit
  LDI X, 7
rs_b:
  OUT pin0, 1 [6]
  JMP X--, rs_b
  SET val, 0x01, 0x01 [6]    ; stop bit
  SET val, 0x02, 0x00 [3]    ; release DE low
  IRQ set
  JMP tx_lp
