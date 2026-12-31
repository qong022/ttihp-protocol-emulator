; modbus_rtu: Industrial Modbus RTU frame HW CRC-16 helper @ 60 MHz
.xbar od_mask=0x00, uio0=L0_0, uio1=L0_1
.lane 0
  .div 1, 0
  .cfg shift_out=LSB, shift_in=LSB, crc=CRC16_CCITT, irq_en=1
  SET oe, 0x03, 0x03
  CRC reset
  PULL blk osr
  CRC byte osr
  PULL blk osr
  CRC byte osr
  PUSH crc_lo
  PUSH crc_hi
  IRQ set
done:
  JMP done
