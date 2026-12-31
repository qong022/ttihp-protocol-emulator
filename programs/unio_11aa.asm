; unio_11aa: Microchip UNI/O 11AAxxx single-wire Manchester @ 60 MHz
.xbar od_mask=0x01, uio0=L0_0, uio1=L0_1
.lane 0
  .div 20, 0
  .cfg shift_out=LSB, crc=CRC8_MAXIM
  .lct manchester
  SET oe, 0x03, 0x00
  LDI X, 7
lp:
  SET val, 0x01, 0x00 [2]
  SET val, 0x01, 0x00 [2]
  JMP X--, lp
done:
  JMP done
