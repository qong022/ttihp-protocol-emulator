; nmea_2000: Marine NMEA-2000 250 kbit/s CAN + HW CRC-15 @ 60 MHz
.xbar od_mask=0x01, uio0=L0_0
.lane 0
  .div 30, 0
  .cfg shift_out=MSB, crc=CRC15, irq_en=1
  SET oe, 0x01, 0x00
  LDI X, 7
b:
  SET val, 0x01, 0x00 [3]
  JMP X--, b
  IRQ set
done:
  JMP done
