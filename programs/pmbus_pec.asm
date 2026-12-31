; pmbus_pec: PMBus power-management open-drain + HW CRC-8 PEC @ 60 MHz
.xbar od_mask=0x03, uio0=L0_0, uio1=L0_1
.lane 0
  .div 37, 128
  .cfg shift_out=MSB, shift_in=MSB, crc=CRC8_SMBUS, irq_en=1
  SET oe, 0x03, 0x00
  CRC reset
  PULL blk osr
  CRC byte osr
  PUSH crc_lo
  IRQ set
done:
  JMP done
