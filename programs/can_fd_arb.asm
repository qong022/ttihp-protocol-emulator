; can_fd_arb: CAN-FD 500 kbit/s arbitration phase w/ HW CRC-15 @ 60 MHz
.xbar od_mask=0x01, uio0=L0_0
.lane 0
  .div 15, 0
  .cfg shift_out=MSB, shift_in=MSB, crc=CRC15_CAN, irq_en=1
  SET oe, 0x01, 0x00
  CRC reset
  PULL blk osr
  CRC byte osr
  PUSH crc_lo
  PUSH crc_hi
  IRQ set
done:
  JMP done
