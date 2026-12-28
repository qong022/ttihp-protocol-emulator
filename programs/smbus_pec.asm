; smbus_pec: SMBus byte + hardware CRC-8 PEC computation @ 60 MHz
.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
.lane 0
  .div 10, 0
  .cfg shift_out=MSB, crc=CRC8_SMBUS, sync_bypass=1
  CRC reset
  PULL blk osr
  CRC byte osr
  PULL blk osr
  CRC byte osr
  PUSH crc_lo
  IRQ set
done:
  JMP done
