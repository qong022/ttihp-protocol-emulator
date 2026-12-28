; CAN 1.000 Mbit/s TX + 0-cycle Reflex ACK-on-good-CRC (@ 60 MHz, 60 clk/bit)
.xbar od_mask=0x01, uio0=L0_0, uio4=L1_0
.reflex l1_src=L0_IRQ, l1_ts=1
.lane 0
  .div 1, 0
  .cfg shift_out=MSB, crc=CRC15_CAN, sync_bypass=1
  SET val, 0x1, 0x1
  SET oe,  0x1, 0x1
  CRC reset
  PULL blk osr
  CRC byte osr
  SET val, 0x1, 0x0 [7]
  LDI X, 7
tx_b:
  OUT pin0, 1 [6]
  JMP X--, tx_b
  SET val, 0x1, 0x1 [5]
  PUSH crc_lo
  PUSH crc_hi
  IRQ set
done0:
  JMP done0
.lane 1
  .div 1, 0
  .cfg sync_bypass=1
  SET val, 0x1, 0x1
  SET oe,  0x1, 0x1
  WAIT_REFLEX
  SET val, 0x1, 0x0 [7]
  SET val, 0x1, 0x1
  LDI X, 0xAC
  PUSH x
done1:
  JMP done1
